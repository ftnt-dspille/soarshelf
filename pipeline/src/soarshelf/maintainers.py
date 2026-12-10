"""Item maintainers: other GitHub accounts that may update an item in place.

An item's author is the account that uploaded it. A maintainer is listed next to
it in meta.yaml, as two parallel lists:

    maintainers: [fortijames]
    maintainer_ids: [18267818]

A maintainer is recognised by login and numeric id together, the same way
``author``/``author_id`` and contributors.yaml work: a renamed or re-registered
login grants nothing. A maintainer can upload a new version that replaces the
item in place and can change its content, but never its author, its
maintainer list, or the verification records. The maintainer's own trust tier
still decides whether that upload is published automatically.
"""
from __future__ import annotations

from typing import Any


def _lists(meta: dict[str, Any]) -> tuple[Any, Any]:
    return meta.get("maintainers"), meta.get("maintainer_ids")


def problems(meta: dict[str, Any]) -> str | None:
    """Why the maintainer fields are malformed, or None when they are absent or well formed."""
    logins, ids = _lists(meta)
    if logins is None and ids is None:
        return None
    ok = (isinstance(logins, list) and isinstance(ids, list) and len(logins) == len(ids)
          and all(isinstance(x, str) and x.strip() for x in logins)
          and all(isinstance(x, int) and not isinstance(x, bool) for x in ids))
    return None if ok else ("maintainers and maintainer_ids must be two lists of the same length: "
                            "a GitHub login and its numeric id, in the same position")


def pairs(meta: dict[str, Any]) -> list[tuple[str, int]]:
    """(login, numeric id) for each maintainer, login as written. Malformed lists give none."""
    if problems(meta) is not None:
        return []
    logins, ids = _lists(meta)
    return [(login.strip(), uid) for login, uid in zip(logins or [], ids or [])]


def is_maintainer(meta: dict[str, Any], login: str, uid: int | None) -> bool:
    """True when this GitHub account (login and numeric id) is listed on the item."""
    if uid is None or not login:
        return False
    return any(want.lower() == login.lower() and wid == uid for want, wid in pairs(meta))
