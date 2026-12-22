"""Read a mockpack pack's stubs for the grader.

``mockpack.coverage.report`` is used when mockpack is installed. CI does not install it
(mockpack is not published), so without it the grader reads the stubs itself: every file
under ``mappings/`` carries ``metadata.mockpack`` with its operation, case, kind, step,
provenance and whether the step carries the connector's credentials (``auth``). The result
has the same shape as mockpack's report for the parts the grader reads.

``op_level_errors`` is the grader's own check, for both paths: an error-class case counts
for an operation only when the operation's own call answers with an error. A case whose only
error is the sign-in (the token request answering 401) proves nothing about the operation.
"""

from __future__ import annotations

import json
from pathlib import Path


def _stubs(pack: Path):
    for f in sorted((pack / "mappings").glob("*.json")):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        meta = ((doc.get("metadata") or {}).get("mockpack") or {}) if isinstance(doc, dict) else {}
        if isinstance(meta, dict) and meta.get("operation") and meta.get("case"):
            yield doc, meta


def report(pack: Path, ops: list[str]) -> dict:
    """Stand-in for ``mockpack.coverage.report``: success and error-class cases per operation."""
    try:
        from mockpack.coverage import report as mp_report
    except ImportError:
        mp_report = None
    if mp_report is not None:
        return mp_report(pack, ops)
    res = {op: {"success": False, "error_classes": [], "cases": {}} for op in ops}
    for _doc, m in _stubs(pack):
        o = res.get(m["operation"])
        if o is None:
            continue
        kind = m.get("kind")
        case = o["cases"].setdefault(m["case"], {"kind": kind, "provenance": m.get("provenance") or "synthetic"})
        if m.get("provenance") == "recorded":
            case["provenance"] = "recorded"
        if kind == "success":
            o["success"] = True
        elif kind == "error" and m["case"] not in o["error_classes"]:
            o["error_classes"].append(m["case"])
    gaps = []
    for op, o in res.items():
        if not o["success"]:
            gaps.append(f"{op}: no success mock")
        if not o["error_classes"]:
            gaps.append(f"{op}: no error-class mock")
        provs = {c["provenance"] for c in o["cases"].values()}
        if provs and "recorded" not in provs:
            gaps.append(f"{op}: only derived mocks")
    return {"operations": res, "gaps": gaps}


def op_level_errors(pack: Path) -> dict[str, set[str]]:
    """operation -> error cases in which the operation's own call (a step that carries the
    credentials, ``auth`` true) answers 4xx/5xx, not only the sign-in."""
    out: dict[str, set[str]] = {}
    for doc, m in _stubs(pack):
        if m.get("kind") != "error" or m.get("auth") is False:
            continue
        resp = doc.get("response") or {}
        status = resp.get("status", 200) if isinstance(resp, dict) else 200
        if isinstance(status, int) and status >= 400:
            out.setdefault(m["operation"], set()).add(m["case"])
    return out
