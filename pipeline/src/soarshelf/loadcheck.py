"""Static load check for a FortiSOAR connector package: will it import?

Stdlib only, so a connector repo's release workflow can run this file on its own:

    python loadcheck.py <package_dir> [<package_dir> ...]

For each package directory (the folder holding info.json) it:
  1. byte-compiles every .py file (syntax errors, bad indentation, latin-1 traps);
  2. imports the package the way FortiSOAR does, as a package named
     <name>_<version with underscores>, with the FortiSOAR runtime modules
     (connectors.core.*, integrations.crudhub, django.conf, ...) replaced by stand-ins;
  3. checks connector.py defines a Connector subclass that can be instantiated, and
     that it overrides execute and check_health.

Third-party packages are NOT stubbed: an import of a library missing from the
environment fails the check. Install the connector's requirements.txt first.
Each package is checked in a fresh interpreter so one connector cannot mask another.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Modules FortiSOAR provides at runtime. Everything else must be installed.
RUNTIME_PREFIXES = ("connectors", "integrations", "django", "uwsgi")

_CHILD = r'''
import importlib, importlib.abc, importlib.machinery, inspect, json, sys, types

PREFIXES = tuple(sys.argv[3].split(","))

class _Stub(types.ModuleType):
    """A module where every missing attribute is a permissive class."""
    __path__ = []
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        value = type(name, (), {"__init__": lambda s, *a, **k: None,
                                "__call__": lambda s, *a, **k: None,
                                "__getattr__": lambda s, n: (lambda *a, **k: None)})
        setattr(self, name, value)
        return value

class ConnectorError(Exception):
    pass

class Connector:
    def __init__(self, *a, **k):
        pass
    def execute(self, config, operation, params, **kwargs):
        raise NotImplementedError
    def check_health(self, config):
        raise NotImplementedError

def get_logger(*a, **k):
    import logging
    return logging.getLogger("loadcheck")

class _Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path, target=None):
        if fullname.split(".")[0] in PREFIXES:
            return importlib.machinery.ModuleSpec(fullname, self, is_package=True)
        return None
    def create_module(self, spec):
        mod = _Stub(spec.name)
        if spec.name == "connectors.core.connector":
            mod.Connector, mod.ConnectorError, mod.get_logger = Connector, ConnectorError, get_logger
        return mod
    def exec_module(self, module):
        pass

sys.meta_path.insert(0, _Finder())
root, pkg = sys.argv[1], sys.argv[2]
sys.path.insert(0, root)
result = {"ok": True, "problems": []}
try:
    mod = importlib.import_module(pkg + ".connector")
    classes = [c for _, c in inspect.getmembers(mod, inspect.isclass)
               if issubclass(c, Connector) and c is not Connector]
    if not classes:
        result["problems"].append("connector.py defines no Connector subclass")
    for cls in classes[:1]:
        inst = cls()
        for meth in ("execute", "check_health"):
            if getattr(cls, meth) is getattr(Connector, meth):
                result["problems"].append(f"{cls.__name__} does not override {meth}()")
except BaseException as e:  # noqa: BLE001 - report every import-time failure
    result["problems"].append(f"import failed: {type(e).__name__}: {e}")
result["ok"] = not result["problems"]
print("LOADCHECK " + json.dumps(result))
'''


def _pkg_name(info: dict) -> str:
    name = str(info.get("name", "connector")).replace("-", "_")
    return f"{name}_{str(info.get('version', '0')).replace('.', '_')}"


def check(pkg_dir: Path, python: str = sys.executable) -> list[str]:
    """Problems found in one package directory (empty list = loads)."""
    pkg_dir = Path(pkg_dir)
    info_path = pkg_dir / "info.json"
    if not info_path.is_file():
        return ["no info.json"]
    try:
        info = json.loads(info_path.read_text(encoding="utf-8"))
    except ValueError as e:
        return [f"info.json is not valid JSON: {e}"]
    problems = []
    for f in sorted(pkg_dir.rglob("*.py")):
        if "__pycache__" in f.parts:
            continue
        try:
            compile(f.read_bytes(), str(f), "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as e:
            problems.append(f"compile failed: {f.relative_to(pkg_dir)}: {type(e).__name__}: {e}")
    if problems:
        return problems
    if not (pkg_dir / "connector.py").is_file():
        return ["no connector.py"]
    with tempfile.TemporaryDirectory() as tmp:
        name = _pkg_name(info)
        shutil.copytree(pkg_dir, Path(tmp) / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        proc = subprocess.run(
            [python, "-I", "-c", _CHILD, tmp, name, ",".join(RUNTIME_PREFIXES)],
            capture_output=True, text=True, timeout=180, cwd=tmp)
    line = next((l for l in proc.stdout.splitlines() if l.startswith("LOADCHECK ")), None)
    if line is None:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
        return ["interpreter crashed: " + " | ".join(tail)]
    return json.loads(line[len("LOADCHECK "):])["problems"]


FSR_PYTHON = "3.12"
BASELINE = Path(__file__).with_name("fsr_runtime_requirements.txt")


def check_isolated(pkg_dir: Path, workdir: Path, python_version: str = FSR_PYTHON) -> list[str]:
    """Build a fresh environment like FortiSOAR's (its Python, its shipped libraries,
    then the connector's requirements.txt) with uv, and check the package in it."""
    venv = workdir / "venv"
    def uv(*args):
        return subprocess.run(["uv", *args], capture_output=True, text=True)
    r = uv("venv", "-q", "--python", python_version, str(venv))
    if r.returncode:
        return [f"could not create a Python {python_version} environment: {r.stderr.strip()}"]
    py = str(venv / "bin" / "python")
    r = uv("pip", "install", "-q", "--python", py, "-r", str(BASELINE))
    if r.returncode:
        return [f"could not install the FortiSOAR baseline: {r.stderr.strip()[-300:]}"]
    req = Path(pkg_dir) / "requirements.txt"
    if req.is_file():
        r = uv("pip", "install", "-q", "--python", py, "-r", str(req))
        if r.returncode:
            return [f"requirements.txt does not install on Python {python_version}: "
                    f"{r.stderr.strip().splitlines()[-1] if r.stderr.strip() else 'unknown error'}"]
    return check(pkg_dir, python=py)


