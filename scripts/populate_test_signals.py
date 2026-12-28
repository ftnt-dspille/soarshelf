#!/usr/bin/env python3
"""Measure each connector's test signals from its LOCAL source repo and write a
`tests:` block (offline, e2e, coverage) into the shelf meta.yaml.

Local maintenance tool: reads source repos that are not present in CI. Run from
the soarshelf repo root. Idempotent (re-inserts the tests block each run).

A connector whose source repo cannot be found is SKIPPED with a printed reason
and its meta.yaml left untouched -- nothing is ever zeroed for a missing repo.
Useful flags: --only slug[,slug...] to measure just those connectors,
--dry-run to measure and print without writing.
"""
import glob, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

def search_roots():
    """Directories whose subdirectories are source repos: the Mac workspaces,
    the lab's labclone set, this repo's scratch/ (card worktrees clone repos
    there), and any extra roots from TEST_SIGNAL_REPOS (os.pathsep-separated)."""
    home = Path.home()
    roots = [home / "PycharmProjects", home / "PycharmProjects" / "connectors",
             home / "agent-workspace" / "repos", REPO_ROOT / "scratch"]
    roots += [Path(p) for p in os.environ.get("TEST_SIGNAL_REPOS", "").split(os.pathsep) if p]
    return [r for r in roots if r.is_dir()]

LOCAL = {}
for base in search_roots():
    for d in sorted(base.iterdir()):
        if d.is_dir() and not d.name.startswith('.'):
            LOCAL.setdefault(d.name.lower(), d)

def variants(name):
    n = name.lower(); outs = {n, n.replace('_', '-')}
    for suf in ('-v2', 'v2', '_dev', '-dev'):
        if n.endswith(suf): outs.add(n[:-len(suf)])
    outs.add(re.sub(r'v2$', '', n))
    outs |= {f"connector-{x}" for x in list(outs)}
    return outs

def source_repo_name(meta):
    """The source repo's own directory name, from the meta.yaml `source:` URL.
    Checkouts are named for the repo, and the repo name is not always a
    variant of the package name (connector-smtp serves the smtp_ng package)."""
    try:
        m = re.search(r"(?m)^source:\s*['\"]?([^'\"\s]+)", meta.read_text())
    except OSError:
        return None
    if not m:
        return None
    m = re.search(r"/([^/]+?)(?:\.git)?/?$", m.group(1))
    return m.group(1).lower() if m else None

def find_repo(pkg, meta=None):
    names = variants(pkg)
    src = source_repo_name(meta) if meta is not None else None
    if src:
        names.add(src)
    for v in names:
        if v in LOCAL: return LOCAL[v]
    return None

def pkg_dir(repo):
    hits = [p.parent for p in repo.rglob("connector.py")
            if '.venv' not in p.parts and 'site-packages' not in p.parts]
    hits.sort(key=lambda p: len(p.parts))
    return hits[0] if hits else None

def pick_python(repo):
    """An interpreter that can run the offline suite with coverage: the repo's
    own .venv first, then the lab/Mac pyfsr venvs, then this python."""
    home = Path.home()
    cands = [repo / ".venv/bin/python", home / "agent-workspace" / "repos" / "pyfsr/.venv/bin/python",
             home / "PycharmProjects" / "libs/pyfsr/.venv/bin/python", Path(sys.executable)]
    for py in cands:
        if py.exists() and subprocess.run(
                [str(py), "-c", "import pytest, pytest_cov"], capture_output=True).returncode == 0:
            return py
    return None

E2E_HINTS = ("live.yaml", "test_live", "use_cases_e2e", "/live/", "e2e")

