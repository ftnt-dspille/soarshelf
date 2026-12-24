"""Turn an uploaded file + its form data into a content item.

Run by the submission Action on a checkout of ``main``. The author is the
uploader's GitHub login as authenticated by the Worker; anything the form
says about authorship is ignored.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from . import maintainers, policy
from .build import load_trust, tier_for
from .hubindex import hub_index
from .model import CheckResult, ParsedCollection, Severity
from .process import process

PAYLOAD_NAMES = {"playbook": "playbook.json", "solution-pack": "pack.zip", "connector": "info.json", "widget": "info.json"}
TYPE_DIRS = {"playbook": "playbooks", "solution-pack": "solution-packs", "connector": "connectors", "widget": "widgets"}

# Findings that cost the uploader a strike: they mean someone tried to
# publish a credential or somebody else's content.
STRIKE_PREFIXES = ("secrets.", "brand.copyright", "brand.endorsement", "provenance.")


def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:60].rstrip("-") or "item"


def unique_slug(content: Path, base: str) -> str:
    taken = {p.name for d in TYPE_DIRS.values() for p in (content / d).glob("*") if p.is_dir()}
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


def fingerprints(collections: list[ParsedCollection]) -> set[str]:
    """Workflow uuids and step-structure hashes: what makes two playbooks the same."""
    from .hubindex import structure_key

    out: set[str] = set()
    for c in collections:
        for pb in c.playbooks:
            if pb.uuid:
                out.add(pb.uuid)
            if len(pb.steps) >= 3:
                out.add(structure_key([(st.name, st.type_uuid) for st in pb.steps]))
    return out


def published_playbooks(content: Path) -> dict[str, tuple[str, str]]:
    """Fingerprint -> (slug, author) for every playbook already on the site,
    standalone or inside a solution pack, so a re-upload can be recognised."""
    from .build import item_dirs, payload_of
    from .process import collections_of

    out: dict[str, tuple[str, str]] = {}
    for _kind, item in item_dirs(content):
        author = str((yaml.safe_load((item / "meta.yaml").read_text()) or {}).get("author") or "")
        try:
            colls = collections_of(payload_of(item))
        except Exception:  # a broken published item is the build's problem, not this upload's
            continue
        for key in fingerprints(colls):
            out.setdefault(key, (item.name, author))
    return out


def _solution_packs(raw: Any) -> list[dict[str, str]]:
    """Form ``solutionPacks`` ([{name, minVersion}]) as meta.yaml ``solution_packs``. Blank entries are dropped;
    a bad one left in is for the dependency check to report, not this mapping."""
    out: list[dict[str, str]] = []
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict):
            continue
        name = str(e.get("name") or "").strip()[:80]
        if not name:
            continue
        entry = {"name": name}
        minimum = str(e.get("minVersion") or "").strip()[:20]
        if minimum:
            entry["min_version"] = minimum
        out.append(entry)
    return out[:10]


def _official_forks(raw: Any) -> list[dict[str, str]]:
    """Form ``officialFork`` ([{playbook, of, reason}]) as meta.yaml ``official_fork``, passed through as given:
    what excuses a copy is soarshelf's decision (checks/brand.py)."""
    out: list[dict[str, str]] = []
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict):
            continue
        entry = {k: str(e.get(k) or "").strip()[:500] for k in ("playbook", "of", "reason")}
        if any(entry.values()):
            out.append(entry)
    return out[:20]


