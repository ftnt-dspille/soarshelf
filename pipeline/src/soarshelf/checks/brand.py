"""Trademark use in listing text, and re-uploads of official content.

Naming a product to say what something works with ("blocks an IP on a
FortiGate") is fine. Implying the listing is official, or republishing the
vendor's own content, is not.
"""
from __future__ import annotations

import re
from typing import Any

from ..hubindex import HubIndex, structure_key
from ..model import CheckResult, ParsedCollection, Severity

_MARK = re.compile(r"\b(Forti[A-Z][A-Za-z-]*|Fortinet|FortiGuard|Security Fabric)\b")
_ENDORSE = re.compile(r"\b(official|certified|endorsed|approved|supported) (by )?(fortinet|forti\w+)\b"
                      r"|\b(fortinet|forti\w+)[- ](official|certified|approved)\b", re.I)
_NOTICE = re.compile(r"(copyright|\(c\)|©)\s*(\d{4}[\s,-]*)*\s*fortinet|fortinet,?\s+inc\.?|all rights reserved",
                     re.I)


def listing(meta: dict[str, Any]) -> list[CheckResult]:
    out: list[CheckResult] = []
    title = str(meta.get("title") or "")
    text = " ".join(str(meta.get(k) or "") for k in ("title", "summary", "description"))

    if _ENDORSE.search(text):
        out.append(CheckResult("brand.endorsement", Severity.BLOCK, "Listing claims vendor endorsement",
                               "This site is independent. Remove wording like 'official' or 'certified'."))
    marks = sorted(set(_MARK.findall(text)))
    if _MARK.match(title.strip()):
        out.append(CheckResult("brand.title", Severity.WARN, "Title starts with a product name",
                               "Lead with what the playbook does (e.g. 'Block malicious IPs on the firewall') "
                               "so it doesn't read as a vendor product."))
    if marks:
        out.append(CheckResult("brand.mentions", Severity.INFO, "Product names mentioned",
                               ", ".join(marks) + " - used to describe compatibility only."))
    return out


def content(doc: Any) -> list[CheckResult]:
    """Copyright notices inside the payload mean it was copied, not authored."""
    import json
    m = _NOTICE.search(json.dumps(doc, ensure_ascii=False))
    if m:
        return [CheckResult("brand.copyright", Severity.BLOCK, "Third-party copyright notice in content",
                            f"Found '{m.group(0)}'. Only share content you have the rights to.")]
    return []


def _listing(where: list[str], limit: int = 5) -> str:
    shown = "; ".join(where[:limit])
    return shown if len(where) <= limit else f"{shown}; and {len(where) - limit} more"


def official_forks(meta: dict[str, Any]) -> tuple[dict[str, dict[str, str]], list[CheckResult]]:
    """``official_fork:`` in meta.yaml: a maintainer's record that a playbook is a deliberate fork.

    Each entry is ``{playbook: <this item's playbook name>, of: <pack playbook name>,
    reason: <what changed and why>}``. Only the named playbooks are excused from the
    "Matches an official playbook" REJECT, and each needs a reason. Returns the valid
    entries keyed by playbook name, plus a BLOCK for any entry that is malformed.
    """
    raw = meta.get("official_fork")
    if raw is None:
        return {}, []
    if not isinstance(raw, list):
        return {}, [CheckResult("meta.official-fork", Severity.BLOCK, "'official_fork' must be a list",
                                "Each entry: playbook, of and reason.")]
    forks: dict[str, dict[str, str]] = {}
    bad: list[str] = []
    for e in raw:
        if not isinstance(e, dict):
            bad.append(str(e))
            continue
        playbook, of, reason = (str(e.get(k) or "").strip() for k in ("playbook", "of", "reason"))
        if not (playbook and of and reason):
            bad.append(playbook or str(e))
            continue
        forks[playbook] = {"of": of, "reason": reason}
    out: list[CheckResult] = []
    if bad:
        out.append(CheckResult("meta.official-fork", Severity.BLOCK,
                               "An 'official_fork' entry needs playbook, of and a reason",
                               "Not applied: " + "; ".join(bad)))
    return forks, out