def measure(slug, pkg):
    meta = Path(f"content/connectors/{slug}/meta.yaml")
    repo = find_repo(pkg, meta)
    res = {"slug": slug, "pkg": pkg, "repo": str(repo) if repo else None,
           "offline": False, "e2e": False, "coverage": 0.0, "note": ""}
    if not repo:
        roots = ", ".join(str(r) for r in search_roots()) or "(none exist)"
        res["note"] = f"skipped: no source repo found (searched: {roots})"
        return res
    tdir = repo / "tests"
    testfiles = list(repo.rglob("test_*.py"))
    res["offline"] = any("offline" in f.name or (f.name.startswith("test_") and "live" not in f.name and "e2e" not in f.name) for f in testfiles) or (tdir / "test_offline.py").exists()
    res["e2e"] = any(any(h in str(f).lower() for h in E2E_HINTS) for f in list(testfiles) + list(repo.glob("*.yaml")))
    pd = pkg_dir(repo)
    if not tdir.is_dir() or pd is None:
        res["note"] = "no tests/ or no package dir"; return res
    py = pick_python(repo)
    if py is None:
        res["note"] = ("skipped: no interpreter with pytest+pytest-cov "
                       "(give the repo a .venv or set TEST_SIGNAL_REPOS)"); return res
    covjson = Path(tempfile.mktemp(suffix=".json"))
    cmd = [str(py), "-m", "pytest", "tests/", "-k", "not live and not Live and not e2e",
           "-p", "no:cacheprovider", "-q", "--no-header",
           f"--cov={pd.relative_to(repo)}", "--cov-report", f"json:{covjson}",
           "--ignore-glob=*live*", "-o", "addopts="]
    try:
        p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=200)
    except subprocess.TimeoutExpired:
        res["note"] = "pytest timeout"; return res
    if covjson.exists():
        try:
            res["coverage"] = round(json.loads(covjson.read_text())["totals"]["percent_covered"], 1)
        except Exception as e:
            res["note"] = f"cov parse: {e}"
        covjson.unlink(missing_ok=True)
    else:
        tail = (p.stdout + p.stderr).strip().splitlines()[-1:] or [""]
        res["note"] = f"no coverage (rc={p.returncode}): {tail[0][:80]}"
    return res

def write_meta(slug, r):
    meta = Path(f"content/connectors/{slug}/meta.yaml")
    txt = meta.read_text()
    block = f"tests:\n  offline: {str(r['offline']).lower()}\n  e2e: {str(r['e2e']).lower()}\n  coverage: {r['coverage']}\n"
    txt = re.sub(r"(?m)^tests:\n(?:  .*\n)*", "", txt)  # drop existing
    txt, n = re.subn(r"(?m)^(version:.*\n)", r"\1" + block, txt, count=1)
    if n == 0: txt = block + txt
    meta.write_text(txt)

def main():
    argv = sys.argv[1:]
    dry = "--dry-run" in argv
    only = None
    if "--only" in argv:
        only = set(argv[argv.index("--only") + 1].split(","))
    jobs = []
    for meta in sorted(glob.glob('content/connectors/*/meta.yaml')):
        slug = meta.split('/')[2]
        if only is not None and slug not in only:
            continue
        pkgs = glob.glob(f'content/connectors/{slug}/package/*/')
        pkg = os.path.basename(pkgs[0].rstrip('/')) if pkgs else ''
        jobs.append((slug, pkg))
    measured, skipped = [], []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for r in ex.map(lambda sp: measure(*sp), jobs):
            if r["repo"] is None or r["note"].startswith("skipped"):
                skipped.append(r)
                print(f"{r['slug'][:40]:<40} SKIPPED: {r['note']}")
                continue
            measured.append(r)
            if not dry:
                write_meta(r["slug"], r)
            print(f"{r['slug'][:40]:<40} off={int(r['offline'])} e2e={int(r['e2e'])} cov={r['coverage']:>5} {r['note']}")
    out = "/tmp/test_signals.json"
    if not dry:
        Path(out).write_text(json.dumps(measured + skipped, indent=2))
    print(f"\n{len(jobs)} connectors | measured {len(measured)} | skipped {len(skipped)} | "
          f"cov>0 {sum(1 for r in measured if r['coverage']>0)} | "
          f"mean cov(measured) {round(sum(r['coverage'] for r in measured)/max(len(measured),1),1)}"
          + (" | dry run, nothing written" if dry else f" | wrote tests blocks + {out}"))

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parents[1])
    main()