def to_meta(form: dict[str, Any], author: str) -> dict[str, Any]:
    """Map the upload form (docs/api.md SubmissionMeta) onto meta.yaml."""
    def text(key: str, limit: int) -> str:
        return str(form.get(key) or "").strip()[:limit]

    meta: dict[str, Any] = {
        "title": text("title", 80),
        "summary": text("summary", 160),
        "description": text("description", 5000),
        "use_cases": [str(u) for u in (form.get("useCases") or [])][:3],
        "tags": [t for t in (str(x).lower() for x in (form.get("tags") or [])) if re.fullmatch(r"[a-z0-9-]{2,24}", t)][:8],
        "author": author,
        "version": text("version", 20),
        "min_version": text("minVersion", 20) or None,
        "license": "MIT",
        "published": date.today().isoformat(),
    }
    source = text("source", 300)
    if source:
        meta["source"] = source
    # The two checked lists the form can declare (see deps.py and checks/brand.py for what soarshelf makes of them).
    packs = _solution_packs(form.get("solutionPacks"))
    if packs:
        meta["solution_packs"] = packs
    forks = _official_forks(form.get("officialFork"))
    if forks:
        meta["official_fork"] = forks
    requirements = form.get("requirements")
    if isinstance(requirements, list):
        clean = []
        for e in requirements[:10]:
            if not isinstance(e, dict):
                continue
            kind, name, source, url = (str(e.get(k) or "").strip() for k in ("kind", "name", "source", "url"))
            if (kind in ("widget", "connector", "solution-pack", "other") and name and len(name) <= 80
                    and source in ("content-hub", "soarshelf", "external") and len(url) <= 300
                    and (not url or re.fullmatch(r"https://[^\s]+", url)) and (source == "content-hub" or url)):
                clean.append({"kind": kind, "name": name, "source": source, "url": url})
        if clean:
            meta["requirements"] = clean
    # 'enhances' declares the upload as a fork of a Content Hub connector:
    # the listing links the hub original and renders the operation-level diff.
    enh = form.get("enhances")
    if isinstance(enh, dict):
        base = str(enh.get("connector") or "").strip().lower()[:80]
        if base:
            meta["enhances"] = {"connector": base}
            for form_key, meta_key, limit in (("version", "version", 20), ("changes", "changes", 500)):
                val = str(enh.get(form_key) or "").strip()[:limit]
                if val:
                    meta["enhances"][meta_key] = val
    return meta


def form_from_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """Inverse of :func:`to_meta`: a listing's meta.yaml as the upload form (docs/api.md SubmissionMeta).

    Lets a contributor keep one meta.yaml and use it for ``check`` and ``submit`` alike.
    The rights confirmation is the contributor's own statement, so it is always set here:
    the command only runs when they ask to submit or check their own file."""
    form: dict[str, Any] = {
        "title": meta.get("title") or "",
        "summary": meta.get("summary") or "",
        "description": meta.get("description") or "",
        "version": str(meta.get("version") or ""),
        "minVersion": str(meta.get("min_version") or meta.get("minVersion") or ""),
        "useCases": list(meta.get("use_cases") or meta.get("useCases") or []),
        "tags": list(meta.get("tags") or []),
        "rightsConfirmed": True,
    }
    for src, dst in (("source", "source"), ("requirements", "requirements"), ("solution_packs", "solutionPacks"),
                     ("official_fork", "officialFork"), ("enhances", "enhances")):
        if meta.get(src):
            form[dst] = meta[src]
    return form


@dataclass
class IntakeResult:
    decision: str
    reasons: list[str]
    checks: list[dict[str, Any]]
    slug: str | None
    kind: str | None
    strike: bool
    written: Path | None
    update: bool = False
    previous_version: str | None = None
    version: str | None = None
    changes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"decision": self.decision, "reasons": self.reasons, "checks": self.checks,
                "slug": self.slug, "type": self.kind, "strike": self.strike,
                "update": self.update, "previousVersion": self.previous_version,
                "version": self.version, "changes": self.changes}


