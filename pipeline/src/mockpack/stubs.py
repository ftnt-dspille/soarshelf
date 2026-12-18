"""The mockpack stored format: WireMock stub mappings, one stub per file, plus a small pack.json.

Layout, per connector package (the folder that holds info.json):

    package/<package>/tests/mockpack/
        pack.json                 pack name, auth profile and its options, route mounts, permission rules
        recording.json            the live recording plan (optional; read by `mockpack record`)
        mappings/<op>--<case>--<NN>.json   one WireMock stub mapping per stored vendor exchange

Each stub is a standard WireMock mapping (request matcher on method and urlPath, response with status, headers,
jsonBody / body / base64Body, scenarioName with requiredScenarioState and newScenarioState for ordered steps).
Mockpack keeps its own facts under metadata.mockpack: connector, operation, case, variant, kind, provenance
(recorded or derived), data_class, source, the connector config and params used, the expected result or error,
and the exchange details WireMock's matcher does not need (query, request headers and body). The subset is
documented in docs/MOCKS.md; anything outside it is ignored by mockpack and not written.

A case with no vendor exchange (a purely local operation) is stored as one marker stub with local true; the
server never routes to a marker.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .sanitize import assert_clean

PACK_DIR = Path("tests") / "mockpack"
FORMAT = "mockpack-stub/1"
KINDS = ("success", "error")
VARIANTS = ("normal", "empty", "paged", "large", "partial", "refusal", "400", "401", "403", "404", "409",
            "429", "5xx")
PROVENANCE = ("recorded", "derived")
DATA_CLASSES = ("tenant", "public")
PROFILES = ("none", "oauth2", "static-bearer", "api-key", "basic", "hmac", "session-cookie")
CASE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
STUB_NAME = re.compile(r"^(?P<op>[A-Za-z0-9_]+)--(?P<case>[a-z0-9][a-z0-9-]*)--(?P<step>\d{2})\.json$")

# Quality points for response mocks (docs/RUBRIC.md, Quality axis). Success mocks carry most of it.
W_SUCCESS = 6.0
W_ERROR = 4.0
DERIVED_CREDIT = 0.5

_CASE_KEYS = ("connector", "connector_version", "operation", "case", "variant", "kind", "provenance",
              "data_class", "source", "note", "config", "params", "result", "error", "result_truncated")


def pack_dir(top: Path) -> Path:
    return top / PACK_DIR


def package_top(conn_dir: Path) -> Path | None:
    """The folder holding info.json for a content/connectors/<slug>/ directory, or None."""
    if (conn_dir / "info.json").exists():
        return conn_dir
    hits = sorted(conn_dir.glob("package/**/info.json"))
    return hits[0].parent if hits else None


def operation_names(top: Path) -> list[str]:
    """Every operation the connector declares in info.json (health_check included)."""
    info = json.loads((top / "info.json").read_text(encoding="utf-8"))
    return [o.get("operation") for o in info.get("operations", []) or [] if o.get("operation")]


def read_pack_meta(top: Path) -> dict:
    f = pack_dir(top) / "pack.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


# -- mock dict <-> stubs -----------------------------------------------------------------------------

def stubs_for_case(mock: dict) -> list[tuple[str, dict]]:
    """(file name, WireMock stub) for one case. The case dict is the in-memory form used by the recorder,
    the replay engine and the tests: operation, case, kind, provenance, config, params, exchanges, result, error."""
    op, case = mock["operation"], mock["case"]
    case_meta = {k: mock[k] for k in _CASE_KEYS if k in mock}
    scenario = f"{op}/{case}"
    stored = [ex for ex in mock.get("exchanges") or []
              if not (ex.get("auth") and int(ex["response"]["status"]) < 400)]
    if not stored:
        stub = {"name": f"{op} {case} (local, no vendor exchange)", "scenarioName": scenario,
                "requiredScenarioState": "Started", "newScenarioState": "Done", "priority": 10,
                "request": {"method": "GET", "urlPath": f"/__mockpack/local/{op}/{case}"},
                "response": {"status": 204},
                "metadata": {"mockpack": {"local": True, "operation": op, "case": case, "step": 0,
                                          "kind": mock["kind"], "provenance": mock["provenance"],
                                          "case_meta": case_meta}}}
        return [(f"{op}--{case}--00.json", stub)]
    out = []
    for i, ex in enumerate(stored, 1):
        resp = ex["response"]
        response: dict = {"status": int(resp["status"]), "headers": resp.get("headers") or {}}
        enc, body = resp.get("body_encoding", "json"), resp.get("body")
        if enc == "json":
            response["jsonBody"] = body
        elif enc == "base64":
            response["base64Body"] = body
        else:
            response["body"] = body or ""
        mp = {"operation": op, "case": case, "step": i, "kind": mock["kind"], "provenance": mock["provenance"],
              "auth": bool(ex.get("auth")),
              "exchange": {"host": ex["request"].get("host", ""), "query": ex["request"].get("query") or {},
                           "headers": ex["request"].get("headers") or {}, "body": ex["request"].get("body"),
                           "truncated": resp.get("truncated")}}
        if i == 1:
            mp["case_meta"] = case_meta
        stub = {
            "name": f"{op} {case} step {i}",
            "scenarioName": scenario,
            "requiredScenarioState": "Started" if i == 1 else f"step-{i - 1}",
            "newScenarioState": f"step-{i}",
            "priority": 5,
            "request": {"method": ex["request"]["method"], "urlPath": ex["request"]["path"]},
            "response": response,
            "metadata": {"mockpack": mp},
        }
        out.append((f"{op}--{case}--{i:02d}.json", stub))
    return out


def _exchange_from_stub(stub: dict) -> dict:
    mp = stub["metadata"]["mockpack"]
    ex = mp.get("exchange") or {}
    resp = stub["response"]
    if "jsonBody" in resp:
        body, enc = resp["jsonBody"], "json"
    elif "base64Body" in resp:
        body, enc = resp["base64Body"], "base64"
    else:
        body, enc = resp.get("body", ""), "text"
    response = {"status": resp["status"], "headers": resp.get("headers") or {}, "body": body, "body_encoding": enc}
    if ex.get("truncated"):
        response["truncated"] = ex["truncated"]
    return {"auth": bool(mp.get("auth")),
            "request": {"method": stub["request"]["method"], "host": ex.get("host", ""),
                        "path": stub["request"]["urlPath"], "query": ex.get("query") or {},
                        "headers": ex.get("headers") or {}, "body": ex.get("body")},
            "response": response}


def validate_stub(stub: object, rel: str, ops: list[str] | None = None) -> list[str]:
    if not isinstance(stub, dict):
        return [f"{rel}: not a JSON object"]
    errs = []
    req, resp = stub.get("request"), stub.get("response")
    if not isinstance(req, dict) or not isinstance(req.get("method"), str) or not str(req.get("urlPath", "")).startswith("/"):
        errs.append(f"{rel}: request needs method and urlPath (starting with /)")
    if not isinstance(resp, dict) or not isinstance(resp.get("status"), int):
        errs.append(f"{rel}: response needs an integer status")
    if not stub.get("scenarioName") or not stub.get("newScenarioState"):
        errs.append(f"{rel}: scenarioName and newScenarioState are required")
    mp = (stub.get("metadata") or {}).get("mockpack") if isinstance(stub.get("metadata"), dict) else None
    if not isinstance(mp, dict):
        errs.append(f"{rel}: metadata.mockpack missing")
        return errs
    m = STUB_NAME.match(Path(rel).name)
    if not m or m.group("op") != mp.get("operation") or m.group("case") != mp.get("case"):
        errs.append(f"{rel}: file name must be <operation>--<case>--<NN>.json matching its metadata")
    if ops is not None and mp.get("operation") not in ops:
        errs.append(f"{rel}: operation {mp.get('operation')!r} is not in info.json")
    if mp.get("kind") not in KINDS:
        errs.append(f"{rel}: kind must be one of {KINDS}")
    if mp.get("provenance") not in PROVENANCE:
        errs.append(f"{rel}: provenance must be one of {PROVENANCE}")
    if mp.get("local"):
        return errs
    cm = mp.get("case_meta") if mp.get("step") == 1 else None
    if mp.get("step") == 1 and not isinstance(cm, dict):
        errs.append(f"{rel}: the first step carries case_meta")
    return errs


def load_pack(top: Path) -> tuple[dict, dict[tuple[str, str], dict], list[str]]:
    """(pack meta, {(operation, case): case dict}, problems) read from the stub mappings."""
    problems: list[str] = []
    meta = read_pack_meta(top)
    groups: dict[tuple[str, str], list[tuple[int, dict]]] = {}
    mdir = pack_dir(top) / "mappings"
    for f in sorted(mdir.glob("*.json")) if mdir.is_dir() else []:
        rel = f.relative_to(top).as_posix()
        try:
            stub = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            problems.append(f"{rel}: unreadable JSON ({exc.__class__.__name__})")
            continue
        errs = validate_stub(stub, rel)
        if errs:
            problems.extend(errs)
            continue
        mp = stub["metadata"]["mockpack"]
        groups.setdefault((mp["operation"], mp["case"]), []).append((int(mp["step"]), stub))
    cases: dict[tuple[str, str], dict] = {}
    for (op, case), items in groups.items():
        items.sort(key=lambda t: t[0])
        head = next((s["metadata"]["mockpack"] for _, s in items if s["metadata"]["mockpack"].get("case_meta")), None)
        if head is None:
            problems.append(f"{op}/{case}: no case metadata in its stubs")
            continue
        mock = {"format": FORMAT, **head["case_meta"], "operation": op, "case": case,
                "exchanges": [] if any(s["metadata"]["mockpack"].get("local") for _, s in items)
                else [_exchange_from_stub(s) for _, s in items]}
        cases[(op, case)] = mock
    return meta, cases, problems


def write_case(top: Path, mock: dict, forbidden: list[str]) -> list[Path]:
    """Replace this case's stub files in the pack with the stubs for `mock`. Refuses on any leak."""
    mdir = pack_dir(top) / "mappings"
    mdir.mkdir(parents=True, exist_ok=True)
    for old in mdir.glob(f"{mock['operation']}--{mock['case']}--*.json"):
        old.unlink()
    written = []
    for name, stub in stubs_for_case(mock):
        text = json.dumps(stub, indent=2, ensure_ascii=True) + "\n"
        assert_clean(text, forbidden)
        path = mdir / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def ensure_pack_meta(top: Path, connector: str, profile: str = "none") -> Path:
    """Create pack.json with the connector's name when it does not exist. Existing files are never changed."""
    f = pack_dir(top) / "pack.json"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"pack": connector, "connector": connector,
                                 "auth": {"profile": profile, "options": {}}, "mounts": [],
                                 "permissions": []}, indent=2) + "\n", encoding="utf-8")
    return f


