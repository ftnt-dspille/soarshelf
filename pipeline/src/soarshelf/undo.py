"""Every containment action needs a way back.

An operation that blocks, isolates, quarantines, disables, restricts or blocklists something must have a
matching release in the same connector, and playbooks that contain something must offer the release. Ending a
session or revoking a credential cannot be reversed by design and is not counted.

Operation names are the only evidence, so this reports candidates for a person to check. A connector can
declare ``undo_exempt: {operation: reason}`` in its meta.yaml.
"""
from __future__ import annotations

import re

_READ = re.compile(r"^(get|list|search|fetch|query|check|describe|display|view|show|probe|is)_")
_WORD = r"(?:^|_)(?:{})(?:_|$|ed|s)"
# containment word -> the words that reverse it
_PAIRS = [
    ("isolate", r"unisolate|release|reconnect|lift|restore"),
    ("quarantine", r"unquarantine|release|restore"),
    ("contain", r"uncontain|lift_containment|release"),
    ("block", r"unblock|release"),
    ("disable", r"enable"),
    ("suspend", r"unsuspend|resume|enable|activate|reactivate"),
    ("ban", r"unban|clear"),
    ("lock", r"unlock"),
    ("restrict", r"unrestrict"),
    ("blacklist|blocklist", r"delete|remove|unblock"),
    ("indicator", r"delete|remove"),
    ("deny", r"detach|remove|delete|restore"),
]
_CONTAINS = re.compile(_WORD.format(r"isolate|quarantine|contain|block|disable|suspend|ban|lock|restrict|deny"))
_ADDS_TO_LIST = re.compile(r"^(create|add|submit|push)_.*(blacklist|blocklist|indicator)")
# reversing names, reads of a list, and actions that cannot be reversed by design
_NOT_CONTAINMENT = re.compile(r"^(un|lift_|release|restore|reconnect|enable|delete_|remove_|clear_|cancel_)|unblock|unisolat|unquarantin")
_OPTION = re.compile(r"^(isolate|quarantine|contain)\b", re.I)


# one operation that does both ways (a choice of actions), or that lifts a state
_BOTH_WAYS = re.compile(r"add_(or_)?remove|_actions?$|^bypass_|^disable_lost_mode")


def is_containment(op: str) -> bool:
    op = op.lower()
    if _READ.match(op) or _NOT_CONTAINMENT.search(op) or _BOTH_WAYS.search(op):
        return False
    return bool(_CONTAINS.search(op) or _ADDS_TO_LIST.match(op))


def _objects(op: str) -> set[str]:
    drop = {"block", "isolate", "quarantine", "contain", "disable", "suspend", "lock", "ban", "restrict", "deny",
            "create", "add", "submit", "push", "set", "the", "a", "of", "to", "new", "all", "stop", "and"}
    return {w.rstrip("s") for w in op.lower().split("_") if w not in drop}


def undo_for(op: str, operations: set[str]) -> str | None:
    """The operation in ``operations`` that reverses ``op``, or None."""
    op = op.lower()
    words = _objects(op)
    for verb, back in _PAIRS:
        if not re.search(_WORD.format(verb), op):
            continue
        found = [o for o in sorted(operations) if o != op and re.search(_WORD.format(back), o)]
        same = [o for o in found if not words or not _objects(o) or words & _objects(o)
                or any(w in o for w in words)]
        # a release such as lift_containment or reconnect_agent names no object of its own
        loose = [o for o in found if re.match(r"(lift|reconnect|release|unisolate)", o)]
        if same or loose:
            return (same or loose)[0]
    return None


def missing_in_connector(operations: list[dict], exempt: dict | None = None) -> list[str]:
    """Containment operations (or action choices) of a connector with nothing that reverses them."""
    names = {str(o.get("operation") or "").lower() for o in operations} - {""}
    skip = {k.lower() for k in (exempt or {})}
    out = [o for o in sorted(names) if is_containment(o) and o not in skip and not undo_for(o, names)]
    for o in operations:
        for p in o.get("parameters") or []:
            choices = [c for c in (p.get("options") or []) if isinstance(c, str)]
            for c in choices:
                verb = _OPTION.match(c)
                if not verb or f"{o.get('operation')}:{c}".lower() in skip:
                    continue
                reversed_by_choice = any(re.match(r"(un|release|reconnect)", x, re.I) for x in choices)
                if not reversed_by_choice and not any(re.search(r"reconnect|release|un" + verb[1].lower(), n) for n in names):
                    out.append(f"{o.get('operation')} ({c})")
    return out


def missing_in_playbooks(used: dict[str, set[str]], available: dict[str, set[str]] | None = None) -> list[str]:
    """``used``: connector -> operations the playbooks call. Returns ``connector.operation`` for every
    containment call with no release call of the same connector anywhere in the same package."""
    out = []
    for connector, ops in sorted(used.items()):
        ops = {o.lower() for o in ops}
        for o in sorted(ops):
            if not is_containment(o):
                continue
            # a release the connector does not have is the connector's gap, reported there
            if available is not None and not undo_for(o, available.get(connector, set())):
                continue
            if not undo_for(o, ops):
                out.append(f"{connector}.{o}")
    return out
