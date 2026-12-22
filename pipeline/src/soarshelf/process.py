"""Run every check on one item and produce its published form.

``process(meta, payload_path, trust, hub)`` is the single entry point used by
both the CLI self-check and the site build. It returns the item detail
(docs/data-contract.md ``ItemDetail``, minus build-time fields) and the bytes
of the sanitized download.
"""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import posixpath
import re
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pyfsr.exports import Export, ExportError
from pyfsr.exports import Severity as PackSeverity

from . import config, deps as deps_mod, graph, inside, maintainers, packs as packs_mod, policy, setup_guide
from .checks import brand, secrets, structure
from .hubindex import HubIndex
from .intake import Upload, load_json, read_upload
from .model import CheckResult, ParsedCollection, RejectedUpload, Severity, worst
from .parse import parse_collections, parse_workflow
from .sanitize import new_report, report_results, sanitize_collections, sanitize_workflow


@dataclass
class Processed:
    detail: dict[str, Any]
    download: bytes | None
    filename: str | None
    decision: str                  # "publish" | "review" | "reject"
    reasons: list[str]
    files: dict[str, bytes] | None = None     # package source to commit (connector/widget .tgz)
    assets: dict[str, bytes] | None = None    # extra files next to the download (screenshots)
    review_files: dict[str, bytes] | None = None  # widget bundle source, committed beside the archive

    @property
    def checks(self) -> list[CheckResult]:
        return self.detail["_results"]


def _meta_checks(meta: dict[str, Any], kind: str, packaged: bool = False) -> list[CheckResult]:
    out = []
    for key in ("title", "summary", "use_cases"):
        if not meta.get(key):
            out.append(CheckResult("meta.required", Severity.BLOCK, f"meta.yaml is missing '{key}'"))
    bad = [u for u in meta.get("use_cases") or [] if u not in config.USE_CASE_IDS]
    if bad:
        out.append(CheckResult("meta.use-case", Severity.BLOCK, "Unknown use case",
                               f"{', '.join(bad)}. Valid: {', '.join(sorted(config.USE_CASE_IDS))}"))
    if len(str(meta.get("summary") or "")) > 160:
        out.append(CheckResult("meta.summary", Severity.WARN, "Summary is longer than 160 characters"))
    if (meta.get("license") or "MIT") != "MIT":
        out.append(CheckResult("meta.license", Severity.BLOCK, "Content must be shared under the MIT licence"))
    if kind in CODE_KINDS and not packaged and not str(meta.get("source") or "").startswith("https://"):
        out.append(CheckResult("meta.source", Severity.BLOCK, f"A {kind} manifest on its own needs a source URL",
                               f"Upload the {kind}'s .tgz instead, or set 'source' to its public repository."))
    versions = [str(e.get("version")) for e in meta.get("changelog") or [] if isinstance(e, dict)]
    dupes = sorted({v for v in versions if versions.count(v) > 1})
    if dupes:
        out.append(CheckResult("meta.changelog", Severity.BLOCK, "The changelog lists a version more than once",
                               f"{', '.join(dupes)}: each entry needs its own version (the item page keys entries by it)."))
    top = next((e for e in meta.get("changelog") or [] if isinstance(e, dict) and e.get("version")), None)
    if top and meta.get("version") and str(top["version"]) != str(meta["version"]):
        out.append(CheckResult("meta.changelog", Severity.BLOCK, "The newest changelog entry is not the item's version",
                               f"version is {meta['version']} but the changelog starts at {top['version']}: "
                               "add an entry for the new version at the top."))
    if err := maintainers.problems(meta):
        out.append(CheckResult("meta.maintainers", Severity.BLOCK, "Maintainers are malformed", err))
    from . import packs
    for err in packs.bundles(meta)[1]:
        out.append(CheckResult("meta.bundles", Severity.BLOCK, "Bundled items are malformed", err))
    out += _enhances_checks(meta, kind)
    if kind in CODE_KINDS:
        for key in ("solution_packs", "official_fork"):
            if meta.get(key):
                out.append(CheckResult("meta.applies", Severity.WARN, f"'{key}' is ignored for this item type",
                                       "It only applies to playbook and solution-pack items."))
    return out + brand.listing(meta)


def _enhances_checks(meta: dict[str, Any], kind: str) -> list[CheckResult]:
    """``enhances:`` declares an item as a fork of a Content Hub connector.

    Shape only; whether the hub connector exists is checked against the
    snapshot in ``_connector``, where the package and the hub are both at
    hand. ``version`` is the fork point (the hub version it was branched
    from), recorded for honesty -- the diff itself always compares against
    the hub snapshot's current, so it keeps up as the hub moves.
    """
    enh = meta.get("enhances")
    if enh is None:
        return []
    if not isinstance(enh, dict) or not str(enh.get("connector") or "").strip():
        return [CheckResult("meta.enhances", Severity.BLOCK,
                            "'enhances' needs the Content Hub connector name",
                            "meta.yaml: enhances: {connector: <hub connector name>, "
                            "version: <hub version it forked from>, changes: <what changed>}")]
    out = []
    if kind != "connector":
        out.append(CheckResult("meta.enhances", Severity.WARN,
                                "'enhances' only applies to connector items",
                                f"It has no effect on a {kind}; remove the block."))
    if kind == "connector":
        if len(str(enh.get("changes") or "")) > 500:
            out.append(CheckResult("meta.enhances.changes", Severity.WARN,
                                   "'enhances.changes' is longer than 500 characters",
                                   "The short story belongs here; the long one in the description."))
    version = str(enh.get("version") or "").strip()
    if version and not re.fullmatch(r"\d+(\.\d+){0,4}", version):
        out.append(CheckResult("meta.enhances.version", Severity.WARN,
                               "'enhances.version' should look like 1.2.3",
                               f"Got '{version}'. The Content Hub lists {version!r}-style versions."))
    return out


def _uuids_of(doc_collections: list[dict[str, Any]]) -> dict[str, str]:
    out = {}
    for c in doc_collections:
        if c.get("uuid"):
            out[str(c["uuid"])] = str(c.get("name") or "")
        for w in c.get("workflows") or []:
            if isinstance(w, dict) and w.get("uuid"):
                out[str(w["uuid"])] = f"{c.get('name')} › {w.get('name')}"
    return out


# --- per-type handlers ---------------------------------------------------------

# Item types whose payload is code that runs on the platform: listed by
# manifest with a source link, never hosted, always reviewed.
CODE_KINDS = ("connector", "widget")
_SAFE_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
_REVIEW_NOTE = {
    False: "Only the manifest is published here; the code stays in the linked repository.",
    True: "The download is rebuilt from the reviewed source, so it is exactly what the reviewer read.",
}