def provenance(collections: list[ParsedCollection], uuids: dict[str, str], hub: HubIndex,
               forks: dict[str, dict[str, str]] | None = None, *, mixed_pack_review: bool = False) -> list[CheckResult]:
    """``uuids`` maps playbook/collection uuid -> display path.

    One finding per check, naming the first few playbooks, so a copied pack
    doesn't produce one entry for each of its hundreds of playbooks.

    ``forks`` (from :func:`official_forks`) excuses exactly the named playbooks
    from the structure REJECT: they become an INFO that shows the reason.
    """
    forks = forks or {}
    out: list[CheckResult] = []
    playbooks = [(f"{c.name} › {pb.name}", pb) for c in collections for pb in c.playbooks]
    def is_match(where: str, pb: Any) -> bool:
        return (where in uuids.values() and any(value == where and hub.is_official_uuid(key)
                                                 for key, value in uuids.items())) or (
            len(pb.steps) >= 3 and structure_key([(s.name, s.type_uuid) for s in pb.steps]) in hub.official_structures)

    # A single unrelated workflow must not turn a mostly copied pack into an automatic pass.
    matches = sum(is_match(where, pb) for where, pb in playbooks)
    mixed = mixed_pack_review and matches > 0 and matches * 2 < len(playbooks)
    copied = [where for uuid, where in uuids.items() if hub.is_official_uuid(uuid)]
    if copied:
        workflow_paths = {where for where, _ in playbooks}
        copied_workflows = [where for where in copied if where in workflow_paths]
        copied_other = [where for where in copied if where not in workflow_paths]
        if mixed and copied_workflows:
            out.append(CheckResult("provenance.official-uuid", Severity.WARN,
                                   "Contains official playbooks",
                                   "A maintainer must review these matches and the right to share them.",
                                   _listing(copied_workflows)))
        blocked = copied_other if mixed else copied
        if blocked:
            out.append(CheckResult("provenance.official-uuid", Severity.BLOCK,
                               "Official Content Hub content",
                               f"{len(blocked)} item(s) are copies of published vendor content. Link to it on "
                               "the Content Hub instead of re-uploading it.", _listing(blocked)))
    # Playbooks already caught by uuid aren't reported again by structure.
    seen = set(copied)
    matched: list[str] = []
    packs: dict[str, None] = {}
    excused: list[tuple[str, str]] = []      # (where, reason line)
    named: set[str] = set()                  # every playbook name in the item
    for c in collections:
        for pb in c.playbooks:
            where = f"{c.name} › {pb.name}"
            named.add(pb.name)
            if len(pb.steps) < 3 or where in seen:
                continue
            pack = hub.official_structures.get(structure_key([(s.name, s.type_uuid) for s in pb.steps]))
            if pack and pb.name in forks:
                excused.append((where, f"{pb.name} is a fork of '{forks[pb.name]['of']}': {forks[pb.name]['reason']}"))
            elif pack:
                matched.append(where)
                packs[pack] = None
    if matched:
        names = ", ".join(f"'{p}'" for p in packs)
        out.append(CheckResult("provenance.official-structure", Severity.WARN if mixed else Severity.BLOCK,
                               "Matches an official playbook",
                               f"{len(matched)} playbook(s) have the same steps as playbooks in {names}."
                               + (" A maintainer must review these matches and the right to share them." if mixed else ""),
                               _listing(matched)))
    if excused:
        out.append(CheckResult("provenance.official-fork", Severity.INFO,
                               "Declared fork of an official playbook",
                               "; ".join(reason for _, reason in excused),
                               _listing([where for where, _ in excused])))
    # A declaration that excuses nothing, or names nothing in this item, is stale.
    excused_names = {where.split(" › ", 1)[1] for where, _ in excused}
    for name in sorted(forks):
        if name not in named:
            out.append(CheckResult("provenance.official-fork", Severity.WARN,
                                   "'official_fork' names a playbook this item does not contain",
                                   f"Remove the entry for '{name}' or fix its name.", name))
        elif name not in excused_names:
            out.append(CheckResult("provenance.official-fork", Severity.WARN,
                                   "'official_fork' names a playbook that is not a copy of an official one",
                                   f"'{name}' does not match an official playbook's steps. Remove the entry.", name))
    known = hub.pack_playbook_names()
    for name, f in sorted(forks.items()):
        if known and f["of"] not in known:
            out.append(CheckResult("provenance.official-fork", Severity.WARN,
                                   "'official_fork' points at a playbook that is not in a known pack",
                                   f"'of' for '{name}' is '{f['of']}'. Use the pack playbook's exact name.", name))
    return out
