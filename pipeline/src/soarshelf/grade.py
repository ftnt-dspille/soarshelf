"""Grade published connectors on two orthogonal axes.

Quality (Q) = how well-built the connector is: output contracts (declared output schemas
and typed output models), breadth, a real health check, documentation, usability, config
hygiene, packaging, its measured testing (an offline suite, a live/e2e suite, and line
coverage), and saved vendor responses per operation.

Use-case fitness (U) = how much orchestration it enables: enrichment reads, actions
(containment or CRUD), scheduled ingestion, the curated use-case tags on its listing, and
use-case playbooks that were run live on a box.

The two are independent on purpose: a connector can enable rich use cases yet ship
thin (no output schemas), and a polished connector can be read-only. A letter grade
is attached to each score. See docs/RUBRIC.md for the rationale and weights.

Signals are read from each connector's own package (``info.json`` + ``connector.py``)
and its ``meta.yaml`` -- nothing external, so ``grade`` runs offline in CI.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path

import yaml

from . import undo
from .playbookgrade import score_playbooks
from .mockcov import merge_reports, op_level_errors, pwsh_op_errors, pwsh_report, report as mock_report

_ENRICH = re.compile(r"\b(get|list|query|lookup|search|fetch|retrieve|enrich|scan|check|detail|download|read)\b")
_ACTION = re.compile(r"\b(block|unblock|isolat|quarantin|remediat|contain|disable|revoke|suspend|reset|terminate|ban|mute|resolve)\b")
_CRUD = re.compile(r"\b(create|update|delete|add|set|move|assign|post|patch|send|approve|share)\b")
_INGEST = re.compile(r"(fetch|ingest|pull|poll).*?(incident|alert|event|detection|case|ticket|feed|log|message|article|record|indicator|observable|asset|vulnerabilit)|get_.*(incidents|alerts|events|detections)")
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


_INGEST_PB = re.compile(r"^\s*>|\b(init macros|ingest|fetch)\b", re.I)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _is_wrapper(name: str, op_titles: set[str]) -> bool:
    parts = re.split(r"\s*(?::|\s-\s)\s*", name)
    return _norm(name) in op_titles or _norm(parts[-1]) in op_titles


def playbook_quality(pkgdir: Path, info: dict) -> dict | None:
    """The score of the use-case playbooks: the ones ``playbook_shape`` counts as use cases."""
    ops = info.get("operations", []) or []
    titles = {_norm(o.get(k) or "") for o in ops for k in ("title", "operation")} - {""}
    found = score_playbooks(pkgdir, info, lambda n: not _INGEST_PB.search(n) and not _is_wrapper(n, titles))
    if found:
        found["grade"] = _letter(found["score"])
    return found


def playbook_shape(pkgdir: Path, ops: list) -> dict:
    """Classify the packaged playbooks: ingestion chain, one-operation wrappers, real use cases.

    A wrapper is a playbook named after a single operation ("Get Version", "Jira - Create Ticket"):
    it shows nothing about operations used together. A use case is anything else. Heuristic by
    name, so it flags candidates for a human, it does not prove a gap."""
    op_titles = {_norm(o.get("title") or "") for o in ops} | {_norm(o.get("operation") or "") for o in ops}
    op_titles.discard("")
    names: list[str] = []
    for f in pkgdir.rglob("playbooks/playbooks.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except (ValueError, OSError):
            continue
        # Parseable but not the export shape (top-level list/string/null, data or workflows
        # not a list): treat it like unparseable JSON so one bad package cannot crash the grade.
        colls = data.get("data") if isinstance(data, dict) else None
        for coll in colls if isinstance(colls, list) else []:
            wfs = coll.get("workflows") if isinstance(coll, dict) else None
            for w in wfs if isinstance(wfs, list) else []:
                name = w.get("name") if isinstance(w, dict) else None
                names.append(name if isinstance(name, str) else "")
    ingestion = [n for n in names if _INGEST_PB.search(n)]
    rest = [n for n in names if n not in ingestion]
    wrappers = [n for n in rest if _is_wrapper(n, op_titles)]
    return dict(total=len(names), ingestion=len(ingestion), wrappers=len(wrappers),
                use_case=len(rest) - len(wrappers))


_MODEL_MAP = re.compile(r"^(OPERATION|OUTPUT|OP|OUT)_?MODELS$")


def typed_output_ops(pkgdir: Path) -> set[str] | None:
    """Operations that have a typed output model: the keys of the operation-to-model map
    (``OPERATION_MODELS``, ``OUTPUT_MODELS``) in the package's ``typed/`` modules. Read
    statically, so grading never imports connector code. None when the package has no
    such map at all."""
    found = False
    keys: set[str] = set()
    for f in sorted(pkgdir.glob("typed/**/*.py")):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target, value = node.targets[0], node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                target, value = node.target, node.value
            else:
                continue
            if isinstance(target, ast.Name) and _MODEL_MAP.match(target.id) and isinstance(value, ast.Dict):
                found = True
                keys |= {k.value for k in value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    return keys if found else None


_RAN = {"ran", "passed"}


def _live_runs(meta: dict, is_playbook_item: bool) -> tuple[set[str], bool]:
    """(playbook names a ``tested`` entry says ran live, whether any entry ran live).
    A playbook item's run with no names counts as one run of the item."""
    names: set[str] = set()
    ran = False
    for entry in meta.get("tested") or [] if isinstance(meta.get("tested"), list) else []:
        if not isinstance(entry, dict) or str(entry.get("result", "")).lower() not in _RAN:
            continue
        ran = True
        names |= {n for n in entry.get("playbooks") or [] if isinstance(n, str)}
    if ran and not names and is_playbook_item:
        names.add("(item)")
    return names, ran