def _package_checks(up: Upload) -> list[CheckResult]:
    from . import package

    files = up.members or {}
    results: list[CheckResult] = []
    for name, raw in sorted(files.items()):
        if not package.is_text(name) or name == f"{up.package_top}/info.json":   # the manifest is scanned already
            continue
        found = secrets.scan({name: raw.decode("utf-8", "replace")})
        # Bundled libraries are full of long strings and sample addresses; only hard hits count there.
        if package._vendored(name) or not name.endswith(".py") and not name.endswith(".json"):
            found = [r for r in found if r.severity is Severity.BLOCK or r.id != "secrets.high-entropy"]
        results += found
    results += package.review_hints(files)
    if up.kind == "widget":
        results += package.widget_lint(files, up.package_top or "")
    if up.reformatted:
        results.append(CheckResult("package.release-form", Severity.INFO,
                                   "Put into published form (it was exported in development mode)",
                                   "; ".join(up.reformatted)))
    if up.dropped:
        results.append(CheckResult("package.dropped", Severity.INFO, "Build leftovers were left out",
                                   ", ".join(up.dropped[:5]) + (f" and {len(up.dropped) - 5} more" if len(up.dropped) > 5 else "")))
    return results

def _playbook(up: Upload) -> tuple[list[ParsedCollection], dict[str, str], list[CheckResult], bytes, Any]:
    clean, results = sanitize_collections(up.data)
    results += secrets.scan(clean)
    results += brand.content(clean)
    body = json.dumps(clean, indent=2, ensure_ascii=False).encode() + b"\n"
    return parse_collections(clean), _uuids_of(up.data.get("data") or []), results, body, clean.get("macros")


_REPO_DOC_SUFFIXES = (".md", ".txt", ".rst", ".png", ".jpg", ".jpeg", ".gif")
_REPO_DOC_NAMES = ("license", "licence", "notice", "authors", ".gitignore", ".gitattributes", ".editorconfig")
_ARCHIVES = (".zip", ".tgz", ".gz", ".tar", ".whl", ".exe", ".msi", ".sh", ".py", ".js")


def _is_repo_doc(name: str) -> bool:
    """README, LICENSE, git files and a docs/ folder: never published, so harmless."""
    low = name.lower()
    base = posixpath.basename(low)
    if base.endswith(_ARCHIVES):
        return False
    return ("/docs/" in f"/{low}" or base.endswith(_REPO_DOC_SUFFIXES)
            or base in _REPO_DOC_NAMES or base.split(".")[0] in _REPO_DOC_NAMES)


# Part of every install, so never declared.
_PREINSTALLED = {"cyops_utilities"}


def _declare_connectors(rebuilt: dict[str, bytes], root: str, collections: list[ParsedCollection],
                        hub: HubIndex, extra: list[str] | None = None) -> list[tuple[str, str]]:
    """Declare the Content Hub connectors the playbooks call, the way exported packs do.

    The importer installs every connector listed in ``info.json`` contents and
    ``connectors/data.json`` with ``install_mode: rpm`` from the Content Hub, so
    a pack that leaves one out imports playbooks whose steps can't run. Custom
    connectors aren't on the hub and can't be fetched; the setup guide covers those.
    ``extra`` names connectors the steps don't call directly - reached through a
    reference step into another item, or declared in meta.yaml - that the pack
    must install all the same.
    """
    used = sorted({s.arguments.get("connector") for c in collections for pb in c.playbooks for s in pb.steps
                   if isinstance(s.arguments.get("connector"), str)} - _PREINSTALLED)
    used = sorted(set(used) | set(extra or []))
    wanted = [c for c in used if c in hub.connectors]
    info_name = f"{root}info.json"
    info = json.loads(rebuilt[info_name]) if info_name in rebuilt else None
    if not wanted or not isinstance(info, dict):
        return []
    data_name = f"{root}connectors/data.json"
    data = json.loads(rebuilt[data_name]) if data_name in rebuilt else []
    data = data if isinstance(data, list) else []
    contents = info["contents"] if isinstance(info.get("contents"), dict) else {}
    listed = contents["connectors"] if isinstance(contents.get("connectors"), list) else []
    in_info = {e.get("apiName") for e in listed if isinstance(e, dict)}
    in_data = {e.get("name") for e in data if isinstance(e, dict)}

    added = []
    for api in wanted:
        h = hub.connectors[api]
        label = str(h.get("label") or api)
        if api not in in_info:
            listed.append({"name": label, "apiName": api})
        if api not in in_data:
            data.append({"name": api, "label": label, "category": [h["category"]] if h.get("category") else None,
                         "description": "", "publisher": None, "operation_roles": [], "configurations": [],
                         "dataImports": [], "install_mode": "rpm"})
        if api not in in_info or api not in in_data:
            added.append((api, label))
    if added:
        contents["connectors"] = listed
        info["contents"] = contents
        rebuilt[info_name] = json.dumps(info, indent=2, ensure_ascii=False).encode() + b"\n"
        rebuilt[data_name] = json.dumps(data, indent=2, ensure_ascii=False).encode() + b"\n"
    return added


