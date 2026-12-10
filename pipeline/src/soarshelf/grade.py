"""Grade published connectors on two orthogonal axes.

Quality (Q) = how well-built the connector is: output contracts, breadth, a real
health check, documentation, usability, config hygiene, packaging, and its measured
testing (an offline suite, a live/e2e suite, and line coverage).

Use-case fitness (U) = how much orchestration it enables: enrichment reads, actions
(containment or CRUD), scheduled ingestion, and the curated use-case tags on its listing.

The two are independent on purpose: a connector can enable rich use cases yet ship
thin (no output schemas), and a polished connector can be read-only. A letter grade
is attached to each score. See docs/RUBRIC.md for the rationale and weights.

Signals are read from each connector's own package (``info.json`` + ``connector.py``)
and its ``meta.yaml`` -- nothing external, so ``grade`` runs offline in CI.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path

import yaml

_ENRICH = re.compile(r"\b(get|list|query|lookup|search|fetch|retrieve|enrich|scan|check|detail|download|read)\b")
_ACTION = re.compile(r"\b(block|unblock|isolat|quarantin|remediat|contain|disable|revoke|suspend|reset|terminate|ban|mute|resolve)\b")
_CRUD = re.compile(r"\b(create|update|delete|add|set|move|assign|post|patch|send|approve|share)\b")
_INGEST = re.compile(r"(fetch|ingest|pull|poll).*?(incident|alert|event|detection|case|ticket|feed|log|message|article)|get_.*(incidents|alerts|events|detections)")
# a check_health body that actually touches the network (vs. a stub that returns True)
_HEALTH_REAL = re.compile(
    r"make_rest_call|make_api_call|make_request|make_call|requests?\b|httpx|urlopen|session|"
    r"\.get\(|\.post\(|\.head\(|\.request\(|\.health\(|_client|client\.|_request|_call\b|api_call|"
    r"operations\[|invoke|supported_operations|healthcheck|health_check|login|authenticate|get_token|connect")
_SECRET_FIELDS = {"password", "api_key", "apikey", "secret", "token", "client_secret", "secret_key"}


def _letter(score: float) -> str:
    return "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D" if score >= 40 else "F"


@dataclass
class Grade:
    slug: str
    n_ops: int
    quality: int
    quality_grade: str
    use_case: int
    use_case_grade: str
    signals: dict

    def to_dict(self) -> dict:
        return asdict(self)


def _info_path(conn_dir: Path) -> Path | None:
    hits = list(conn_dir.glob("package/**/info.json"))
    return hits[0] if hits else None


def _latin1_clean(pkgdir: Path) -> bool:
    for f in list(pkgdir.rglob("*.py")) + list(pkgdir.glob("*.json")):
        try:
            f.read_text(encoding="latin-1")
        except (UnicodeDecodeError, OSError):
            return False
    return True


def _func_bodies(src: str, name: str) -> list[str]:
    """Every definition of `name` in `src` (a connector may define a health check
    both as a connector method and as a module-level helper of the same name)."""
    return [m.group(1) for m in re.finditer(
        r"\n[ \t]*def\s+" + re.escape(name) + r"\s*\(.*?\)\s*(?:->[^\n:]+)?:(.*?)(?=\n[ \t]*def |\nclass |\Z)",
        src, re.S)]


def _health_is_real(pkgdir: Path) -> bool:
    """A real health check makes a network call. FortiSOAR connectors define
    check_health in connector.py or operations.py, and it usually delegates to a
    module-level helper (check_health/_check_health/health_check, often in
    connections.py/client.py) that holds the actual request -- so follow one level
    of delegation across those files, testing every definition of a delegated name
    (the connector method and a module helper can share a name), before deciding it
    is only a stub."""
    files = (list(pkgdir.rglob("connector.py")) + list(pkgdir.rglob("operations.py"))
             + list(pkgdir.rglob("connections.py")) + list(pkgdir.rglob("client.py")))
    blob = "\n".join(f.read_text(encoding="latin-1", errors="replace") for f in files)
    for body in _func_bodies(blob, "check_health"):
        if _HEALTH_REAL.search(body):
            return True
        # Delegation: check_health(config) / _check_health(...) / self._health(...)
        for callee in re.findall(r"(?:self\.)?([A-Za-z_][A-Za-z0-9_]*(?:health|check)[A-Za-z0-9_]*)\s*\(", body):
            if any(_HEALTH_REAL.search(h) for h in _func_bodies(blob, callee)):
                return True
    return False


def grade_connector(conn_dir: Path) -> Grade | None:
    """Grade a single ``content/connectors/<slug>/`` directory."""
    meta_f = conn_dir / "meta.yaml"
    meta = yaml.safe_load(meta_f.read_text()) if meta_f.exists() else {}
    info_f = _info_path(conn_dir)
    if info_f is None:
        return None
    info = json.loads(info_f.read_text())
    pkgdir = info_f.parent
    ops = info.get("operations", []) or []
    n = max(len(ops), 1)
    params = [p for o in ops for p in (o.get("parameters") or [])]
    opnames = " ".join((o.get("operation", "") + " " + o.get("title", "")).lower() for o in ops)

    out_frac = sum(1 for o in ops if o.get("output_schema")) / n
    op_desc = sum(1 for o in ops if (o.get("description") or "").strip()) / n
    p_doc = sum(1 for p in params if (p.get("tooltip") or p.get("description"))) / max(len(params), 1)
    health = _health_is_real(pkgdir)
    pickers = sum(1 for p in params if p.get("apiOperation") or p.get("dynamicValues"))
    cfg = (info.get("configuration", {}) or {}).get("fields", []) if isinstance(info.get("configuration"), dict) else []
    secret_fields = [c for c in cfg if c.get("name", "").lower() in _SECRET_FIELDS]
    pw_ok = (not secret_fields) or all(c.get("type") == "password" for c in secret_fields)
    icons = any(pkgdir.glob("images/*"))
    reqs = (pkgdir / "requirements.txt").exists()
    source = bool(meta.get("source"))
    verified = bool(meta.get("tested") or meta.get("verified"))
    latin = _latin1_clean(pkgdir)
    use_cases = len(meta.get("use_cases") or [])

    # Measured test signals, written into meta.yaml from the source repo by
    # scripts/populate_test_signals.py (offline/e2e suites present, line
    # coverage %). Absent block -> no evidence -> scores zero on this axis.
    tests = meta.get("tests") or {}
    has_offline = bool(tests.get("offline"))
    has_e2e = bool(tests.get("e2e"))
    coverage = float(tests.get("coverage") or 0)
    _COVERAGE_TARGET = 80.0  # coverage at/above this earns the full coverage weight

    enrich = bool(_ENRICH.search(opnames))
    action = bool(_ACTION.search(opnames) or _CRUD.search(opnames))
    ingest = bool(_INGEST.search(opnames))

    quality = (
        22 * out_frac                                   # contracts & chainability
        + 13 * min(len(ops) / 12, 1)                    # capability breadth
        + 10 * (1 if health else 0)                     # real health check
        + (5 * op_desc + 3 * bool(info.get("description")) + 3 * bool(info.get("help_online")) + 2 * p_doc)  # docs (13)
        + (5 * p_doc + (5 if pickers else 0))           # usability (10)
        + (3 if cfg else 0) + (2 if pw_ok else 0)       # config hygiene (5)
        + (3 if reqs else 0) + (3 if icons else 0) + (2 if latin else 0) + (2 if source else 0)  # packaging (10)
        + (4 * has_offline + 4 * has_e2e + 9 * min(coverage / _COVERAGE_TARGET, 1))  # testing (17)
    )
    use_case = (
        25 * (1 if enrich else 0)
        + 30 * (1 if action else 0)
        + 25 * (1 if ingest else 0)
        + 20 * min(use_cases / 2, 1)
    )
    return Grade(
        slug=conn_dir.name,
        n_ops=len(ops),
        quality=round(quality),
        quality_grade=_letter(quality),
        use_case=round(use_case),
        use_case_grade=_letter(use_case),
        signals=dict(
            out_schema_frac=round(out_frac, 2), op_desc_frac=round(op_desc, 2),
            param_doc_frac=round(p_doc, 2), real_health_check=health, dynamic_pickers=pickers,
            config_fields=len(cfg), secrets_typed=pw_ok, icons=icons, requirements=reqs,
            latin1_clean=latin, source_link=source, verified=verified, use_case_tags=use_cases,
            tests_offline=has_offline, tests_e2e=has_e2e, coverage=coverage,
            enrichment=enrich, action=action, ingestion=ingest,
        ),
    )


def grade_all(content: Path) -> list[Grade]:
    grades = [g for d in sorted((content / "connectors").glob("*/"))
              if (g := grade_connector(d)) is not None]
    grades.sort(key=lambda g: (-g.quality, -g.use_case))
    return grades


def report_markdown(grades: list[Grade]) -> str:
    lines = [
        "# Connector grades", "",
        "Generated by `soarshelf grade`. Two axes: **Quality** (how well-built) and "
        "**Use-case fitness** (how much orchestration it enables). See [RUBRIC.md](RUBRIC.md).", "",
        "| Connector | Ops | Quality | Use-case |", "|---|--:|:--:|:--:|",
    ]
    for g in grades:
        lines.append(f"| {g.slug} | {g.n_ops} | {g.quality} ({g.quality_grade}) | {g.use_case} ({g.use_case_grade}) |")
    return "\n".join(lines) + "\n"


def changed_connectors(content: Path, base: str) -> set[str]:
    """Slugs of connectors with any change under content/connectors/<slug>/ since `base`.

    Compares the working tree against the git ref `base`. Returns an empty set when
    nothing under connectors changed (the gate then passes with nothing to check).
    """
    import subprocess
    repo = content.resolve().parent
    rel = content.name + "/connectors/"
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "diff", "--name-only", f"{base}", "--", rel],
            capture_output=True, text=True, check=True,
        ).stdout
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"git diff against {base!r} failed: {e.stderr.strip()}")
    slugs = set()
    for line in out.splitlines():
        parts = line.split("/")
        # content/connectors/<slug>/...
        if len(parts) >= 3 and parts[1] == "connectors":
            slugs.add(parts[2])
    return slugs


def base_grades(content: Path, base: str, slugs: set[str]) -> dict:
    """Grades of `slugs` as they were at git ref `base` (absent slugs are new)."""
    import subprocess, tarfile, tempfile, io
    repo = content.resolve().parent
    found = {}
    with tempfile.TemporaryDirectory() as tmp:
        for slug in slugs:
            rel = f"{content.name}/connectors/{slug}"
            r = subprocess.run(["git", "-C", str(repo), "archive", base, "--", rel],
                               capture_output=True)
            if r.returncode != 0:
                continue  # not present at base: a new connector
            tarfile.open(fileobj=io.BytesIO(r.stdout)).extractall(tmp, filter="data")
        root = Path(tmp) / content.name
        if (root / "connectors").is_dir():
            found = {g.slug: g for g in grade_all(root)}
    return found


def run(content: Path, out: Path | None = None, as_json: bool = False,
        gate: bool = False, min_quality: int = 0, min_use_case: int = 0,
        base: str | None = None) -> int:
    grades = grade_all(content)
    if gate:
        checked = grades
        scope = "all published connectors"
        if base is not None:
            changed = changed_connectors(content, base)
            checked = [g for g in grades if g.slug in changed]
            scope = f"connectors changed since {base}"
            if not checked:
                print(f"grade gate: no connectors changed since {base}; nothing to check.")
                return 0
        before = base_grades(content, base, {g.slug for g in checked}) if base else {}

        def fails(g):
            if g.quality >= min_quality and g.use_case >= min_use_case:
                return False
            # An existing connector already under the floor may still be improved:
            # it fails only if either axis drops. New connectors must meet the floor.
            old = before.get(g.slug)
            return old is None or g.quality < old.quality or g.use_case < old.use_case

        failures = [g for g in checked if fails(g)]
        print(f"grade gate: {scope}; floor quality>={min_quality}, use-case>={min_use_case}"
              f" (existing connectors under the floor pass if no axis drops)")
        for g in checked:
            mark = "FAIL" if g in failures else "ok"
            old = before.get(g.slug)
            was = f" [was {old.quality}/{old.use_case}]" if old else " [new]" if base else ""
            print(f"  [{mark}] {g.slug}: quality {g.quality} ({g.quality_grade}), "
                  f"use-case {g.use_case} ({g.use_case_grade}){was}")
        if failures:
            print(f"\n{len(failures)} connector(s) below the bar. See docs/RUBRIC.md for how each "
                  f"dimension is scored and the fastest ways to raise a grade.")
            return 1
        print("\nAll checked connectors pass.")
        return 0
    if as_json:
        print(json.dumps([g.to_dict() for g in grades], indent=1))
    else:
        print(report_markdown(grades))
    if out is not None:
        out.write_text(report_markdown(grades))
    return 0