def intake(file: Path, form: dict[str, Any], author: str, content: Path,
           hub: HubIndex | None = None, author_id: int | None = None) -> IntakeResult:
    if not form.get("rightsConfirmed"):
        return IntakeResult("reject", ["Rights confirmation is required"], [], None, None, False, None)

    hub = hub or hub_index()
    meta = to_meta(form, author)
    slug = unique_slug(content, slugify(meta["title"]))
    meta["slug"] = slug
    if author_id is not None:
        meta["author_id"] = author_id
    trust = tier_for(load_trust(content), author, author_id) if author_id is not None else "new"

    res = process(meta, file, trust, hub)
    kind = res.detail.get("type")
    target, blocks = (None, [])
    if res.decision != "reject":
        target, blocks = _existing(res.detail, kind, content, author, author_id)
    previous = None
    if target is not None and not blocks:
        old = yaml.safe_load((target / "meta.yaml").read_text()) or {}
        previous = str(old.get("version") or "")
        own_version = "" if kind == "playbook" else str(res.detail.get("version") or "")   # packs/packages carry one
        meta, problem = _updated_meta(old, meta, own_version, form, previous)
        if problem:
            blocks = [problem]
        else:
            if str(old.get("author") or "").lower() != author.lower():
                # A maintainer's update: the item stays credited to its author, and to its maintainers.
                for key in ("author", "author_id"):
                    if key in old:
                        meta[key] = old[key]
                    else:
                        meta.pop(key, None)
            slug = meta["slug"] = target.name
            res = process(meta, file, trust, hub)   # again, so download paths use the item's slug
    pub = form.get("publisher") if isinstance(form.get("publisher"), dict) else None
    if pub and res.decision != "reject" and not blocks:
        blocks = _publisher_blocks(pub, target)
    results = res.detail["_results"]
    if blocks:
        results.extend(blocks)
        res.decision, res.reasons = "reject", [r.title for r in blocks]
        res.detail["checks"] = [r.to_dict() for r in blocks] + res.detail["checks"]
    strike = any(r.severity is Severity.BLOCK and r.id.startswith(STRIKE_PREFIXES)
                 and r.id not in _NO_STRIKE for r in results)
    update = target is not None and not blocks
    res.decision, res.reasons = policy.own_update(res.decision, res.reasons, trust=trust, kind=kind or "",
                                                  update=update)

    written = None
    if res.decision != "reject" and res.download is not None and kind in TYPE_DIRS:
        written = content / TYPE_DIRS[kind] / slug
        kept: dict[str, bytes] = {}
        if update:
            notes = _keep_listing_fields(written, res.files) if res.files else []
            if notes:
                res.detail["_results"].extend(notes)
                res.detail["checks"] = [r.to_dict() for r in notes] + res.detail["checks"]
            kept = _kept_on_update(written, res.files)
            shutil.rmtree(written)
        written.mkdir(parents=True)
        for rel, raw in kept.items():
            (written / rel).parent.mkdir(parents=True, exist_ok=True)
            (written / rel).write_bytes(raw)
        meta.pop("slug")
        meta["version"] = meta.get("version") or res.detail.get("version") or "1.0.0"
        (written / "meta.yaml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100))
        if res.files:
            # Package source, committed file by file so the reviewer reads it in the pull request.
            for rel, raw in sorted(res.files.items()):
                dest = written / "package" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
        else:
            (written / PAYLOAD_NAMES[kind]).write_bytes(res.download)
        for rel, raw in sorted((res.review_files or {}).items()):
            dest = written / "bundle-source" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)

    return IntakeResult(res.decision, res.reasons, res.detail["checks"], slug if written else None,
                        kind, strike, written, update=bool(update and written),
                        previous_version=previous if update else None,
                        version=meta.get("version") if written else None,
                        changes=(meta.get("changelog") or [{}])[0].get("notes") if update and written else None)


# Re-uploading or updating something already listed is not an attempt to pass off content.
_NO_STRIKE = {"provenance.duplicate-item", "provenance.update"}

# Listing fields the shelf owns inside a packaged manifest. A re-add from the item's source
# repository ships the source's manifest, which often leaves these empty: the #123 shelf sync
# re-added fortidast that way and PR #117's help_online link was lost. On an update, a field
# the shelf published but the new manifest leaves empty is carried over; a different non-empty
# value from the source stays (that is upstream's new value) and is reported as an info check.
# Listing fields that only exist in meta.yaml (the tests block, use_cases) need no list: the
# update merge only replaces them when the form brings a non-empty value of its own.
SHELF_MANIFEST_FIELDS = ("help_online",)