# -- coverage and grading -----------------------------------------------------------------------------

def validate_case(mock: dict, ops: list[str] | None = None) -> list[str]:
    """Problems with a loaded case (a stored case must have a kind, provenance and a known operation)."""
    errs = []
    op = mock.get("operation")
    if ops is not None and op not in ops:
        errs.append(f"{op}/{mock.get('case')}: operation is not in info.json")
    if mock.get("kind") not in KINDS:
        errs.append(f"{op}/{mock.get('case')}: kind must be one of {KINDS}")
    if mock.get("provenance") not in PROVENANCE:
        errs.append(f"{op}/{mock.get('case')}: provenance must be one of {PROVENANCE}")
    if mock.get("provenance") == "derived" and not str(mock.get("note") or "").strip():
        errs.append(f"{op}/{mock.get('case')}: a derived mock needs a note saying how it was derived")
    if mock.get("variant") not in VARIANTS:
        errs.append(f"{op}/{mock.get('case')}: variant must be one of {VARIANTS}")
    if mock.get("data_class") not in DATA_CLASSES:
        errs.append(f"{op}/{mock.get('case')}: data_class must be one of {DATA_CLASSES}")
    if not CASE_NAME.match(str(mock.get("case") or "")):
        errs.append(f"{op}/{mock.get('case')}: case names are lower-case words joined by hyphens")
    return errs


