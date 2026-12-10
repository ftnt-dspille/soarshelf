"""Solution packs that bundle soarshelf widgets or connectors.

A pack's meta.yaml lists what it carries, each pinned to a version or ``latest``::

    bundles:
      - item: ztpf-automation-graph     # a published widget or connector
        version: latest                 # follows the item; or a pin such as 1.0.46 that never moves

The copy is stored the way FortiSOAR stores one inside a solution pack: a
``<name>-<version>.tgz`` next to ``data.json`` in the widgets (or connectors)
folder, an entry in that folder's ``data.json``, and the pack's ``info.json``
listing it under ``contents``. The ``.tgz`` is the item's own download, so the
bundled copy is exactly what was reviewed.

``follow`` brings ``latest`` bundles up to the item's current version and, for
each one that changed, bumps the pack's PATCH version and adds a changelog line.
A pack moves automatically when the item's publisher is trusted or a maintainer,
or is a maintainer of the pack; otherwise the change is for the pack's maintainer
to review (the caller opens it as a pull request that is not auto-merged).
"""
from __future__ import annotations

import io
import json
import posixpath
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from . import maintainers

KINDS = {"widget": "widgets", "connector": "connectors"}
LATEST = "latest"
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")
_VERSION = re.compile(r"\d+(?:\.\d+){1,3}")


@dataclass
class Bundle:
    item: str
    version: str           # LATEST or a pinned version


def bundles(meta: dict[str, Any]) -> tuple[list[Bundle], list[str]]:
    """The declared bundles, and what is wrong with the declaration."""
    raw = meta.get("bundles")
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], ["bundles must be a list of {item, version}"]
    out, problems, seen = [], [], set()
    for entry in raw:
        item = str(entry.get("item") or "") if isinstance(entry, dict) else ""
        version = str(entry.get("version") or LATEST) if isinstance(entry, dict) else ""
        if not _SLUG.fullmatch(item):
            problems.append(f"bundle item {item!r} is not a published item slug")
        elif item in seen:
            problems.append(f"bundle {item} is listed more than once")
        elif version != LATEST and not _VERSION.fullmatch(version):
            problems.append(f"bundle {item}: version must be {LATEST!r} or a version such as 1.0.46")
        else:
            seen.add(item)
            out.append(Bundle(item, version))
    return out, problems


def _root(members: dict[str, bytes]) -> str:
    info = [m for m in members if posixpath.basename(m) == "info.json" and m.count("/") <= 1]
    if not info:
        raise ValueError("solution pack has no info.json")
    return info[0][: -len("info.json")]


def _load(members: dict[str, bytes], name: str) -> Any:
    raw = members.get(name)
    return json.loads(raw) if raw is not None else None