def _keep_listing_fields(item: Path, files: dict[str, bytes]) -> list[CheckResult]:
    """Patch a re-add's package manifests so they keep the shelf's listing fields.

    The manifests of the item this upload replaces are read from ``item`` (package/*/info.json)
    and matched by manifest name; matching manifests in ``files`` are rewritten in place, in the
    published JSON form. Returns one info check per field the source sets to a different value.
    """
    shelf: dict[str, dict[str, Any]] = {}
    for p in (item / "package").glob("*/info.json"):
        try:
            m = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(m, dict) and m.get("name"):
            shelf[str(m["name"])] = m
    notes: list[CheckResult] = []
    for rel, raw in sorted(files.items()):
        if not rel.endswith("/info.json"):
            continue
        try:
            new = json.loads(raw)
        except ValueError:
            continue
        was = shelf.get(str(new.get("name") or "")) if isinstance(new, dict) else None
        if not was:
            continue
        changed = False
        for field in SHELF_MANIFEST_FIELDS:
            had, have = str(was.get(field) or ""), str(new.get(field) or "")
            if not had or have == had:
                continue
            if have:
                notes.append(CheckResult("listing.upstream", Severity.INFO, f"The source sets {field} itself",
                                         f"The source repository sets {field} to {have}; the shelf had "
                                         f"published {had}. The source's value is kept.",
                                         location=rel))
            else:
                new[field] = had          # the source leaves it empty: keep what the shelf published
                changed = True
        if changed:
            files[rel] = (json.dumps(new, indent=2, ensure_ascii=False) + "\n").encode()
    return notes


def _block(id_: str, title: str, detail: str) -> CheckResult:
    return CheckResult(id_, Severity.BLOCK, title, detail)


def _existing(detail: dict[str, Any], kind: str | None, content: Path, author: str,
              author_id: int | None) -> tuple[Path | None, list[CheckResult]]:
    """The uploader's own item this upload is a new version of, or why it can't be published.

    Playbooks and packs are matched by their playbooks (uuids and step structure),
    connectors and widgets by their manifest name. Someone else's item is never
    replaced; an item without a recorded GitHub id can only be changed by a maintainer.
    """
    from .build import item_dirs

    items = item_dirs(content)
    hits: dict[Path, str] = {}
    if kind in ("connector", "widget"):
        name = detail.get("_name") or ""
        if name:
            hits = {item: k for k, item in items if k == kind and _manifest_name(item) == name}
    elif detail.get("_widget_bundle"):
        from .intake import read_upload
        wanted = set(detail.get("_bundle_names") or [])
        for k, item in items:
            if k != "solution-pack":
                continue
            try:
                from .build import payload_of
                old = read_upload(payload_of(item))
                old_names = {e.get("apiName") for e in old.data.get("contents", {}).get("widgets", [])
                             if isinstance(e, dict)} if old.widget_bundle else set()
            except Exception:
                continue
            if wanted & old_names:
                hits[item] = k
        keys = fingerprints(detail.get("_collections") or [])
        known = published_playbooks(content) if keys else {}
        slugs = {known[k][0] for k in keys if k in known}
        hits.update({item: k for k, item in items if item.name in slugs})
    else:
        keys = fingerprints(detail.get("_collections") or [])
        known = published_playbooks(content) if keys else {}
        slugs = {known[k][0] for k in keys if k in known}
        hits = {item: k for k, item in items if item.name in slugs}
    if not hits:
        return None, []

    out: list[CheckResult] = []
    own: list[Path] = []
    for item, k in sorted(hits.items()):
        meta = yaml.safe_load((item / "meta.yaml").read_text()) or {}
        mine = str(meta.get("author") or "").lower() == author.lower()
        if not mine and maintainers.is_maintainer(meta, author, author_id):
            # A maintainer updates the item in place; it keeps its author of record.
            if k != kind:
                out.append(_block("provenance.update", "Already published",
                                  f"Part of this is already on the site as {k} '{item.name}'. "
                                  f"Upload a new version of that {k} instead."))
            else:
                own.append(item)
        elif not mine:
            out.append(_block("provenance.duplicate-item", "Already published",
                              f"This is already on the site as '{item.name}' by another contributor."))
        elif not (isinstance(meta.get("author_id"), int) and meta["author_id"] == author_id):
            out.append(_block("provenance.update", "Can't update this item",
                              f"'{item.name}' is listed under your name but wasn't uploaded from your account. "
                              "Ask a maintainer to update it."))
        elif k != kind:
            out.append(_block("provenance.update", "Already published",
                              f"Part of this is already on the site as your {k} '{item.name}'. "
                              f"Upload a new version of that {k} instead."))
        else:
            own.append(item)
    if out:
        return None, out
    if len(own) > 1:
        names = ", ".join(f"'{i.name}'" for i in own)
        return None, [_block("provenance.update", "Matches more than one of your items",
                             f"This upload matches {names}. Update them one at a time.")]
    return own[0], []