def lint_errors(pkg_dir: Path) -> list[str]:
    """ERROR-level findings from the fsr-playbooks connector lint, when it is installed."""
    try:
        from fsr_playbooks.connectors.lint import validate_connector
    except ImportError:
        return []
    return [f"lint {i.code}: {i.message}" for i in validate_connector(Path(pkg_dir))
            if i.severity.name == "ERROR"]


def run(content: Path, base: str | None = None, slugs: list[str] | None = None,
        lint: bool = True) -> int:
    """soarshelf loadcheck: check each selected connector package; 1 if any fails."""
    root = Path(content) / "connectors"
    chosen = set(slugs or [])
    if base is not None:
        from .grade import changed_connectors
        chosen |= changed_connectors(Path(content), base)
        if not chosen:
            print(f"loadcheck: no connectors changed since {base}; nothing to check.")
            return 0
    infos = sorted(root.glob("*/package/*/info.json"))
    if chosen:
        infos = [i for i in infos if i.relative_to(root).parts[0] in chosen]
    if lint:
        try:
            import fsr_playbooks.connectors.lint  # noqa: F401
        except ImportError:
            print("loadcheck: fsr-playbooks connector lint is not installed; lint SKIPPED "
                  "(only compile + import are checked).")
            lint = False
    failed = 0
    for info in infos:
        pkg = info.parent
        slug = info.relative_to(root).parts[0]
        problems = lint_errors(pkg) if lint else []
        with tempfile.TemporaryDirectory() as tmp:
            problems += check_isolated(pkg, Path(tmp))
        print(f"  [{'FAIL' if problems else 'ok'}] {slug}")
        for p in problems:
            print(f"      {p}")
        failed += bool(problems)
    print(f"\n{len(infos) - failed}/{len(infos)} connector(s) pass the static load check"
          f" (Python {FSR_PYTHON}, FortiSOAR baseline + requirements.txt).")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    dirs = [Path(a) for a in (argv if argv is not None else sys.argv[1:])]
    if not dirs:
        print(__doc__)
        return 2
    failed = 0
    for d in dirs:
        problems = check(d)
        print(f"  [{'FAIL' if problems else 'ok'}] {d}")
        for p in problems:
            print(f"      {p}")
        failed += bool(problems)
    print(f"\n{len(dirs) - failed}/{len(dirs)} connector package(s) load.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