def _dump(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode()


def read_members(pack_zip: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(pack_zip)) as zf:
        return {i.filename: zf.read(i) for i in zf.infolist() if not i.is_dir()}


def write_members(members: dict[str, bytes]) -> bytes:
    """Same layout as the pipeline's pack output: fixed timestamps, deflated, sorted by name."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(members):
            zi = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, members[name], zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def bundled_installers(members: dict[str, bytes]) -> list[str]:
    """Paths (pack-relative) of the .tgz copies a pack's data.json files declare, if any."""
    root = _root(members)
    out = []
    for folder in KINDS.values():
        for entry in _load(members, f"{root}{folder}/data.json") or []:
            if isinstance(entry, dict) and entry.get("installer_path"):
                out.append(f"{folder}/{posixpath.basename(str(entry['installer_path']))}")
    return out


def installed(members: dict[str, bytes], kind: str, name: str) -> tuple[str | None, str | None]:
    """(version, installer file) of a bundled copy, or (None, None)."""
    folder = KINDS[kind]
    root = _root(members)
    for entry in _load(members, f"{root}{folder}/data.json") or []:
        if isinstance(entry, dict) and entry.get("name") == name:
            return str(entry.get("version") or ""), posixpath.basename(str(entry.get("installer_path") or ""))
    return None, None


def embed(members: dict[str, bytes], kind: str, name: str, title: str, version: str, tgz: bytes) -> dict[str, bytes]:
    """The pack with ``name`` carried at ``version``: the old copy removed, the new one added, and the
    pack's data.json and info.json listing it. Returns a new dict."""
    folder = KINDS[kind]
    root = _root(members)
    out = dict(members)
    data_name = f"{root}{folder}/data.json"
    old_version, old_file = installed(members, kind, name)
    if old_file:
        out.pop(f"{root}{folder}/{old_file}", None)
    installer = f"{name}-{version}.tgz"
    out[f"{root}{folder}/{installer}"] = tgz
    entries = [e for e in (_load(members, data_name) or []) if not (isinstance(e, dict) and e.get("name") == name)]
    entries.append({"name": name, "version": version, "title": title, "install_mode": "tgz",
                    "installer_path": installer})
    out[data_name] = _dump(entries)
    info = _load(members, f"{root}info.json") or {}
    contents = info.get("contents") if isinstance(info.get("contents"), dict) else {}
    listed = [e for e in contents.get(folder) or [] if isinstance(e, dict) and e.get("apiName") != name]
    listed.append({"apiName": name, "title": title})
    contents[folder] = listed
    info["contents"] = contents
    out[f"{root}info.json"] = _dump(info)
    return out


def _bump_patch(version: str) -> str:
    parts = [int(p) for p in version.split(".")]
    parts = parts + [0] * (3 - len(parts))
    parts[2] += 1
    return ".".join(str(p) for p in parts[:3])


def _set_pack_version(members: dict[str, bytes], version: str) -> dict[str, bytes]:
    root = _root(members)
    info = _load(members, f"{root}info.json") or {}
    info["version"] = version
    return {**members, f"{root}info.json": _dump(info)}


@dataclass
class Follow:
    pack: str
    item: str
    kind: str
    version: str           # the version the pack now carries (or should)
    previous: str | None   # what it carried before, None if newly bundled
    decision: str          # "publish" (auto-follow) | "review"
    reasons: list[str]

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _eligible(publisher: tuple[str, int | None], trust_map: dict[str, tuple[str, int | None]],
              pack_meta: dict[str, Any]) -> bool:
    from .build import tier_for

    login, uid = publisher
    if tier_for(trust_map, login, uid) in ("trusted", "maintainer"):
        return True
    return maintainers.is_maintainer(pack_meta, login, uid)


def follow(content: Path, hub, trust_map: dict[str, tuple[str, int | None]] | None = None) -> tuple[list[Follow], list[str]]:
    """Bring every pack's ``latest`` bundles up to date. Writes the changed packs under ``content``.

    Returns what changed and the problems found (an item that isn't published, a pin the item
    no longer has). A pinned bundle that is already carried is never touched.
    """
    from .build import item_dirs, load_trust, process_item

    trust_map = load_trust(content) if trust_map is None else trust_map
    items = {p.name: (kind, p) for kind, p in item_dirs(content)}
    changes: list[Follow] = []
    problems: list[str] = []
    for pack_dir in sorted((content / "solution-packs").glob("*/")):
        meta_path = pack_dir / "meta.yaml"
        zip_path = pack_dir / "pack.zip"
        if not meta_path.is_file() or not zip_path.is_file():
            continue
        meta = yaml.safe_load(meta_path.read_text()) or {}
        wanted, bad = bundles(meta)
        problems += [f"{pack_dir.name}: {b}" for b in bad]
        if not wanted:
            continue
        members = read_members(zip_path.read_bytes())
        pack_changes: list[Follow] = []
        for b in wanted:
            if b.item not in items or items[b.item][0] not in KINDS:
                problems.append(f"{pack_dir.name}: bundles {b.item}, which is not a published widget or connector")
                continue
            kind, item_dir = items[b.item]
            res = process_item(item_dir, trust_map, hub)
            if res.decision == "reject" or res.download is None:
                problems.append(f"{pack_dir.name}: {b.item} does not pass its checks, so it can't be bundled")
                continue
            name = str(res.detail.get("_name") or "")
            version = str(res.detail.get("version") or "")
            title = str(res.detail.get("displayName") or res.detail.get("title") or name)
            have, _ = installed(members, kind, name)
            if b.version != LATEST:
                if have == b.version:
                    continue                      # pinned and carried: never moves
                if have is not None or version != b.version:
                    problems.append(f"{pack_dir.name}: {b.item} is pinned to {b.version}, but "
                                    f"{'the pack carries ' + have if have else 'the item is at ' + version}")
                    continue
            elif have == version:
                continue
            members = embed(members, kind, name, title, version, res.download)
            pub = item_publisher(item_dir)
            ok = _eligible(pub, trust_map, meta)
            reasons = [] if ok else [f"{b.item} was published by {pub[0]}, who is neither trusted nor a "
                                     f"maintainer of this pack"]
            pack_changes.append(Follow(pack_dir.name, b.item, kind, version, have, "publish" if ok else "review",
                                       reasons))
        if not pack_changes:
            continue
        today = date.today().isoformat()
        new_version = _bump_patch(str(meta.get("version") or "1.0.0"))
        members = _set_pack_version(members, new_version)
        log = [e for e in (meta.get("changelog") or []) if isinstance(e, dict)]
        notes = [f"{c.item} updated to {c.version}" for c in pack_changes]
        meta["version"] = new_version
        meta["updated"] = today
        meta["changelog"] = [{"version": new_version, "date": today, "notes": "; ".join(notes)}, *log][:50]
        zip_path.write_bytes(write_members(members))
        meta_path.write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100))
        changes += pack_changes
    return changes, problems


def item_publisher(item_dir: Path) -> tuple[str, int | None]:
    meta = yaml.safe_load((item_dir / "meta.yaml").read_text()) or {}
    uid = meta.get("author_id")
    return str(meta.get("author") or ""), uid if isinstance(uid, int) and not isinstance(uid, bool) else None


def unpublished(content: Path, slugs: set[str]) -> list[str]:
    """Bundles that name an item which isn't published (the build fails on these)."""
    out = []
    for meta_path in sorted((content / "solution-packs").glob("*/meta.yaml")):
        meta = yaml.safe_load(meta_path.read_text()) or {}
        for b in bundles(meta)[0]:
            if b.item not in slugs:
                out.append(f"solution-packs/{meta_path.parent.name}: bundles {b.item}, which is not published")
    return out
