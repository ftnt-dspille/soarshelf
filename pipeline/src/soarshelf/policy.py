"""Who gets auto-published. Every rule lives here so it can be read in one go.

| Tier        | Earned by                              | Auto-publishes when                                  |
|-------------|----------------------------------------|------------------------------------------------------|
| new         | default                                | never - always reviewed                              |
| contributor | 3 approved items, no strikes           | no warnings at all                                   |
| trusted     | promoted by a maintainer               | no warnings about secrets or environment details     |
| maintainer  | runs the site                          | no blocking findings                                 |

Whatever the tier: blocking findings reject. Below maintainer, connectors, widgets
and anything that runs code go to a human, with one exception (``own_update``): a
new version of an existing item of any kind, uploaded by its author or a listed
maintainer at trusted tier or above, publishes when review was asked for only
because of its kind or its code steps. A maintainer's upload publishes whenever
nothing blocks it: the maintainer is the reviewer.

``trust`` must come from an authenticated identity (the uploader's GitHub
login, or the pull request author), never from the item's own meta.yaml.
"""
from __future__ import annotations

from .model import CheckResult, Severity

TIERS = ("new", "contributor", "trusted", "maintainer")


def decide(results: list[CheckResult], *, trust: str, kind: str, has_code: bool) -> tuple[str, list[str]]:
    # One reason per kind of problem: a pack with 50 official playbooks says so once.
    blocks = list(dict.fromkeys(r.title for r in results if r.severity is Severity.BLOCK))
    if blocks:
        return "reject", blocks
    if trust not in TIERS:
        trust = "new"

    reasons = []
    if kind in ("connector", "widget"):
        reasons.append(f"{kind.capitalize()}s are always reviewed")
    if has_code:
        reasons.append("Contains steps that run code")
    if trust == "maintainer":
        return "publish", []
    if trust == "new":
        reasons.append("First submissions from new contributors are reviewed")
    warns = [r for r in results if r.severity is Severity.WARN]
    if trust == "new":
        reasons += [r.title for r in warns if r.id.startswith("provenance.")]
    if trust == "contributor" and warns:
        reasons += [r.title for r in warns]
    if trust == "trusted":
        reasons += [r.title for r in warns if r.id.startswith(("secrets.", "provenance."))]
    reasons = list(dict.fromkeys(reasons))
    return ("review", reasons) if reasons else ("publish", [])


def own_update(decision: str, reasons: list[str], *, trust: str, kind: str, update: bool) -> tuple[str, list[str]]:
    """An update of an item from its own author or maintainer, at trusted tier or above, publishes when the
    only reasons for review are its kind ("<Kind>s are always reviewed") or its code steps. New items, other
    uploaders, lower tiers and any other reason (warnings about secrets or provenance) still go to a human."""
    allowed = {f"{kind.capitalize()}s are always reviewed", "Contains steps that run code"}
    if (decision == "review" and update and trust in ("trusted", "maintainer")
            and reasons and set(reasons) <= allowed):
        return "publish", []
    return decision, reasons