def _best(provs: list[str]) -> str | None:
    if "recorded" in provs:
        return "recorded"
    if "derived" in provs:
        return "derived"
    return None


def coverage(top: Path, ops: list[str] | None = None) -> dict:
    """Mock coverage for one connector package: per operation, the best provenance of a success mock and of
    an error-class mock ("recorded", "derived" or None). Malformed files are listed as `invalid`."""
    ops = operation_names(top) if ops is None else ops
    _meta, cases, problems = load_pack(top)
    by_op: dict[str, dict[str, list[str]]] = {op: {"success": [], "error": []} for op in ops}
    invalid = list(problems)
    for mock in cases.values():
        errs = validate_case(mock, ops)
        if errs:
            invalid.extend(errs)
            continue
        by_op[mock["operation"]][mock["kind"]].append(mock["provenance"])
    per_op = {op: {k: _best(v) for k, v in kinds.items()} for op, kinds in by_op.items()}
    n = max(len(ops), 1)
    missing_success = [op for op in ops if per_op[op]["success"] is None]
    missing_error = [op for op in ops if per_op[op]["error"] is None]
    derived_only = [op for op in ops if "recorded" not in [per_op[op]["success"], per_op[op]["error"]]
                    and any(per_op[op].values())]
    return dict(
        ops=len(ops),
        success=n - len(missing_success) if ops else 0,
        success_recorded=sum(1 for op in ops if per_op[op]["success"] == "recorded"),
        error=n - len(missing_error) if ops else 0,
        error_recorded=sum(1 for op in ops if per_op[op]["error"] == "recorded"),
        missing_success=missing_success,
        missing_error=missing_error,
        derived_only=derived_only,
        invalid=invalid,
        per_op=per_op,
        points=mock_points(per_op, n),
    )