def _pack(up: Upload, hub: HubIndex, registry: dict[str, Any] | None = None,
          declared: list[str] | None = None, bundled: bool = False
          ) -> tuple[list[ParsedCollection], dict[str, str], list[CheckResult], bytes, Any]:
    members = up.members or {}
    root = next(m for m in members if posixpath.basename(m) == "info.json" and m.count("/") <= 1)[:-len("info.json")]
    results: list[CheckResult] = []
    # Copies of widgets or connectors the pack bundles (meta.yaml ``bundles``, see packs.py): only the
    # installers its own data.json declares, and only when the meta declares bundles. Uploads never do.
    carried = set()
    if bundled:
        from . import packs
        carried = {f"{root}{m}" for m in packs.bundled_installers(members) if f"{root}{m}" in members}

    extra = sorted(m for m in members if not m.endswith(config.PACK_MEMBER_SUFFIXES) and m not in carried)
    # A pack zipped from its repository carries docs and git files: drop them, don't reject.
    docs = [m for m in extra if _is_repo_doc(m)]
    extra = [m for m in extra if m not in docs]
    if docs:
        results.append(CheckResult("pack.ignored-files", Severity.INFO,
                                   "Documentation files were left out",
                                   f"Only the exported JSON is published. Ignored: {', '.join(docs[:5])}"
                                   + (f" and {len(docs) - 5} more" if len(docs) > 5 else "")))
    if extra:
        results.append(CheckResult("pack.installers", Severity.BLOCK,
                                   "Files that aren't part of a solution pack export",
                                   "Upload the exported JSON only, and list connectors and widgets as their own "
                                   f"items. Found: {', '.join(extra[:5])}"
                                   + (f" and {len(extra) - 5} more" if len(extra) > 5 else "")))

    with tempfile.NamedTemporaryFile(suffix=".zip") as tmp:
        tmp.write(up.raw)
        tmp.flush()
        try:
            with Export.open(tmp.name) as exp:
                for f in exp.problems():
                    sev = Severity.BLOCK if f.severity is PackSeverity.ERROR else Severity.INFO
                    if f.code == "installer.mode_missing" and "widget " in f.message.lower():
                        sev = Severity.WARN
                    results.append(CheckResult(f"pack.{f.code}", sev, f.message, "", f.path))
        except ExportError as exc:
            results.append(CheckResult("pack.format", Severity.BLOCK, "Not a valid solution pack", str(exc)))

    collections: dict[str, ParsedCollection] = {}
    uuids: dict[str, str] = {}
    rebuilt: dict[str, bytes] = {}
    # One tally for the whole pack, so 160 playbooks give one note each, not 160.
    pack_report = new_report()
    for name in sorted(members):
        if not name.endswith(".json"):
            continue
        rel = name[len(root):]
        doc = load_json(members[name], rel)
        if up.configuration_export and rel == "info.json" and isinstance(doc, dict):
            doc = {k: v for k, v in doc.items() if k not in ("date", "exported_from", "exported_by")}
        if rel.startswith("playbooks/") and isinstance(doc, dict) and doc.get("@type") == "Workflow":
            coll_name = rel.split("/")[1]
            clean, _ = sanitize_workflow(doc, pack_report)
            if doc.get("uuid"):
                uuids[str(doc["uuid"])] = f"{coll_name} › {doc.get('name')}"
            collections.setdefault(coll_name, ParsedCollection(coll_name, "")).playbooks.append(parse_workflow(clean))
            doc = clean
        elif rel.endswith("collection.metadata.json") and isinstance(doc, dict) and doc.get("uuid"):
            uuids[str(doc["uuid"])] = str(doc.get("name") or "")
        results += secrets.scan(doc, rel)
        results += brand.content(doc)
        rebuilt[name] = json.dumps(doc, indent=2, ensure_ascii=False).encode() + b"\n"

    results += report_results(pack_report)
    # Connectors the pack's own steps don't call - reached through a reference
    # into another item, or declared in meta.yaml - must still be installed by
    # the importer, so they go into info.json contents with the rest.
    pack_deps = deps_mod.collect(list(collections.values()), set(uuids), registry)
    extra_connectors = sorted({r["name"] for r in deps_mod.connector_rows(pack_deps, hub) if r["via"]}
                              | set(declared or []))
    added = _declare_connectors(rebuilt, root, list(collections.values()), hub, extra_connectors)
    if added:
        # The export check above ran on the upload; these are declared now.
        results = [r for r in results if not (r.id == "pack.connectors.external_requirement"
                                              and any(f"'{api}'" in r.title for api, _ in added))]
        results.append(CheckResult("pack.connectors-declared", Severity.INFO,
                                   "Connectors added to the pack for automatic install",
                                   "Installing the pack fetches them from the Content Hub: "
                                   + ", ".join(label for _, label in added)))

    for name in sorted(carried):
        rebuilt[name] = members[name]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in rebuilt.items():
            zi = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data, zipfile.ZIP_DEFLATED)
    return list(collections.values()), uuids, results, buf.getvalue(), None


def _widget_bundle(up: Upload, hub: HubIndex) -> tuple[list[CheckResult], bytes, dict[str, bytes]]:
    """Clean a widget-only configuration export and expose all installer source for review."""
    from . import package, packs
    from .intake import _package_upload

    members = up.members or {}
    info_path = next(m for m in members if posixpath.basename(m) == "info.json" and m.count("/") <= 1)
    root = info_path[:-len("info.json")]
    data_path = root + "widgets/data.json"
    def reject(title: str, detail: str = "") -> None:
        raise RejectedUpload(CheckResult("bundle.format", Severity.BLOCK, title, detail))

    if data_path not in members:
        reject("Widget bundle has no widgets/data.json")
    entries = load_json(members[data_path], "widgets/data.json")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 20:
        reject("Widget bundle must list between 1 and 20 widgets")
    declared = up.data["contents"]["widgets"]
    if not all(isinstance(e, dict) and isinstance(e.get("apiName"), str) for e in declared):
        reject("Widget bundle contents are malformed")
    declared_names = [e["apiName"] for e in declared]
    if len(set(declared_names)) != len(declared_names):
        reject("Widget bundle lists a widget more than once")
    results = [CheckResult("provenance.widget-bundle", Severity.WARN, "Widget bundle requires review",
                           "A maintainer reviews the source of every included widget.")]
    review: dict[str, bytes] = {}
    clean: dict[str, bytes] = {}
    clean_entries: list[dict[str, str]] = []
    names: list[str] = []
    paths: set[str] = set()
    total = 0
    for entry in entries:
        if not isinstance(entry, dict):
            reject("Widget bundle entry is malformed")
        name, ver, path = (str(entry.get(k) or "") for k in ("name", "version", "installer_path"))
        if not all(_SAFE_PART.fullmatch(v) and ".." not in v for v in (name, ver, path)) or not path.endswith(".tgz"):
            reject("Widget bundle has an invalid installer name")
        if entry.get("install_mode") != "tgz" or name in names or path in paths:
            reject("Widget bundle has a duplicate or unsupported installer")
        source = root + "widgets/" + path
        if source not in members or len(members[source]) > config.MAX_PACKAGE_BYTES:
            reject("Widget bundle installer is missing or too large", path)
        widget_up = _package_upload(path, package.clean_images(package.read_tgz(members[source])))
        if widget_up.kind != "widget" or widget_up.data.get("name") != name or str(widget_up.data.get("version") or "") != ver:
            reject("Widget installer does not match its bundle manifest", path)
        widget_files = widget_up.members or {}
        total += sum(len(raw) for raw in widget_files.values())
        if total > config.MAX_ZIP_UNCOMPRESSED:
            reject("Widget bundle expands beyond the size limit")
        widget_results, _, widget = _widget(widget_up, hub)
        results += widget_results + _package_checks(widget_up)
        title = widget["title"] or name
        names.append(name)
        paths.add(path)
        clean["extras/widgets/" + path] = package.build_tgz(widget_files)
        for filename, raw in widget_files.items():
            review[f"{name}/{filename}"] = raw
        clean_entries.append({"name": name, "version": ver, "title": title,
                              "install_mode": "tgz", "installer_path": path})
    if set(names) != set(declared_names):
        reject("Widget bundle contents do not match its installers")
    unexpected = {p for p in members if p.startswith(root + "widgets/")} - {data_path} - {
        root + "widgets/" + p for p in paths}
    if set(up.data["contents"]) == {"widgets"}:
        unexpected |= set(members) - {info_path, data_path} - {root + "widgets/" + p for p in paths}
    if unexpected:
        reject("Widget bundle contains unsupported files", ", ".join(sorted(unexpected)[:5]))
    minimum = str(up.data.get("fsrMinCompatibility") or "")
    if minimum and not re.fullmatch(r"\d+(?:\.\d+){0,3}", minimum):
        reject("Widget bundle has an invalid compatibility version")
    info: dict[str, Any] = {"contents": {"widgets": [{"apiName": e["name"], "name": e["title"]} for e in clean_entries]}}
    if minimum:
        info["fsrMinCompatibility"] = minimum
    clean["extras/info.json"] = json.dumps(info, indent=2, ensure_ascii=False).encode() + b"\n"
    clean["extras/widgets/data.json"] = json.dumps(clean_entries, indent=2, ensure_ascii=False).encode() + b"\n"
    return results, packs.write_members(clean), review


