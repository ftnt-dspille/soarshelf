#!/usr/bin/env python3
"""Measure each connector's test signals from its LOCAL source repo and write a
`tests:` block (offline, e2e, coverage) into the shelf meta.yaml.

Local maintenance tool: reads source repos that are not present in CI. Run from
the soarshelf repo root. Idempotent (re-inserts the tests block each run).
"""
import glob, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOME = Path.home() / "PycharmProjects"
PYFSR = HOME / "pyfsr/.venv/bin/python"
LOCAL = {}
for base in [HOME, HOME / "ConnectorsV2"]:
    if base.is_dir():
        for d in base.iterdir():
            if d.is_dir():
                LOCAL[d.name.lower()] = d

def variants(name):
    n = name.lower(); outs = {n, n.replace('_', '-')}
    for suf in ('-v2', 'v2', '_dev', '-dev'):
        if n.endswith(suf): outs.add(n[:-len(suf)])
    outs.add(re.sub(r'v2$', '', n))
    outs |= {f"connector-{x}" for x in list(outs)}
    return outs

def find_repo(pkg):
    for v in variants(pkg):
        if v in LOCAL: return LOCAL[v]
    return None

def pkg_dir(repo):
    hits = [p.parent for p in repo.rglob("connector.py")
            if '.venv' not in p.parts and 'site-packages' not in p.parts]
    hits.sort(key=lambda p: len(p.parts))
    return hits[0] if hits else None

E2E_HINTS = ("live.yaml", "test_live", "use_cases_e2e", "/live/", "e2e")

def measure(slug, pkg):
    repo = find_repo(pkg)
    res = {"slug": slug, "pkg": pkg, "repo": str(repo) if repo else None,
           "offline": False, "e2e": False, "coverage": 0.0, "note": ""}
    if not repo:
        res["note"] = "no local source repo"; return res
    tdir = repo / "tests"
    testfiles = list(repo.rglob("test_*.py"))
    res["offline"] = any("offline" in f.name or (f.name.startswith("test_") and "live" not in f.name and "e2e" not in f.name) for f in testfiles) or (tdir / "test_offline.py").exists()
    res["e2e"] = any(any(h in str(f).lower() for h in E2E_HINTS) for f in list(testfiles) + list(repo.glob("*.yaml")))
    pd = pkg_dir(repo)
    if not tdir.is_dir() or pd is None:
        res["note"] = "no tests/ or no package dir"; return res
    py = repo / ".venv/bin/python"
    if not py.exists() or subprocess.run([str(py), "-c", "import pytest_cov"], capture_output=True).returncode != 0:
        py = PYFSR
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
    txt = re.sub(r"(?ms)^tests:\n(?:  .*\n)*", "", txt)  # drop existing
    txt, n = re.subn(r"(?m)^(version:.*\n)", r"\1" + block, txt, count=1)
    if n == 0: txt = block + txt
    meta.write_text(txt)

def main():
    jobs = []
    for meta in sorted(glob.glob('content/connectors/*/meta.yaml')):
        slug = meta.split('/')[2]
        pkgs = glob.glob(f'content/connectors/{slug}/package/*/')
        pkg = os.path.basename(pkgs[0].rstrip('/')) if pkgs else ''
        jobs.append((slug, pkg))
    results = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for r in ex.map(lambda sp: measure(*sp), jobs):
            results.append(r); write_meta(r["slug"], r)
            print(f"{r['slug'][:40]:<40} off={int(r['offline'])} e2e={int(r['e2e'])} cov={r['coverage']:>5} {r['note']}")
    Path("/tmp/test_signals.json").write_text(json.dumps(results, indent=2))
    meas = [r for r in results if r["repo"]]
    print(f"\n{len(results)} connectors | source located {len(meas)} | "
          f"cov>0 {sum(1 for r in results if r['coverage']>0)} | "
          f"mean cov(measured) {round(sum(r['coverage'] for r in meas)/max(len(meas),1),1)}")

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parents[1])
    main()