def _repo_of(url: Any) -> str:
    m = re.match(r"^https://github\.com/([^/\s]+/[^/\s#?]+?)(?:\.git)?/?(?:[#?].*)?$", str(url or "").strip())
    return m.group(1).lower() if m else ""


def _publisher_blocks(pub: dict[str, Any], target: Path | None) -> list[CheckResult]:
    """A release from GitHub Actions (trusted publishing) may only update an existing item, and only
    from the repository that item lists as its ``source``."""
    repo = str(pub.get("repository") or "")
    if target is None:
        return [_block("provenance.publisher", "Release doesn't match an item",
                       f"A release from {repo} can only update an existing item. Upload a new item with soarshelf login.")]
    old = yaml.safe_load((target / "meta.yaml").read_text()) or {}
    allowed = {_repo_of(old.get("source"))} | {str(r).lower() for r in old.get("trusted_publishers") or []}
    if repo.lower() not in allowed - {""}:
        return [_block("provenance.publisher", "Release from a repository this item doesn't name",
                       f"'{target.name}' accepts releases from its source repository ({old.get('source') or 'none set'}), "
                       f"not {repo}. Set source: (or trusted_publishers:) in its meta.yaml.")]
    return []


def _manifest_name(item: Path) -> str:
    pkg = item / "package"
    paths = sorted(pkg.glob("*/info.json")) if pkg.is_dir() else [item / "info.json"]
    for p in paths:
        try:
            return str(json.loads(p.read_text()).get("name") or "")
        except (OSError, ValueError, AttributeError):
            continue
    return ""


def _version_key(v: str) -> tuple[int, ...] | None:
    m = re.match(r"^(\d+(?:\.\d+){0,3})", v)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _bump(v: str) -> str:
    key = _version_key(v)
    if key is None:
        return ""
    parts = list(key) + [0] * (3 - len(key))
    parts[-1] += 1
    return ".".join(str(x) for x in parts)



def _kept_on_update(item: Path, new_files: dict[str, bytes] | None) -> dict[str, bytes]:
    """What an update must carry over from the item folder it replaces: the item's icon, its
    evidence, docs and tests folders, and its pictures (package images/) when the new package brings none. Without this an update that uploads only code wipes
    the screenshots and the icon. Paths are relative to the item folder."""
    kept: dict[str, bytes] = {}
    icon = item / "icon.svg"
    if icon.is_file():
        kept["icon.svg"] = icon.read_bytes()
    # Kept beside the package and never part of an upload: proof pictures, notes, recorded cases.
    for d in ("evidence", "docs", "tests"):
        for p in sorted((item / d).rglob("*")):
            if p.is_file() and not p.is_symlink():
                kept[p.relative_to(item).as_posix()] = p.read_bytes()
    if new_files is not None and not any("/images/" in f"/{rel}" for rel in new_files):
        old_pics = [p for p in (item / "package").rglob("*") if p.is_file() and p.parent.name == "images"]
        tops = sorted({rel.split("/", 1)[0] for rel in new_files if "/" in rel})
        top = tops[0] if len(tops) == 1 else ""
        for p in old_pics:
            kept[str(Path("package") / top / "images" / p.name)] = p.read_bytes()
    # Recorded vendor answers and docs inside the package: release packages leave both out. The grade reads the
    # recordings and the README links to docs/permissions.md.
    for sub in ("tests/mockpack", "docs"):
        if new_files is None or any(rel.partition("/")[2].startswith(f"{sub}/") for rel in new_files):
            continue
        tops = sorted({rel.split("/", 1)[0] for rel in new_files if "/" in rel})
        if len(tops) == 1:
            for folder in (item / "package").glob(f"*/{sub}"):
                for p in sorted(folder.rglob("*")):
                    if p.is_file() and not p.is_symlink():
                        kept[(Path("package") / tops[0] / sub / p.relative_to(folder)).as_posix()] = p.read_bytes()
    return kept