def _enhanced(up: Upload, hub: HubIndex, meta: dict[str, Any],
              results: list[CheckResult], name: str) -> dict[str, Any] | None:
    """The ``enhances`` block turned inside out: the hub original's facts and
    the machine-measured difference between it and this package.

    The operation diff is against the hub snapshot's CURRENT version, so it
    stays truthful as the hub original moves: when Fortinet absorbs a fork's
    additions upstream, the diff shrinks to none and the listing says so --
    the "forgotten fork" keeps honest. ``baseVersion`` records which hub
    version the fork was actually branched from, when the author knows.
    """
    enh = meta.get("enhances")
    if not isinstance(enh, dict) or not str(enh.get("connector") or "").strip():
        return None
    # Hub machine names are lowercase; be forgiving of a hand-typed title case.
    base = str(enh.get("connector")).strip().lower()
    entry = hub.connectors.get(base)
    if entry is None:
        near = difflib.get_close_matches(base, hub.connectors, n=1)
        hint = f" Did you mean '{near[0]}'?" if near else ""
        results.append(CheckResult("connector.enhances-unknown", Severity.BLOCK,
                                   "Not a Content Hub connector",
                                   f"'{base}' is not in the Content Hub snapshot.{hint}"))
        return None

    fork_ops: dict[str, str] = {str(o.get("operation")): _text(o.get("title"), 120)
                                for o in (up.data.get("operations") or [])[:300]
                                if isinstance(o, dict) and o.get("operation")}
    hub_ops = {str(o) for o in (entry.get("operations") or [])}
    added = sorted(set(fork_ops) - hub_ops)
    dropped = sorted(hub_ops - set(fork_ops))
    hub_ver = str(entry.get("version") or "")
    changes = _text(enh.get("changes"), 500) or None
    enhanced = {
        "connector": base,
        "label": str(entry.get("label") or base),
        "hubVersion": hub_ver,
        "baseVersion": str(enh.get("version") or "").strip() or None,
        # Same machine name: installs over the hub original, configurations survive.
        "sameName": base == name,
        "added": [{"name": a, "title": fork_ops[a]} for a in added],
        "removed": dropped,
        "hubCount": len(hub_ops),
        "url": str(entry.get("help") or "") or None,
        "changes": changes,
    }
    if added or dropped:
        results.append(CheckResult(
            "connector.enhanced", Severity.INFO,
            f"Enhanced fork of the Content Hub connector {enhanced['label']}",
            f"+{len(added)} / -{len(dropped)} operations vs the hub's {hub_ver}."
            + (f" Adds {', '.join(added[:5])}{'...' if len(added) > 5 else ''}." if added else "")
            + (f" Drops {', '.join(dropped[:5])}{'...' if len(dropped) > 5 else ''}." if dropped else "")))
    else:
        results.append(CheckResult(
            "connector.enhanced.no-delta", Severity.WARN,
            "No operation-level difference against the hub original",
            f"The operation list matches the Content Hub's {enhanced['label']} {hub_ver} exactly. If the fork only "
            "fixes code or parameters, say what in 'enhances.changes'; if nothing changed, the hub original "
            "is the right download for everyone."))
    if not changes and not added and not dropped:
        results.append(CheckResult(
            "connector.enhanced.no-notes", Severity.WARN,
            "An enhanced fork should say what changed",
            "Fill 'enhances.changes' or the description, or the listing cannot tell users "
            "why they would pick this over the hub original."))
    if enhanced["sameName"] and up.data.get("version") and hub_ver:
        theirs, ours = _vkey(str(hub_ver)), _vkey(str(up.data.get("version")))
        if theirs is not None and ours is not None and ours <= theirs:
            results.append(CheckResult(
                "connector.enhanced.version", Severity.WARN,
                "The fork's version is not above the hub original's",
                f"This installs over '{base}' {hub_ver} with same-named version "
                f"'{up.data.get('version')}', so an in-place upgrade looks like a downgrade. "
                f"Version it above the hub's {hub_ver}."))
    return enhanced


def _vkey(version: str) -> tuple[int, ...] | None:
    """Numbers only, for ordering; None when the string is not dotted numbers."""
    if re.fullmatch(r"\d+(\.\d+){1,4}", version.strip()):
        return tuple(int(p) for p in version.strip().split("."))
    return None


def _connector(up: Upload, hub: HubIndex, meta: dict[str, Any],
               ) -> tuple[list[CheckResult], bytes, list[dict[str, Any]], dict[str, Any] | None]:
    m = up.data
    results = secrets.scan(m, "info.json")
    name = str(m.get("name") or "")
    if not name:
        results.append(CheckResult("connector.name", Severity.BLOCK, "Manifest has no 'name'"))
    enhanced = _enhanced(up, hub, meta, results, name)
    if name in hub.connectors and enhanced is None:
        results.append(CheckResult("connector.on-hub", Severity.WARN,
                                   "A connector with this name is on the Content Hub",
                                   "If this is your enhanced fork of that connector, declare it with an "
                                   "'enhances:' block in meta.yaml (the hub connector's name, the hub version "
                                   "you forked from, what changed) so the listing links the original and "
                                   "shows the difference; if it is unrelated to that connector, rename it."))
    ops = [_operation(o) for o in (m.get("operations") or [])[:300] if isinstance(o, dict)]
    # "type" marks the trimmed manifest as a connector when the build re-reads it.
    keep = {"type": "connector", **{k: m.get(k) for k in ("name", "label", "version", "description", "category", "publisher")}}
    keep["operations"] = ops
    keep["configuration"] = {"fields": _params((m.get("configuration") or {}).get("fields") if isinstance(m.get("configuration"), dict) else None)}
    results.append(CheckResult("connector.review", Severity.INFO, "Connector code is reviewed by a maintainer",
                               _REVIEW_NOTE[bool(up.package_top)]))
    return results, json.dumps(keep, indent=2, ensure_ascii=False).encode() + b"\n", ops, enhanced