def _credit(prov: str | None) -> float:
    return 1.0 if prov == "recorded" else DERIVED_CREDIT if prov == "derived" else 0.0


def mock_points(per_op: dict, n: int) -> float:
    """Quality points (0 to W_SUCCESS + W_ERROR) earned by response mocks."""
    if not per_op:
        return 0.0
    succ = sum(_credit(p["success"]) for p in per_op.values()) / n
    err = sum(_credit(p["error"]) for p in per_op.values()) / n
    return round(W_SUCCESS * succ + W_ERROR * err, 2)


def _names(ops: list[str], limit: int = 6) -> str:
    shown = ", ".join(ops[:limit])
    return shown + (f", +{len(ops) - limit} more" if len(ops) > limit else "")


def mock_gaps(cov: dict) -> list[str]:
    """Short gap sentences for the grade report (not scored on their own; the points carry the score)."""
    n = cov["ops"]
    gaps = []
    if cov["missing_success"]:
        gaps.append(f"{len(cov['missing_success'])} of {n} operations have no response mock: "
                    f"{_names(cov['missing_success'])}")
    if cov["missing_error"]:
        gaps.append(f"{len(cov['missing_error'])} of {n} operations have no error-class mock: "
                    f"{_names(cov['missing_error'])}")
    if cov["derived_only"]:
        gaps.append(f"{len(cov['derived_only'])} of {n} operations have only hand-derived mocks: "
                    f"{_names(cov['derived_only'])}")
    if cov["invalid"]:
        gaps.append(f"{len(cov['invalid'])} malformed response mock problem(s)")
    return gaps


def shape(value: object) -> object:
    """The structure of a JSON value without its values: keys and types, lists by their first element."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    return type(value).__name__ if value is not None else "null"