def _updated_meta(old: dict[str, Any], new: dict[str, Any], upload_version: str, form: dict[str, Any],
                  previous: str) -> tuple[dict[str, Any], CheckResult | None]:
    """meta.yaml for a new version: the form's values over the old ones, the first
    publish date kept, and a changelog entry for this version."""
    version = new.get("version") or ""
    if not version:
        # A package carries its own version; a playbook without one gets the next patch number.
        version = upload_version if upload_version and upload_version != previous else _bump(previous)
    a, b = _version_key(version), _version_key(previous)
    if not version or version == previous or (a is not None and b is not None and a <= b):
        return old, _block("provenance.update", "Version must go up",
                           f"Your item is at version {previous or 'unknown'}. Upload it with a higher version.")

    meta = dict(old)
    for k, v in new.items():
        if v not in (None, "", []):
            meta[k] = v
    meta["version"] = version
    meta["published"] = old.get("published") or new.get("published")
    meta["updated"] = date.today().isoformat()
    log = [e for e in (old.get("changelog") or []) if isinstance(e, dict)]
    if not log and previous:
        log = [{"version": previous, "date": str(old.get("published") or ""), "notes": "First published."}]
    notes = re.sub(r"\s+", " ", str(form.get("changes") or "")).strip()[:500] or "Updated."
    meta["changelog"] = [{"version": version, "date": meta["updated"], "notes": notes}, *log][:50]
    return meta, None


_ZW = "\u200b"


def _inert(text: str, limit: int = 300) -> str:
    """User-influenced text in a PR body: no @mentions, links or markup.

    Markup characters are dropped and a zero-width space breaks mentions,
    issue references and anything GitHub would autolink (scheme://, www.,
    bare domains, emails)."""
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(text)[:limit])
    text = re.sub(r"[`*_\[\]<>|#~()!\\&;]", "", text)  # & ; : no HTML entities
    text = re.sub(r"[:.]", lambda m: _ZW + m.group(0) + _ZW, text).replace("@", "@" + _ZW)
    return text


_ICON = {"block": "✗", "warn": "!", "info": "·", "pass": "✓"}


def pr_body(report: dict[str, Any], login: str, submission_id: str) -> str:
    decision = report.get("decision")
    lines = [
        f"Submitted by **{_inert(login, 40)}** through the upload page (submission `{submission_id}`).",
        "",
        "**Auto-publish:** checks passed for this contributor's trust tier."
        if decision == "publish" else "**Needs review**",
        "",
    ]
    if report.get("update"):
        lines[1:1] = ["", f"**Update** of an existing item (by its uploader or a maintainer): version {_inert(report.get('previousVersion') or '?', 20)}"
                          f" → {_inert(report.get('version') or '?', 20)}. Changes: {_inert(report.get('changes') or '')}"]
    for r in report.get("reasons") or []:
        lines.append(f"- {_inert(r)}")
    lines += ["", "<details><summary>Check results</summary>", ""]
    for c in report.get("checks") or []:
        loc = f" ({_inert(c.get('location', ''), 120)})" if c.get("location") else ""
        lines.append(f"- {_ICON.get(c.get('severity'), '?')} {_inert(c.get('title', ''))}{loc}")
    lines += ["", "</details>", "", "The file in this PR is the sanitized output of the pipeline, not the upload."]
    return "\n".join(lines) + "\n"