def _bundled_playbooks(up: Upload) -> tuple[list[ParsedCollection], list[CheckResult]]:
    """The sample playbooks a packaged connector ships in ``playbooks/playbooks.json``.

    Read for display only (the download is the package itself), so a file that does
    not parse costs the connector its playbook view, not its listing.
    """
    want = f"{up.package_top}/playbooks/playbooks.json"
    raw = (up.members or {}).get(want)
    if raw is None:
        return [], []
    try:
        doc = load_json(raw, want)
        return parse_collections(doc), []
    except Exception as exc:  # noqa: BLE001 - any malformed shape just hides the view
        return [], [CheckResult("connector.playbooks", Severity.WARN, "Bundled playbooks could not be read",
                                f"{want}: {str(exc)[:200]}")]


def _text(v: Any, limit: int) -> str:
    """Manifest text on one line, cut at a word with an ellipsis when it's too long."""
    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
        return ""
    s = " ".join(str(v).split())
    return s if len(s) <= limit else s[:limit - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


# A default is shown only for types that can't hold a credential, and never for
# a field whose name or title looks like one, whatever its declared type.
_PLAIN_TYPES = {"select", "multiselect", "checkbox", "integer", "decimal", "datetime", "text", "textarea", "json"}
_SECRETISH = re.compile(r"pass|secret|token|api.?key|apikey|credential|auth|private|cert", re.I)


def _secret_field(p: dict[str, Any], kind: str) -> bool:
    return (kind.lower() not in _PLAIN_TYPES
            or bool(_SECRETISH.search(f"{p.get('name') or ''} {p.get('title') or ''}")))


def _params(raw: Any, depth: int = 0) -> list[dict[str, Any]]:
    """Operation or configuration parameters, trimmed to what a reader needs.

    Keeps the manifest's own key names, so a trimmed manifest reads the same way
    again at build time. Hidden fields are dropped; a password's default never
    leaves the package. ``onchange`` maps an option to the fields it reveals.
    """
    out: list[dict[str, Any]] = []
    for p in (raw if isinstance(raw, list) else [])[:80]:
        if not isinstance(p, dict) or p.get("visible") is False or not p.get("name"):
            continue
        kind = _text(p.get("type"), 24) or "text"
        q: dict[str, Any] = {"name": _text(p.get("name"), 80), "title": _text(p.get("title"), 120) or _text(p.get("name"), 80),
                             "type": kind, "required": p.get("required") is True}
        desc = _text(p.get("description"), 600) or _text(p.get("tooltip"), 600)
        if desc:
            q["description"] = desc
        val = p.get("value")
        if not _secret_field(p, kind) and val not in (None, "", [], {}):
            q["value"] = val if isinstance(val, bool) else _text(val if isinstance(val, (str, int, float)) else json.dumps(val), 160)
        opts = [_text(o, 80) for o in p.get("options") or [] if isinstance(o, (str, int, float))] if isinstance(p.get("options"), list) else []
        if opts:
            q["options"] = opts[:40]
        if depth < 3 and isinstance(p.get("onchange"), dict):
            reveal = {_text(k, 80): _params(v, depth + 1) for k, v in list(p["onchange"].items())[:40]}
            reveal = {k: v for k, v in reveal.items() if k and v}
            if reveal:
                q["onchange"] = reveal
        out.append(q)
    return out


def _operation(o: dict[str, Any]) -> dict[str, Any]:
    op: dict[str, Any] = {"operation": o.get("operation"), "title": o.get("title")}
    desc = _text(o.get("description"), 400)
    if desc:
        op["description"] = desc
    params = _params(o.get("parameters"))
    if params:
        op["parameters"] = params
    out = o.get("output_schema")
    if isinstance(out, dict) and out:
        op["output"] = [_text(k, 80) for k in list(out)[:30]]
    elif isinstance(o.get("output"), list):    # a trimmed manifest, read again at build time
        op["output"] = [_text(k, 80) for k in o["output"][:30]]
    return op


def _widget(up: Upload, hub: HubIndex) -> tuple[list[CheckResult], bytes, dict[str, Any]]:
    """Widgets run in the platform's UI with the viewer's session, so like
    connectors only the manifest is listed; the code stays in its repository."""
    m = up.data
    # Publisher attribution alone is not a copyright notice. Review it rather
    # than rejecting a contributor's own widget solely for naming its publisher.
    attribution = dict(m)
    if isinstance(attribution.get("metadata"), dict):
        attribution["metadata"] = {k: v for k, v in attribution["metadata"].items() if k != "publisher"}
    results = secrets.scan(m, "info.json") + brand.content(attribution)
    publisher = (m.get("metadata") or {}).get("publisher", "") if isinstance(m.get("metadata"), dict) else ""
    if brand._NOTICE.search(str(publisher)):
        results.append(CheckResult("provenance.publisher", Severity.WARN, "Vendor publisher attribution",
                                   "A maintainer must check the attribution and right to share this widget."))
    name = str(m.get("name") or "")
    if name in hub.widgets:
        results.append(CheckResult("widget.on-hub", Severity.WARN,
                                   "A widget with this name is on the Content Hub",
                                   "Rename it if it is a fork, so it can't be confused with the hub version."))
    md = m.get("metadata") if isinstance(m.get("metadata"), dict) else {}

    def strs(v: Any) -> list[str]:
        return [str(x)[:60] for x in v][:10] if isinstance(v, list) else []

    info = {
        "name": name[:80],
        "title": str(m.get("title") or "")[:120],
        "subTitle": str(m.get("subTitle") or "")[:200],
        "version": str(m.get("version") or "")[:20],
        "description": str(md.get("description") or "")[:2000],
        "publisher": str(md.get("publisher") or "")[:80],
        "pages": strs(md.get("pages")),
        "compatibility": strs(md.get("compatibility")),
    }
    results.append(CheckResult("widget.review", Severity.INFO, "Widget code is reviewed by a maintainer",
                               _REVIEW_NOTE[bool(up.package_top)]))
    # Published in the widget's own shape (plus "type"), so the build reads it back the same way.
    published = {"type": "widget", "name": info["name"], "title": info["title"], "subTitle": info["subTitle"],
                 "version": info["version"],
                 "metadata": {k: info[k] for k in ("description", "publisher", "pages", "compatibility")}}
    return results, json.dumps(published, indent=2, ensure_ascii=False).encode() + b"\n", info


def collections_of(payload: Path) -> list[ParsedCollection]:
    """Parse a published payload's playbooks without re-running the checks."""
    up = read_upload(payload)
    if up.kind == "playbook":
        return parse_collections(up.data)
    if up.kind != "solution-pack":
        return []
    out: dict[str, ParsedCollection] = {}
    for name, raw in sorted((up.members or {}).items()):
        parts = name.split("/")
        if "playbooks" not in parts[:-2] or not name.endswith(".json"):
            continue
        doc = load_json(raw, name)
        if isinstance(doc, dict) and doc.get("@type") == "Workflow":
            coll = parts[parts.index("playbooks") + 1]
            out.setdefault(coll, ParsedCollection(coll, "")).playbooks.append(parse_workflow(doc))
    return list(out.values())


ICON_MAX_BYTES = 200_000        # uploaded file size
ICON_MAX_SIDE = 1024            # refuse anything claiming to be larger (decompression bombs)
ICON_OUT_SIDE = 96              # what we publish: re-drawn, no larger than this


def _clean_icon(raw: bytes) -> bytes | None:
    """Re-draw an uploaded icon as a fresh PNG, or None if it isn't a plain small image.

    An uploaded file is never published as is. It is decoded, checked, and its pixels written
    to a new PNG, so nothing hidden rides along: no metadata, no appended data, no
    polyglot file. SVG is never accepted (it can carry script).
    """
    from PIL import Image

    if len(raw) > ICON_MAX_BYTES:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("PNG", "JPEG", "GIF"):
                return None
            w, h = im.size
            if not (0 < w <= ICON_MAX_SIDE and 0 < h <= ICON_MAX_SIDE):
                return None
            im.load()                                   # full decode: a truncated or corrupt file raises
            frame = im.convert("RGBA")                  # first frame only; drops palette, ICC, EXIF, text chunks
    except Exception:
        return None
    frame.thumbnail((ICON_OUT_SIDE, ICON_OUT_SIDE))
    clean = Image.frombytes("RGBA", frame.size, frame.tobytes())    # pixels only, no carried-over info
    out = io.BytesIO()
    clean.save(out, "PNG", optimize=True)
    return out.getvalue()


def _connector_icon(up: Upload) -> tuple[str, bytes] | None:
    """The connector's own icon from its package (info.json names it), cleaned, as ``icon.png``."""
    from . import package

    for key in ("icon_small_name", "icon_large_name"):
        want = str(up.data.get(key) or "").strip()
        if not want or not want.lower().endswith(package.IMAGE_SUFFIXES):
            continue
        for name, raw in (up.members or {}).items():
            if posixpath.basename(name) == want and (png := _clean_icon(raw)):
                return "icon.png", png
    return None


# --- entry point ---------------------------------------------------------------

def process(meta: dict[str, Any], payload: Path, trust: str, hub: HubIndex,
            registry: dict[str, Any] | None = None) -> Processed:
    try:
        up = read_upload(payload)
    except RejectedUpload as exc:
        results = [exc.result]
        return Processed({"_results": results, "checks": [exc.result.to_dict()]}, None, None,
                         "reject", [exc.result.title])

    kind = up.kind
    packaged = bool(up.package_top)
    results = _meta_checks(meta, kind, packaged)
    collections: list[ParsedCollection] = []
    uuids: dict[str, str] = {}
    macros = None
    connector_ops: list[dict[str, Any]] = []
    widget: dict[str, Any] | None = None
    enhanced: dict[str, Any] | None = None
    review_files: dict[str, bytes] | None = None

    if kind == "playbook":
        collections, uuids, res, body, macros = _playbook(up)
    elif kind == "solution-pack":
        if up.widget_bundle:
            try:
                res, body, review_files = _widget_bundle(up, hub)
                other_contents = {k: v for k, v in up.data["contents"].items() if k != "widgets"}
                if other_contents:
                    members = up.members or {}
                    info_path = next(m for m in members if posixpath.basename(m) == "info.json" and m.count("/") <= 1)
                    root = info_path[:-len("info.json")]
                    other = {name: raw for name, raw in members.items() if not name.startswith(root + "widgets/")}
                    other_info = {**up.data, "contents": other_contents}
                    other[info_path] = json.dumps(other_info).encode()
                    other_up = Upload("solution-pack", up.filename, packs_mod.write_members(other), data=other_info,
                                      members=other, configuration_export=True)
                    declared = [c for c in (meta.get("connectors") or []) if isinstance(c, str)]
                    collections, uuids, other_res, other_body, macros = _pack(other_up, hub, registry, declared)
                    res += other_res
                    widgets = packs_mod.read_members(body)
                    other_clean = packs_mod.read_members(other_body)
                    info = json.loads(other_clean[info_path])
                    info["contents"]["widgets"] = json.loads(widgets["extras/info.json"])["contents"]["widgets"]
                    combined = {"extras/" + name[len(root):]: raw for name, raw in other_clean.items()}
                    combined["extras/info.json"] = json.dumps(info, indent=2, ensure_ascii=False).encode() + b"\n"
                    combined.update({name: raw for name, raw in widgets.items() if name != "extras/info.json"})
                    body = packs_mod.write_members(combined)
            except RejectedUpload as exc:
                results.append(exc.result)
                return Processed({"_results": results, "checks": [r.to_dict() for r in results], "type": kind},
                                 None, None, "reject", [exc.result.title])
        else:
            declared = [c for c in (meta.get("connectors") or []) if isinstance(c, str)]
            collections, uuids, res, body, macros = _pack(up, hub, registry, declared, bool(meta.get("bundles")))
    elif kind == "connector":
        res, body, connector_ops, enhanced = _connector(up, hub, meta)
        if packaged:
            collections, extra = _bundled_playbooks(up)
            res += extra
    elif kind == "widget":
        res, body, widget = _widget(up, hub)
    results += res
    shots: list[dict[str, Any]] = []
    assets: dict[str, bytes] = {}
    icon_file: str | None = None
    if packaged:
        from . import package
        results += _package_checks(up)
        body = package.build_tgz(up.members or {})
        for i, (name, raw, w, h) in enumerate(package.screenshots(up.members or {}, up.package_top or "", tuple(str(up.data.get(k) or "") for k in ("icon_small_name", "icon_large_name")))):
            ext = posixpath.splitext(name)[1].lower()
            assets[f"shots/{i + 1}{ext}"] = raw
            shots.append({"file": f"shots/{i + 1}{ext}", "width": w, "height": h, "name": name})
        if kind == "connector" and (icon := _connector_icon(up)):
            assets[icon[0]] = icon[1]
            icon_file = icon[0]

    rows: list[dict[str, Any]] = []
    pack_rows: list[dict[str, Any]] = []
    deps = deps_mod.Dependencies()
    if kind not in CODE_KINDS:
        forks, fork_res = brand.official_forks(meta)
        packs, pack_res = deps_mod.declared_packs(meta, hub)
        results += fork_res + pack_res
        if collections or not up.configuration_export:
            results += structure.run(collections)
        results += brand.provenance(collections, uuids, hub, forks, mixed_pack_review=kind == "solution-pack")
        known = {pb_id for pb_id in uuids}
        deps = deps_mod.collect(collections, known, registry, deps_mod.covered_playbooks(packs, hub))
        rows = deps_mod.connector_rows(deps, hub)
        # meta.yaml `connectors:` declares dependencies the steps cannot show:
        # calls that happen in a referenced playbook, or records handed over by
        # an upstream playbook that is not part of this item.
        rows = deps_mod.declared_rows(rows, [c for c in (meta.get("connectors") or []) if isinstance(c, str)], hub)
        results += deps_mod.checks(deps, rows)
        if kind == "solution-pack":
            for d in up.data.get("dependencies") or []:
                if isinstance(d, dict) and d.get("type") == "solutionpack" and d.get("name"):
                    pack_rows.append({"name": d["name"], "version": d.get("version"),
                                      "hub": "available" if d["name"] in hub.packs else "missing"})
        # meta.yaml `solution_packs:` - packs the user installs first. `minimum` marks
        # the version as the lowest one the item was built against.
        have = {r["name"] for r in pack_rows}
        for p in packs:
            if p.name not in have:
                pack_rows.append({"name": p.name, "version": p.minimum, "hub": p.hub,
                                  "hubVersion": p.hub_version, "minimum": p.minimum is not None})
                have.add(p.name)

    if worst(results) is not Severity.BLOCK:
        results.append(CheckResult("secrets.clean", Severity.PASS, "No credentials found"))

    code = structure.code_steps(collections)
    playbooks = [pb for c in collections for pb in c.playbooks]
    slug = str(meta.get("slug") or "")
    ext = ".zip" if kind == "solution-pack" else ".json"
    # The version is in the file name, so a saved file says which version it is and a
    # page left open never hands out a newer file under the old name.
    version = str(meta.get("version") or "1.0.0")
    filename = f"{slug or 'download'}-{version}{ext}" if _SAFE_PART.fullmatch(version) else f"{slug or 'download'}{ext}"
    if packaged:
        # Manifest values name a file on disk: only plain characters, else fall back to the slug.
        name, ver = str(up.data.get("name") or ""), str(up.data.get("version") or "")
        ok = all(_SAFE_PART.fullmatch(v) and ".." not in v for v in (name, ver))
        filename = f"{name}_{ver}.tgz" if ok else f"{slug or 'download'}.tgz"
    hosted = kind not in CODE_KINDS or packaged
    display = None
    if kind == "connector":
        display = str(up.data.get("label") or up.data.get("name") or "")[:80]
    elif kind == "widget":
        display = str(up.data.get("title") or up.data.get("name") or "")[:80]

    detail: dict[str, Any] = {
        "slug": slug,
        "type": kind,
        "title": meta.get("title", ""),
        "displayName": display,
        "summary": meta.get("summary", ""),
        "description": meta.get("description", ""),
        "useCases": list(meta.get("use_cases") or []),
        "tags": [str(t).lower() for t in meta.get("tags") or []],
        "connectors": [r["name"] for r in rows] or ([up.data.get("name")] if kind == "connector" else []),
        "triggers": sorted({graph.trigger_label(pb) for pb in playbooks}),
        "playbookCount": len(playbooks),
        "stepCount": sum(len(pb.steps) for pb in playbooks),
        "hubStatus": deps_mod.hub_status(rows),
        # Enhanced forks of Content Hub connectors: the hub original's facts and
        # the machine-measured delta (None for everything else).
        "enhanced": enhanced,
        "hasCode": bool(code) or up.widget_bundle,
        "author": {"github": meta.get("author", ""), "trust": trust},
        "version": str(meta.get("version") or (up.data.get("version") if kind != "playbook" else "") or "1.0.0"),
        "minVersion": meta.get("min_version") or (up.data.get("fsrMinCompatibility") if kind == "solution-pack" else None),
        "published": str(meta.get("published") or ""),
        "updated": str(meta.get("updated") or meta.get("published") or ""),
        "source": meta.get("source"),
        "changelog": merged_changelog(_changelog(meta.get("changelog")), package_changelog(up.members or {}, str(meta.get("version") or ""))),
        "lastChange": _last_change(meta),
        "tests": (tests := _tests(meta, str(meta.get("version") or "1.0.0"), sha := hashlib.sha256(body).hexdigest())),
        "tested": _tested(tests),
        "setup": setup_guide.steps(kind, rows, pack_rows, deps, macros, playbooks, bool(code), meta, packaged,
                                   widget_bundle=up.widget_bundle, configuration_export=up.configuration_export),
        "dependencies": {
            "connectors": rows,
            "solutionPacks": pack_rows,
            "modules": [{"name": m, "stock": m in config.CORE_MODULES} for m in sorted(deps.modules)],
        },
        "operations": connector_ops,
        "configuration": _params(up.data["configuration"].get("fields"))
        if kind == "connector" and isinstance(up.data.get("configuration"), dict) else None,
        "widget": widget,
        "checks": [r.to_dict() for r in sorted(results, key=_order)],
        "collections": graph.collections_graph(collections),
        "inside": inside.summarize(packs_mod.read_members(body))
        if kind == "solution-pack" else None,
        "download": {"path": f"/downloads/{slug}/{filename}", "filename": filename,
                     "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)} if hosted else None,
        "icon": f"/downloads/{slug}/{icon_file}" if icon_file else None,
        "screenshots": [{**s_, "path": f"/downloads/{slug}/{s_['file']}"} for s_ in shots],
        "_results": results,
        "_collections": collections,
        "_name": str(up.data.get("name") or "") if kind in CODE_KINDS else "",
        "_widget_bundle": up.widget_bundle,
        "_bundle_names": sorted(e.get("apiName", "") for e in up.data.get("contents", {}).get("widgets", []))
        if up.widget_bundle else [],
    }
    decision, reasons = policy.decide(results, trust=trust, kind=kind, has_code=bool(code) or up.widget_bundle)
    declared_requirements = meta.get("requirements") or []
    if isinstance(declared_requirements, list):
        steps = []
        for req in declared_requirements:
            if not isinstance(req, dict):
                continue
            name, source, url = (str(req.get(k) or "") for k in ("name", "source", "url"))
            if not name or source not in ("content-hub", "soarshelf", "external"):
                continue
            place = {"content-hub": "Content Hub", "soarshelf": "soarshelf", "external": "the linked source"}[source]
            detail_text = f"Install this requirement from {place} before importing."
            if url.startswith("https://") and not any(c.isspace() for c in url):
                detail_text += f" {url}"
            steps.append({"kind": "requirement", "title": f"Install {name}", "detail": detail_text})
        detail["setup"] = steps + detail["setup"]
    # A manifest-only listing still returns its trimmed info.json (what gets committed),
    # but detail["download"] is None, so the build does not offer it as a download.
    return Processed(detail, body, filename, decision, reasons,
                     files=dict(up.members or {}) if packaged else None, assets=assets or None,
                     review_files=review_files)


def _changelog(raw: Any) -> list[dict[str, str]]:
    """meta.yaml ``changelog`` entries, newest first, as plain strings."""
    out = []
    for e in raw if isinstance(raw, list) else []:
        if isinstance(e, dict) and e.get("version"):
            out.append({"version": str(e["version"])[:20], "date": str(e.get("date") or "")[:10],
                        "notes": str(e.get("notes") or "")[:500]})
    return out[:50]


_VERSION_HEAD = re.compile(r"^#{1,3}\s*v?(\d+(?:\.\d+){1,3}[\w.-]*)\s*$", re.M)


def _plain_notes(md: str, limit: int = 800) -> str:
    """Release-note markdown as plain text: headings become label lines, emphasis and code marks go, bullets stay."""
    lines = []
    for ln in md.replace("\r", "").split("\n"):
        t = ln.strip()
        if not t:
            continue
        if t.startswith("#"):
            t = t.lstrip("#").strip().rstrip(":") + ":"
        t = re.sub(r"\*\*|__|`", "", t)
        t = re.sub(r"^[-*+]\s+", "- ", t)
        lines.append(t)
    out = "\n".join(lines)
    return out if len(out) <= limit else out[: limit - 1].rstrip() + "\u2026"


def package_changelog(members: dict[str, bytes], version: str) -> list[dict[str, str]]:
    """The package's own release notes, for an item whose meta.yaml has no changelog.

    ``release_notes.md`` (or CHANGELOG.md) split at its ``## <version>`` headings; a file without
    version headings is one entry for the item's version. Otherwise the info.json ``releaseNotes``.
    """
    def text(name: str) -> str:
        raw = members.get(name) or b""
        return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)

    for name in sorted(members, key=lambda m: (m.count("/"), m)):
        if posixpath.basename(name).lower() in ("release_notes.md", "releasenotes.md", "changelog.md"):
            md = text(name).strip()
            if not md:
                continue
            heads = list(_VERSION_HEAD.finditer(md))
            if not heads:
                return [{"version": version[:20] or "1.0.0", "date": "", "notes": _plain_notes(md)}] if version or md else []
            out = []
            for i, h in enumerate(heads):
                body = md[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(md)]
                notes = _plain_notes(body)
                if notes:
                    out.append({"version": h.group(1)[:20], "date": "", "notes": notes})
            return out[:50]
    for name in sorted(members, key=lambda m: (m.count("/"), m)):
        if posixpath.basename(name) == "info.json":
            try:
                doc = json.loads(text(name))
            except ValueError:
                return []
            notes = str(doc.get("releaseNotes") or doc.get("release_notes") or "").strip()
            if notes:
                return [{"version": str(doc.get("version") or version)[:20], "date": "", "notes": _plain_notes(notes)}]
            return []
    return []


_PLACEHOLDER_NOTES = {"", "updated", "updated.", "first published", "first published.", "initial release", "initial release."}


def merged_changelog(meta_log: list[dict[str, str]], pkg_log: list[dict[str, str]]) -> list[dict[str, str]]:
    """meta.yaml's changelog (it carries the dates), with a placeholder note ("Updated.") replaced by the package's
    own release notes for that version; the package's notes alone when meta.yaml has no changelog."""
    if not meta_log:
        return pkg_log
    by_version = {e["version"]: e["notes"] for e in pkg_log}
    return [dict(e, notes=by_version[e["version"]]) if e["notes"].strip().lower() in _PLACEHOLDER_NOTES and by_version.get(e["version"]) else e
            for e in meta_log]


def _last_change(meta: dict[str, Any]) -> dict[str, str]:
    """What happened to the item most recently: added, or updated to a version."""
    log = _changelog(meta.get("changelog"))
    published = str(meta.get("published") or "")
    if len(log) > 1:
        top = log[0]
        return {"kind": "updated", "version": top["version"],
                "date": top["date"] or str(meta.get("updated") or published), "notes": top["notes"]}
    return {"kind": "added", "version": str(meta.get("version") or "1.0.0"), "date": published, "notes": ""}


TEST_RESULTS = ("ran", "imported")


def _platform_key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _tests(meta: dict[str, Any], version: str, sha256: str) -> list[dict[str, Any]]:
    """meta.yaml ``tested``: what we confirmed on a live FortiSOAR, per item version.

    ``result`` is ``ran`` (the listed playbooks ran to completion) or ``imported``
    (the download imported cleanly). Newest platform first. ``current`` is true only
    when the record names this version AND, if the record carries a sha256, that
    sha256 matches today's build, so swapping the payload under the same version
    drops the badge."""
    out = []
    for e in meta.get("tested") if isinstance(meta.get("tested"), list) else []:
        if not (isinstance(e, dict) and e.get("platform") and e.get("result") in TEST_RESULTS):
            continue
        out.append({
            "platform": str(e["platform"])[:20],
            "version": str(e.get("version") or "")[:20],
            "result": e["result"],
            "playbooks": [str(n)[:200] for n in e.get("playbooks") or [] if isinstance(n, str)][:60],
            "notes": str(e.get("notes") or "")[:1500],
            # A record without a sha256 vouches for the version alone; a record that
            # carries one must match the download being published.
            "current": str(e.get("version") or "") == version
            and (not str(e.get("sha256") or "") or str(e.get("sha256")) == sha256),
        })
    out.sort(key=lambda e: (_platform_key(e["platform"]), e["result"] == "ran"), reverse=True)
    return out[:20]


def _tested(tests: list[dict[str, Any]]) -> dict[str, str] | None:
    """The best result for the current download: ran beats imported, newer platform wins.
    A test of another version or another file doesn't vouch for this one."""
    current = [t for t in tests if t["current"]]
    if not current:
        return None
    best = max(current, key=lambda t: (t["result"] == "ran", _platform_key(t["platform"])))
    return {"platform": best["platform"], "result": best["result"]}


_SEV_ORDER = {"block": 0, "warn": 1, "info": 2, "pass": 3}


def _order(r: CheckResult) -> tuple[int, str]:
    return _SEV_ORDER[r.severity.value], r.id