@lru_cache(maxsize=4)
def linked_playbook_items(content: str) -> dict[str, dict[str, dict]]:
    """connector machine name -> {item slug: {"live": playbook names run live, "ran": bool}}
    for the playbook items and solution packs whose playbooks call that connector."""
    from .refs import scan
    root = Path(content)
    if not (root / "playbooks").is_dir() and not (root / "solution-packs").is_dir():
        return {}
    out: dict[str, dict[str, dict]] = {}
    metas: dict[str, dict] = {}
    for target in scan(root).values():
        item_dir = next((root / k / target.item for k in ("playbooks", "solution-packs")
                         if (root / k / target.item).is_dir()), None)
        if item_dir is None:
            continue                                    # a connector's own bundled samples
        if target.item not in metas:
            mf = item_dir / "meta.yaml"
            try:
                metas[target.item] = (yaml.safe_load(mf.read_text()) or {}) if mf.exists() else {}
            except yaml.YAMLError:
                metas[target.item] = {}
        live, ran = _live_runs(metas[target.item], True)
        for conn in target.connectors:
            out.setdefault(conn, {})[target.item] = {"live": live, "ran": ran}
    return out


def quality_gaps(shape: dict, signals: dict, n_ops: int) -> list[str]:
    """Short, human-readable reasons a connector is thin, shown in the report. Not scored."""
    gaps = []
    if shape["total"] == 0:
        gaps.append("no playbooks")
    elif shape["use_case"] == 0 and shape["ingestion"] == shape["total"]:
        gaps.append("ingestion playbooks only")
    elif shape["use_case"] == 0:
        gaps.append("no use-case playbooks (wrappers/ingestion only)")
    elif shape["use_case"] < 3 and n_ops >= 20:
        gaps.append(f"only {shape['use_case']} use-case playbook(s) for {n_ops} ops")
    if signals["out_schema_frac"] < 0.8:
        gaps.append("output schemas missing")
    if not signals["real_health_check"]:
        gaps.append("stub health check")
    if not signals["verified"]:
        gaps.append("not live-verified")
    if not signals["tests_offline"]:
        gaps.append("no offline tests")
    return gaps


def spec_gaps(signals: dict, n_ops: int) -> list[str]:
    """Gaps against the connector spec that quality_gaps does not cover: operations without a
    typed output model, and use-case playbooks that never ran live. Not scored here; the
    matching points are in grade_connector."""
    gaps = []
    if n_ops and signals.get("typed_models_frac", 1) < 1:
        missing = signals.get("ops_without_typed_model") or []
        gaps.append("no typed output models" if signals["typed_models_frac"] == 0
                    else f"{len(missing)} op(s) without a typed output model: {', '.join(missing[:5])}"
                    + (" ..." if len(missing) > 5 else ""))
    not_live = [i for i, v in (signals.get("linked_playbook_items") or {}).items() if not v["ran"]]
    if not_live:
        gaps.append(f"use-case playbooks not run live: {', '.join(sorted(not_live))}")
    if signals.get("live_use_case_playbooks", 1) == 0:
        gaps.append("no use-case playbook run live")
    return gaps


def undo_gaps(no_undo: list[str], pb_no_undo: list[str]) -> list[str]:
    gaps = []
    if no_undo:
        gaps.append(f"no undo action for: {', '.join(no_undo)}")
    if pb_no_undo:
        gaps.append(f"no playbook undoes: {', '.join(o.split('.', 1)[1] for o in pb_no_undo)}")
    return gaps


