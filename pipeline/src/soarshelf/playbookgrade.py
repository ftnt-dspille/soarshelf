"""Score the use-case playbooks a connector ships.

A use-case playbook chains operations into a job; ingestion playbooks and one-operation
wrappers (by name, or one operation with no decision and no summary) are not scored. A connector with no use-case playbook gets no score (the grade
report already says it has none). Everything is read statically from
``playbooks/playbooks.json``, so it flags what is missing; it does not prove a playbook works.
See docs/RUBRIC.md for the weights.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

WEIGHTS = {
    "chains": 20,      # uses two or more of the connector's operations
    "branches": 15,    # has a decision, so the other outcome is handled
    "reports": 10,     # ends with a plain-language summary
    "approval": 20,    # destructive operations wait for an analyst
    "readback": 15,    # after a change, reads it back
    "coverage": 20,    # operations used by some use case
}
_MESSAGES = {
    "chains": "use one operation only",
    "branches": "have no decision step (nothing handles the other outcome)",
    "reports": "set no summary",
    "approval": "run a destructive operation with no approval step before it",
    "readback": "change something and never read it back",
}

_WRITE = {"create", "add", "update", "set", "delete", "remove", "block", "unblock", "isolate", "unisolate",
          "quarantine", "unquarantine", "contain", "uncontain", "disable", "enable", "revoke", "restore",
          "release", "clone", "move", "replace", "post", "send", "approve", "assign", "close", "resolve",
          "mute", "unmute", "ban", "unban", "terminate", "kill", "reset", "suspend", "wipe", "patch", "upload"}
_READ = {"get", "list", "search", "query", "fetch", "lookup", "find", "check", "retrieve"}
_DESTRUCTIVE = {"delete", "remove", "block", "isolate", "quarantine", "contain", "disable", "revoke",
                "terminate", "kill", "wipe", "reset", "suspend", "ban"}
_MAKES = {"create", "add", "clone", "upload"}
# a playbook that gives something back ("Unblock IP") may delete to do it
_UNDO = {"unblock", "unisolate", "unquarantine", "uncontain", "release", "restore", "enable"}
_SUMMARY_KEYS = {"summary", "report", "outcome", "result_summary"}


def _tail(iri) -> str:
    return str(iri or "").rstrip("/").split("/")[-1]


def _verbs(op: str) -> set[str]:
    return set(re.split(r"[^a-z0-9]+", op.lower())) - {""}


def _workflows(pkgdir: Path) -> list[dict]:
    out = []
    for f in pkgdir.rglob("playbooks/playbooks.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except (ValueError, OSError):
            continue
        colls = data.get("data") if isinstance(data, dict) else None
        for coll in colls if isinstance(colls, list) else []:
            wfs = coll.get("workflows") if isinstance(coll, dict) else None
            out += [w for w in (wfs if isinstance(wfs, list) else []) if isinstance(w, dict)]
    return out


def _graph(wf: dict) -> tuple[dict[str, dict], dict[str, set[str]]]:
    steps = {s.get("uuid") or str(i): s for i, s in enumerate(wf.get("steps") or []) if isinstance(s, dict)}
    nxt: dict[str, set[str]] = {k: set() for k in steps}
    for r in wf.get("routes") or []:
        a, b = _tail(r.get("sourceStep")), _tail(r.get("targetStep"))
        if a in nxt and b in steps:
            nxt[a].add(b)
    return steps, nxt


def _after(start: str, nxt: dict[str, set[str]]) -> set[str]:
    seen: set[str] = set()
    todo = list(nxt.get(start, ()))
    while todo:
        k = todo.pop()
        if k not in seen:
            seen.add(k)
            todo += nxt.get(k, ())
    return seen


def _args(step: dict) -> dict:
    a = step.get("arguments")
    return a if isinstance(a, dict) else {}


def _child(step: dict) -> str | None:
    ref = _args(step).get("workflowReference")
    return _tail(ref) if ref else None


def _facts(wf: dict, by_uuid: dict[str, dict], connector: str, seen: frozenset = frozenset()) -> dict:
    """What one playbook does, child playbooks it calls included."""
    steps, nxt = _graph(wf)
    ops: dict[str, str] = {}
    branches = reports = False
    children: dict[str, dict] = {}
    approvals: set[str] = set()
    for key, step in steps.items():
        args = _args(step)
        if args.get("connector") == connector and args.get("operation"):
            ops[key] = str(args["operation"])
        branches |= bool(args.get("conditions"))
        reports |= bool(_SUMMARY_KEYS & set(args))
        if "response_mapping" in args or args.get("is_approval"):
            approvals.add(key)
        child = _child(step)
        if child in by_uuid and child not in seen:
            children[key] = _facts(by_uuid[child], by_uuid, connector, seen | {child})

    gated = set().union(*(_after(a, nxt) for a in approvals)) if approvals else set()
    made = set().union(*(_after(k, nxt) for k, op in ops.items() if _verbs(op) & _MAKES), set())
    ungated = writes = readback = destructive = False
    for key, op in ops.items():
        verbs = _verbs(op)
        if verbs & _DESTRUCTIVE:
            # removing what the same playbook just made is cleanup, not containment
            if not (verbs & {"delete", "remove"} and key in made):
                destructive = True
                ungated |= key not in gated
        if verbs & _WRITE:
            writes = True
            readback |= any(_verbs(ops[k]) & _READ for k in _after(key, nxt) if k in ops)
    names = set(ops.values())
    for key, f in children.items():
        names |= f["ops"]
        branches |= f["branches"]
        reports |= f["reports"]
        destructive |= f["destructive"]
        ungated |= f["ungated"] and key not in gated
        writes |= f["writes"]
        readback |= f["readback"]
        if f["writes"]:
            readback |= any(_verbs(ops[k]) & _READ for k in _after(key, nxt) if k in ops)
    return dict(ops=names, branches=branches, reports=reports, destructive=destructive,
                ungated=ungated, writes=writes, readback=readback)


def score_playbooks(pkgdir: Path, info: dict, is_use_case: Callable[[str], bool]) -> dict | None:
    """``{score, graded, parts, gaps}`` for the connector's use-case playbooks, or None."""
    wfs = _workflows(pkgdir)
    by_uuid = {w.get("uuid"): w for w in wfs if w.get("uuid")}
    called = {_child(s) for w in wfs for s in (w.get("steps") or []) if isinstance(s, dict)}
    graded = {str(w.get("name") or ""): _facts(w, by_uuid, info.get("name", ""))
              for w in wfs if is_use_case(str(w.get("name") or "")) and w.get("uuid") not in called}
    # one operation, no decision, no summary: a wrapper under another name, not a use case
    graded = {n: f for n, f in graded.items()
              if f["ops"] and (len(f["ops"]) > 1 or f["branches"] or f["reports"])}
    for name, f in graded.items():
        if _verbs(name) & _UNDO:
            f["ungated"] = f["destructive"] = False
    if not graded:
        return None

    failing = {
        "chains": [n for n, f in graded.items() if len(f["ops"]) < 2],
        "branches": [n for n, f in graded.items() if not f["branches"]],
        "reports": [n for n, f in graded.items() if not f["reports"]],
        "approval": [n for n, f in graded.items() if f["ungated"]],
        "readback": [n for n, f in graded.items() if f["writes"] and not f["readback"]],
    }
    applies = {
        "approval": sum(f["destructive"] for f in graded.values()),
        "readback": sum(f["writes"] for f in graded.values()),
    }
    parts = {}
    for key, bad in failing.items():
        n = applies.get(key, len(graded))
        parts[key] = 1.0 if n == 0 else 1 - len(bad) / n
    all_ops = {o.get("operation") for o in info.get("operations") or [] if o.get("operation")}
    used = set().union(*(f["ops"] for f in graded.values())) & all_ops
    parts["coverage"] = len(used) / len(all_ops) if all_ops else 1.0

    gaps = []
    for key, bad in failing.items():
        if bad:
            gaps.append(f"{len(bad)} use-case playbook(s) {_MESSAGES[key]}: {', '.join(sorted(bad)[:3])}"
                        + (" ..." if len(bad) > 3 else ""))
    unused = sorted(all_ops - used)
    if unused:
        gaps.append(f"{len(unused)} operation(s) in no use-case playbook: {', '.join(unused[:5])}"
                    + (" ..." if len(unused) > 5 else ""))
    score = round(sum(WEIGHTS[k] * v for k, v in parts.items()))
    return dict(score=score, graded=len(graded), parts={k: round(v, 2) for k, v in parts.items()}, gaps=gaps)