def playbook_operations(pkgdir: Path, connector: str) -> dict[str, set[str]]:
    """The operations of ``connector`` that its own packaged playbooks call."""
    found: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            if node.get("connector") == connector and isinstance(node.get("operation"), str):
                found.add(node["operation"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for f in pkgdir.rglob("playbooks/playbooks.json"):
        try:
            walk(json.loads(f.read_text(encoding="utf-8", errors="replace")))
        except (ValueError, OSError):
            continue
    return {connector: found}


def needs_use_case_note(signals: dict, n_ops: int) -> bool:
    """True when one of the three playbook gaps applies: only ingestion playbooks, no
    use-case playbooks (wrappers/ingestion only), or too few use-case playbooks for the
    operation count. The site shows this as a "Needs use-case playbooks" note; a
    connector with 3+ use-case playbooks never qualifies."""
    uc = signals["playbooks_use_case"]
    return signals["playbooks_total"] > 0 and (uc == 0 or (uc < 3 and n_ops >= 20))


def quality_for_item(conn_dir: Path) -> dict | None:
    """A connector's grade-report gaps, shaped for the site's item JSON.

    The site build calls this so the item page and browse cards can show the report's
    gaps without the site parsing the report or re-classifying playbooks. None when the
    directory holds no connector manifest."""
    g = grade_connector(conn_dir)
    if g is None:
        return None
    sg = g.signals
    scored = sg["playbook_quality"]
    return dict(
        gaps=list(sg["gaps"]),
        playbookScore={k: scored[k] for k in ("score", "grade", "graded", "gaps")} if scored else None,
        playbooks={"useCase": sg["playbooks_use_case"], "wrappers": sg["playbooks_wrappers"],
                   "ingestion": sg["playbooks_ingestion"]},
        needsUseCasePlaybooks=needs_use_case_note(sg, g.n_ops),
    )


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
    typed = typed_output_ops(pkgdir)
    no_model = [o.get("operation") for o in ops if o.get("operation") and (typed is None or o["operation"] not in typed)]
    typed_frac = (1 - len(no_model) / n) if ops else 0.0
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
    # Use-case playbooks run live: the connector's own ``tested`` entries that name playbooks,
    # plus the playbook items and solution packs that call this connector and record a live run.
    own_live, _ = _live_runs(meta, False)
    linked = linked_playbook_items(str(conn_dir.resolve().parent.parent)).get(info.get("name", ""), {})
    live_names = set(own_live) | {f"{item}:{n}" for item, v in linked.items() for n in v["live"]}

    # Measured test signals, written into meta.yaml from the source repo by
    # scripts/populate_test_signals.py (offline/e2e suites present, line
    # coverage %). Absent block -> no evidence -> scores zero on this axis.
    tests = meta.get("tests") or {}
    has_offline = bool(tests.get("offline"))
    has_e2e = bool(tests.get("e2e"))
    coverage = float(tests.get("coverage") or 0)
    _COVERAGE_TARGET = 80.0  # coverage at/above this earns the full coverage weight

    # Response mocks (tests/mockpack/, mockpack stubs): saved vendor responses per operation.
    mocks = mock_signals(pkgdir, [o.get("operation") for o in ops if o.get("operation")])

    # A real response for every operation proves what a live suite would, without a live system.
    all_real = bool(ops) and mocks["success_recorded"] == mocks["ops"] == len(ops)

    enrich = bool(_ENRICH.search(opnames))
    action = bool(_ACTION.search(opnames) or _CRUD.search(opnames))
    ingest = bool(_INGEST.search(opnames))

    quality = (
        12 * out_frac + 8 * typed_frac                  # contracts: output schemas (12) + typed output models (8)
        + 12 * min(len(ops) / 12, 1)                    # capability breadth
        + 10 * (1 if health else 0)                     # real health check
        + (4 * op_desc + 3 * bool(info.get("description")) + 3 * bool(info.get("help_online")) + 2 * p_doc)  # docs (12)
        + (5 * p_doc + (5 if pickers else 0))           # usability (10)
        + (3 if cfg else 0) + (2 if pw_ok else 0)       # config hygiene (5)
        + (2 if reqs else 0) + (2 if icons else 0) + (2 if latin else 0) + (2 if source else 0)  # packaging (8)
        + (3 * has_offline + 3 * (has_e2e or all_real) + 7 * min(coverage / _COVERAGE_TARGET, 1))  # testing (13)
        + mocks["points"]                               # response mocks (10): see docs/RUBRIC.md
    )
    cap, cap_gaps = v2_quality_cap(info.get("name", ""), mocks, has_offline)
    quality = min(quality, cap)
    use_case = (
        25 * (1 if enrich else 0)
        + 30 * (1 if action else 0)
        + 25 * (1 if ingest else 0)
        + 10 * min(use_cases / 2, 1)                    # curated use-case tags
        + 10 * min(len(live_names) / 2, 1)              # use-case playbooks run live
    )
    shape = playbook_shape(pkgdir, ops)
    no_undo = undo.missing_in_connector(ops, meta.get("undo_exempt"))
    pb_no_undo = undo.missing_in_playbooks(
        playbook_operations(pkgdir, info.get("name", "")),
        {info.get("name", ""): {str(o.get("operation") or "").lower() for o in ops}})
    use_case = max(0, use_case - min(5 * (len(no_undo) + len(pb_no_undo)), 10))
    scored = playbook_quality(pkgdir, info)
    signals = dict(
        containment_without_undo=no_undo, playbooks_without_undo=pb_no_undo,
        playbook_quality=scored,
        out_schema_frac=round(out_frac, 2), typed_models_frac=round(typed_frac, 2),
        ops_without_typed_model=no_model, live_use_case_playbooks=len(live_names),
        linked_playbook_items={k: {"ran": v["ran"], "live": sorted(v["live"])} for k, v in sorted(linked.items())},
        op_desc_frac=round(op_desc, 2),
        param_doc_frac=round(p_doc, 2), real_health_check=health, dynamic_pickers=pickers,
        config_fields=len(cfg), secrets_typed=pw_ok, icons=icons, requirements=reqs,
        latin1_clean=latin, source_link=source, verified=verified, use_case_tags=use_cases,
        tests_offline=has_offline, tests_e2e=has_e2e, coverage=coverage,
        enrichment=enrich, action=action, ingestion=ingest,
        playbooks_total=shape["total"], playbooks_ingestion=shape["ingestion"],
        playbooks_wrappers=shape["wrappers"], playbooks_use_case=shape["use_case"],
        response_mocks=dict(ops=mocks["ops"], success=mocks["success"], success_recorded=mocks["success_recorded"],
                            error=mocks["error"], error_recorded=mocks["error_recorded"], points=mocks["points"],
                            missing_success=mocks["missing_success"], missing_error=mocks["missing_error"]),
    )
    signals["gaps"] = undo_gaps(no_undo, pb_no_undo) + quality_gaps(shape, signals, len(ops)) + spec_gaps(signals, len(ops)) + mocks["gaps"]
    signals["gaps"] = cap_gaps + signals["gaps"]
    return Grade(
        slug=conn_dir.name,
        n_ops=len(ops),
        quality=round(quality),
        quality_grade=_letter(quality),
        use_case=round(use_case),
        use_case_grade=_letter(use_case),
        signals=signals,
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
        "The **Gaps** column flags thin connectors (heuristic, not scored): only ingestion playbooks, no "
        "use-case playbooks, few for the operation count, missing output schemas, stub health check, "
        "unverified, no tests.", "",
        "| Connector | Ops | Quality | Use-case | Playbook score | Playbooks (use case / wrapper / ingestion) | "
        "Response mocks (success / error-class, of ops) | Gaps |",
        "|---|--:|:--:|:--:|:--:|:--:|:--:|---|",
    ]
    for g in grades:
        sg = g.signals
        pb = f"{sg['playbooks_use_case']} / {sg['playbooks_wrappers']} / {sg['playbooks_ingestion']}"
        rm = sg["response_mocks"]
        scored = sg["playbook_quality"]
        score = f"{scored['score']} ({scored['grade']})" if scored else "-"
        mocks = f"{rm['success']} ({rm['success_recorded']} real) / {rm['error']} of {rm['ops']}"
        lines.append(f"| {g.slug} | {g.n_ops} | {g.quality} ({g.quality_grade}) | {g.use_case} ({g.use_case_grade}) "
                     f"| {score} | {pb} | {mocks} | {'; '.join(sg['gaps']) or '-'} |")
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


_MOCK_CREDIT = {"recorded": 1.0, "derived": 0.5}  # docs/RUBRIC.md: recorded full credit, derived half, synthetic none
_W_SUCCESS, _W_ERROR = 6.0, 4.0
# Everything a v2 connector needs or proves must work offline, with local mocks (docs/RUBRIC.md, "v2 connectors").
# The highest quality score it can reach while part of it cannot run offline (just under the gate's floor), and while
# an operation lacks a real response or a refusal of its own.
_V2_NAME = re.compile(r"v2$", re.I)
_V2_CAP_OFFLINE, _V2_CAP_REAL = 69, 84


def is_v2(name: str) -> bool:
    return bool(_V2_NAME.search(name or ""))


def v2_quality_cap(name: str, mocks: dict, offline_tests: bool) -> tuple[int, list[str]]:
    """(highest quality score, gap lines) for a connector; (100, []) when the rule does not hold it back."""
    n = mocks["ops"]
    if not is_v2(name) or not n:
        return 100, []
    offline, real = [], []
    if mocks["success"] < n:
        offline.append(f"{n - mocks['success']} of {n} operations have no saved response")
    if not mocks["success_recorded"]:
        offline.append("no operation has a real response")
    if not offline_tests:
        offline.append("no offline tests")
    if mocks["success_recorded"] < n:
        real.append(f"{n - mocks['success_recorded']} of {n} operations have no real response")
    if mocks["error"] < n:
        real.append(f"{n - mocks['error']} of {n} operations have no saved refusal")
    if offline:
        return _V2_CAP_OFFLINE, [f"v2 requirement: cannot run fully offline ({'; '.join(offline)}); "
                                 f"quality is held at {_V2_CAP_OFFLINE}"]
    if real:
        return _V2_CAP_REAL, [f"v2 requirement: {'; '.join(real)}; quality is held at {_V2_CAP_REAL}"]
    return 100, []


def mock_signals(pkgdir: Path, ops: list[str]) -> dict:
    """Response-mock signals for one connector package, from the pack's mockpack coverage report (WP6)."""
    pack = pkgdir / "tests" / "mockpack"
    root_pack = pkgdir.parent.parent / "tests" / "mockpack"          # a pack may sit at the connector folder's root
    n = len(ops)
    empty = dict(ops=n, success=0, success_recorded=0, error=0, error_recorded=0, points=0.0,
                 missing_success=list(ops), missing_error=list(ops), gaps=[])
    if n == 0:
        return empty
    reports, op_err = [], {}
    if (pack / "pack.json").exists():
        reports.append(mock_report(pack, ops))
        for k, v in op_level_errors(pack).items():
            op_err.setdefault(k, set()).update(v)
    for d in (pack, root_pack):                                     # a PowerShell connector's recorded cmdlet runs
        if (d / "pwsh" / "cases").is_dir():
            reports.append(pwsh_report(d, ops))
            for k, v in pwsh_op_errors(d).items():
                op_err.setdefault(k, set()).update(v)
    if not reports:
        return {**empty, "gaps": ["no response mocks: tests/mockpack/ holds no pack"]}
    rep = merge_reports(reports, ops)
    succ_credit, err_credit = [], []
    success = success_rec = error = error_rec = 0
    missing_s, missing_e, signin_only = [], [], []
    for op in ops:
        o = rep["operations"].get(op) or {"success": False, "error_classes": [], "cases": {}}
        ok = [c["provenance"] for c in o["cases"].values() if c["kind"] == "success"]
        # An error class counts only when the operation's own call errors (docs/RUBRIC.md):
        # a sign-in failure is the same stub for every operation and shows nothing about this one.
        er = [c["provenance"] for name, c in o["cases"].items()
              if c["kind"] == "error" and name in op_err.get(op, set())]
        best_ok = max((_MOCK_CREDIT.get(p, 0.0) for p in ok), default=0.0)
        best_er = max((_MOCK_CREDIT.get(p, 0.0) for p in er), default=0.0)
        succ_credit.append(best_ok)
        err_credit.append(best_er)
        if o["success"]:
            success += 1
        else:
            missing_s.append(op)
        success_rec += int(best_ok == 1.0)
        if er:
            error += 1
        else:
            missing_e.append(op)
            if o["error_classes"]:
                signin_only.append(op)
        error_rec += int(best_er == 1.0)
    points = _W_SUCCESS * sum(succ_credit) / n + _W_ERROR * sum(err_credit) / n
    gaps = [g for g in rep["gaps"] if g.split(":", 1)[0] in set(ops)]
    gaps += [f"{op}: error mocks are sign-in failures only" for op in signin_only]
    return dict(ops=n, success=success, success_recorded=success_rec, error=error, error_recorded=error_rec,
                points=round(points, 2), missing_success=missing_s, missing_error=missing_e, gaps=gaps)


def mock_percent(g: Grade) -> float:
    rm = g.signals["response_mocks"]
    return 100.0 * rm["success"] / rm["ops"] if rm["ops"] else 100.0


def mock_summary(g: Grade) -> str:
    rm = g.signals["response_mocks"]
    return (f"mocks {rm['success']}/{rm['ops']} ops with a success mock ({rm['success_recorded']} recorded), "
            f"{rm['error']}/{rm['ops']} with an error-class mock")


def run(content: Path, out: Path | None = None, as_json: bool = False,
        gate: bool = False, min_quality: int = 0, min_use_case: int = 0,
        base: str | None = None, widgets: bool = False, min_mocks: int = 0) -> int:
    if widgets:
        if gate:
            raise SystemExit("the grade gate covers connectors only; drop --gate with --widgets")
        wgrades = grade_widgets(content)
        if as_json:
            print(json.dumps([g.to_dict() for g in wgrades], indent=1))
        else:
            print(widget_report_markdown(wgrades))
        if out is not None:
            out.write_text(widget_report_markdown(wgrades))
        return 0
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
        # Opt-in response-mock floor (off by default): changed connectors must have a success mock for at least
        # min_mocks percent of their operations. Existing connectors are not held to it until someone changes them.
        if min_mocks:
            failures += [g for g in checked if g not in failures and mock_percent(g) < min_mocks]
        print(f"grade gate: {scope}; floor quality>={min_quality}, use-case>={min_use_case}"
              f" (existing connectors under the floor pass if no axis drops)"
              + (f"; response-mock floor {min_mocks}% of operations" if min_mocks else ""))
        for g in checked:
            mark = "FAIL" if g in failures else "ok"
            old = before.get(g.slug)
            was = f" [was {old.quality}/{old.use_case}]" if old else " [new]" if base else ""
            print(f"  [{mark}] {g.slug}: quality {g.quality} ({g.quality_grade}), "
                  f"use-case {g.use_case} ({g.use_case_grade}){was}; {mock_summary(g)}")
            for gap in g.signals["gaps"]:
                if gap.startswith("v2 requirement:"):
                    print(f"         {gap}")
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


# --- widgets -----------------------------------------------------------------------
# One quality grade per widget, 0-100, built from its committed package (content/widgets/<slug>/package/).
# Same letters and gate-free reporting as connectors; the weights are in docs/RUBRIC.md ("Widgets").

_WIDGET_TEXT = (".js", ".html", ".htm", ".ts")
_REGISTER = re.compile(r"addEventListener\s*\(|\bsetInterval\s*\(|\$interval\s*\(|"
                       r"new\s+(?:Mutation|Resize|Intersection)Observer\s*\(|\.subscribe\s*\(")
_UNREGISTER = re.compile(r"removeEventListener\s*\(|clearInterval\s*\(|\$interval\.cancel\s*\(|"
                         r"\.disconnect\s*\(|\.unobserve\s*\(|\.unsubscribe\s*\(")
_DESTROY = re.compile(r"""\$on\s*\(\s*['"]\$destroy['"]""")
_CONTROLLER_DEF = re.compile(r"""\.controller\s*\(\s*['"]([^'"]+)['"]""")
_CONTROLLER_USE = re.compile(r"""ng-controller\s*=\s*["']([^"'{}]+)["']""")
_ASSET = re.compile(r"""["'(](widgetAssets/[^"'\s)?#]+)""")
_CONFIG_FIELD = re.compile(r"\bconfig\.([A-Za-z_]\w*)")
_PLACEHOLDER = re.compile(
    r"one-line description|your (?:team|name|company|org)\b|lorem ipsum|\bTODO\b|\bTBD\b|"
    r"description goes here|changeme|placeholder", re.I)
_LOCAL_HOST = re.compile(r"""(?:https?://)?(?:localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|"""
                         r"""172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)(?::\d+)?""")
_ABS_URL = re.compile(r"""https?://([A-Za-z0-9.-]+\.[A-Za-z]{2,})""")
_BENIGN = re.compile(r"(^|\.)(w3\.org|fortinet\.com|fortisoar\.com|github\.com|githubusercontent\.com|"
                     r"fontawesome\.com|cdnjs\.cloudflare\.com|jsdelivr\.net|unpkg\.com|googleapis\.com|"
                     r"gstatic\.com|example\.(?:com|net|org))$", re.I)
_TEST_NAME = re.compile(r"(^|[._-])(test|spec)s?([._-]|\.)|\.(test|spec)\.", re.I)


@dataclass
class WidgetGrade:
    slug: str
    name: str
    version: str
    quality: int
    quality_grade: str
    dimensions: dict            # label -> (points earned, points possible)
    lint: dict | None           # {"errors": n, "warnings": n} when the devkit linter ran, else None

    def to_dict(self) -> dict:
        return {**asdict(self), "dimensions": {k: list(v) for k, v in self.dimensions.items()}}

    @property
    def gaps(self) -> list[str]:
        """Dimensions that lost points, most expensive first, as short phrases."""
        short = [(k, v) for k, v in self.dimensions.items() if v[0] < v[1]]
        short.sort(key=lambda kv: kv[1][0] - kv[1][1])
        return [f"{k} {v[0]:g}/{v[1]}" for k, v in short]


def _texts(pkg: Path, suffixes: tuple[str, ...]) -> dict[str, str]:
    out = {}
    for f in sorted(pkg.rglob("*")):
        if f.is_file() and f.suffix.lower() in suffixes and "/node_modules/" not in f.as_posix():
            if _vendored_path(f):
                continue
            out[f.relative_to(pkg).as_posix()] = f.read_text(encoding="utf-8", errors="replace")
    return out


def _vendored_path(f: Path) -> bool:
    name = f.name.lower()
    return ".min." in name or "/vendor/" in f.as_posix() or "graph-bundle" in name


def _widget_top(pkg: Path) -> Path | None:
    infos = sorted(pkg.glob("*/info.json"))
    return infos[0].parent if infos else None


def grade_widget(widget_dir: Path, lint: list[tuple[str, str, str, str]] | None = None) -> WidgetGrade | None:
    """Grade a single ``content/widgets/<slug>/`` directory. ``lint`` are the devkit linter's findings
    (see package.lint_findings); None leaves the lint dimension unscored and flagged."""
    pkg = widget_dir / "package"
    top = _widget_top(pkg) if pkg.is_dir() else None
    if top is None:
        return None
    try:
        info = json.loads((top / "info.json").read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        info = {}
    name, version = str(info.get("name") or ""), str(info.get("version") or "")
    js = _texts(top, (".js", ".ts"))
    html = _texts(top, (".html", ".htm"))
    files_all = {**js, **html}
    blob_js = "\n".join(js.values())
    blob_html = "\n".join(html.values())
    rel = lambda p: p  # noqa: E731 - keys are already relative to the widget folder

    # A. Identity: folder, controllers and asset paths agree with the manifest.
    folder_ok = top.name == name or top.name == f"{name}-{version}"
    defined = set(_CONTROLLER_DEF.findall(blob_js))
    used = set(_CONTROLLER_USE.findall(blob_html))
    controllers_ok = bool(defined) and used <= defined if used else bool(defined) or not used
    refs = {a for text in files_all.values() for a in _ASSET.findall(text)}
    resolved = sum(1 for a in refs if (top / a).is_file())
    assets = resolved / len(refs) if refs else 1.0
    a_pts = 5 * folder_ok + 5 * controllers_ok + 10 * assets

    # B. Lifecycle: every registered listener, timer or observer has a cleanup, and $destroy exists.
    registrations = sum(len(_REGISTER.findall("\n".join(l for l in t.splitlines() if "$destroy" not in l)))
                        for t in files_all.values())
    cleanups = sum(len(_UNREGISTER.findall(t)) for t in files_all.values())
    destroy = any(_DESTROY.search(t) for t in files_all.values())
    if registrations == 0:
        b_pts = 15.0
    else:
        b_pts = 15 * min(cleanups / registrations, 1) * (1 if destroy else 0.5)

    # C. Edit config defaults: every config field the editor shows has a default in its controller.
    edit_html = html.get("edit.html", "")
    edit_js = js.get("edit.controller.js", "")
    fields = sorted(set(_CONFIG_FIELD.findall(edit_html)))
    if not (top / "edit.html").is_file() or not fields:
        c_pts = 10.0
    else:
        # A default is a `config.<field>` assignment, or the field named as a key of the defaults object.
        c_pts = 10 * sum(1 for f in fields if re.search(
            rf"\bconfig\.{re.escape(f)}\b|\b{re.escape(f)}\s*:|['\"]{re.escape(f)}['\"]", edit_js)) / len(fields)

    # D. Tests: a suite shipped with the widget (coverage can't be measured from the package).
    names = [p.name for p in top.rglob("*") if p.is_file()]
    has_tests = any(_TEST_NAME.search(n) for n in names) or any(
        p.is_dir() and p.name.lower() in ("test", "tests", "__tests__", "spec") for p in top.rglob("*"))
    has_fixtures = any("fixture" in p.as_posix().lower() for p in top.rglob("*.json"))
    d_pts = 6 * has_tests + 4 * has_fixtures

    # E. Documentation with screenshots.
    readme = next((top / n for n in ("README.md", "readme.md", "Readme.md") if (top / n).is_file()), None)
    images = [p for p in top.rglob("*") if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif")]
    shown = False
    if readme:
        text = readme.read_text(encoding="utf-8", errors="replace")
        shown = any((readme.parent / m).is_file() for m in re.findall(r"!\[[^\]]*\]\(([^)\s]+)", text)) or \
            any((readme.parent / m).is_file() for m in re.findall(r"""<img[^>]+src=["']([^"']+)""", text))
    e_pts = (7 if readme else 0) + (8 if shown else 4 if images else 0)

    # F. Manifest text: no template placeholders left in what the picker and the card show.
    meta_block = info.get("metadata") if isinstance(info.get("metadata"), dict) else {}
    texts = [str(info.get("title") or ""), str(info.get("subTitle") or ""), str(meta_block.get("description") or ""),
             str(meta_block.get("publisher") or "")]
    hits = sum(1 for t in texts if _PLACEHOLDER.search(t))
    empty = sum(1 for t in texts[:2] if not t.strip())
    f_pts = max(0.0, 10 - 5 * min(hits, 2) - 2 * empty)

    # G. Data access: no hard-coded hosts or addresses in the code; data comes through FortiSOAR's own APIs.
    code = "\n".join(files_all.values())
    external = {m.group(1).lower() for m in _ABS_URL.finditer(code) if not _BENIGN.search(m.group(1))}
    local = len(_LOCAL_HOST.findall(code))
    g_pts = max(0.0, 10 - 3 * min(len(external), 2) - 4 * min(local, 1))

    # H. Devkit lint: errors cost 3, warnings 1.
    if lint is None:
        h_pts, lint_counts = 0.0, None
    else:
        errors = sum(1 for sev, *_ in lint if sev == "error")
        warnings = sum(1 for sev, *_ in lint if sev != "error")
        h_pts, lint_counts = max(0.0, 10 - 3 * errors - warnings), {"errors": errors, "warnings": warnings}

    dims = {
        "identity": (a_pts, 20), "lifecycle": (b_pts, 15), "edit defaults": (c_pts, 10),
        "tests": (d_pts, 10), "docs and screenshots": (e_pts, 15), "manifest text": (f_pts, 10),
        "data access": (g_pts, 10), "devkit lint": (h_pts, 10),
    }
    quality = round(sum(p for p, _ in dims.values()))
    return WidgetGrade(slug=widget_dir.name, name=name, version=version, quality=quality,
                       quality_grade=_letter(quality),
                       dimensions={k: (round(p, 1), w) for k, (p, w) in dims.items()}, lint=lint_counts)


def grade_widgets(content: Path, lint: bool = True) -> list[WidgetGrade]:
    """Grade every widget. The devkit linter runs when it is available (SOARSHELF_WIDGET_LINT); else lint is not run."""
    from .package import lint_findings, read_dir

    out = []
    for d in sorted((content / "widgets").glob("*/")):
        pkg = d / "package"
        findings = None
        if lint and pkg.is_dir() and (top := _widget_top(pkg)) is not None:
            findings = lint_findings(read_dir(pkg), top.name)
        g = grade_widget(d, findings)
        if g is not None:
            out.append(g)
    out.sort(key=lambda g: (-g.quality, g.slug))
    return out


def widget_report_markdown(grades: list[WidgetGrade]) -> str:
    lines = [
        "# Widget grades", "",
        "Generated by `soarshelf grade --widgets --out docs/widget-grades.md`. One quality grade per widget, "
        "0-100, from its committed package and the devkit's AngularJS linter. The dimensions and weights are in "
        "[RUBRIC.md](RUBRIC.md#widgets). Gaps list the dimensions that lost points.", "",
        "| Widget | Version | Quality | Lint (errors / warnings) | Gaps |", "|---|---|:--:|:--:|---|",
    ]
    for g in grades:
        lint = "not run" if g.lint is None else f"{g.lint['errors']} / {g.lint['warnings']}"
        lines.append(f"| {g.slug} | {g.version} | {g.quality} ({g.quality_grade}) | {lint} | "
                     f"{'; '.join(g.gaps) or 'none'} |")
    return "\n".join(lines) + "\n"
