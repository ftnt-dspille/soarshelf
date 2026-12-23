"""The published catalogue in storage (docs/storage.md): read it, publish a new state, compare it with a folder.

Items live outside the git repo. Each item's source folder is one archive, and the built site is a set of files;
both are stored under their SHA-256 by the site's API (worker/src/catalog.ts). A publish uploads what is new and then
switches the live state in one step, so a failure half way leaves the site as it was.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

DEFAULT_SITE = "https://soarshelf.pages.dev"
REPO = "ftnt-dspille/soarshelf"
ITEM_DIRS = ("playbooks", "solution-packs", "connectors", "widgets")
_ITEM = re.compile(r"^(?:%s)/[a-z0-9][a-z0-9-]{0,80}$" % "|".join(ITEM_DIRS))
_SHA = re.compile(r"^[0-9a-f]{64}$")
_TEXT = (".html", ".json", ".js", ".mjs", ".css", ".svg", ".xml", ".txt", ".map")
MAX_ITEM_BYTES = 200 * 1024 * 1024          # unpacked, a stop for a broken archive


class CatalogError(RuntimeError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- archives -------------------------------------------------------------------------------------

def tar_item(folder: Path) -> bytes:
    """The item folder as an uncompressed tar that depends only on file names, contents and the executable bit."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as t:
        for p in sorted(folder.rglob("*"), key=lambda p: p.relative_to(folder).as_posix()):
            if p.is_symlink():
                raise CatalogError(f"{p}: links are not allowed in an item")
            if not p.is_file():
                continue
            data = p.read_bytes()
            info = tarfile.TarInfo(p.relative_to(folder).as_posix())
            info.size = len(data)
            info.mode = 0o755 if p.stat().st_mode & 0o100 else 0o644
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def untar_item(archive: bytes, folder: Path) -> str:
    """Unpack an item archive into a new folder. Returns the SHA-256 of the uncompressed tar."""
    with gzip.GzipFile(fileobj=io.BytesIO(archive)) as g:
        raw = g.read(MAX_ITEM_BYTES + 1)
    if len(raw) > MAX_ITEM_BYTES:
        raise CatalogError("item archive is too large")
    folder.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
        for m in t.getmembers():
            if not m.isfile():
                raise CatalogError(f"{m.name}: only plain files are allowed in an item archive")
        t.extractall(folder, filter="data")
    return sha256(raw)


def item_folders(content: Path) -> dict[str, Path]:
    return {f"{d}/{m.parent.name}": m.parent for d in ITEM_DIRS for m in sorted((content / d).glob("*/meta.yaml"))}


def _version(folder: Path) -> str:
    return str((yaml.safe_load((folder / "meta.yaml").read_text(encoding="utf-8")) or {}).get("version") or "")


# --- HTTP -----------------------------------------------------------------------------------------

class Client:
    def __init__(self, site: str | None = None, token: str | None = None):
        self.site = (site or os.environ.get("SOARSHELF_SITE") or DEFAULT_SITE).rstrip("/")
        self.token = token if token is not None else os.environ.get("INTERNAL_TOKEN", "")

    def call(self, method: str, path: str, body: bytes | None = None, ctype: str = "application/json",
             tries: int = 4) -> bytes:
        headers = {"user-agent": "soarshelf-pipeline", "content-type": ctype}
        if path.startswith("/api/internal/"):
            if not self.token:
                raise CatalogError("INTERNAL_TOKEN is not set")
            headers["authorization"] = f"Bearer {self.token}"
        for attempt in range(tries):
            req = urllib.request.Request(self.site + path, data=body, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.read()
            except urllib.error.HTTPError as exc:
                detail = exc.read()[:500].decode("utf-8", "replace")
                final = exc.code == 507 or (exc.code < 500 and exc.code != 429)
                if final or attempt == tries - 1:
                    raise CatalogError(f"{method} {path}: {exc.code} {detail}") from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                if attempt == tries - 1:
                    raise CatalogError(f"{method} {path}: {exc}") from None
            time.sleep(2 ** attempt)
        raise AssertionError("unreachable")

    def get_json(self, path: str) -> Any:
        return json.loads(self.call("GET", path))

    def post(self, path: str, data: Any) -> Any:
        return json.loads(self.call("POST", path, json.dumps(data).encode()))

    def live(self) -> dict[str, Any] | None:
        try:
            return self.get_json("/api/catalog")
        except CatalogError as exc:
            if ": 404 " in str(exc):
                return None
            raise

    def blob(self, sha: str) -> bytes:
        if not _SHA.match(sha):
            raise CatalogError(f"{sha!r} is not a stored file name")
        data = self.call("GET", f"/api/internal/catalog/blobs/{sha}")
        if sha256(data) != sha:
            raise CatalogError(f"stored file {sha[:12]} does not match its name")
        return data

    def upload(self, blobs: dict[str, bytes]) -> int:
        """Store the files the catalogue doesn't have yet. Returns how many were new."""
        if not blobs:
            return 0
        need = self.post("/api/internal/catalog/missing", {"shas": sorted(blobs)})["missing"]  # pyfsr-gap: soarshelf's own API, not FortiSOAR
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda s: self.call("PUT", f"/api/internal/catalog/blobs/{s}", blobs[s],
                                              "application/octet-stream"), need))
        return len(need)


def _source(client: Client, sha: str, cache: Path | None = None) -> bytes:
    if not _SHA.match(sha):
        raise CatalogError(f"{sha!r} is not a stored file name")
    if cache and (cache / sha).is_file():
        data = (cache / sha).read_bytes()
        if sha256(data) == sha:
            return data
    data = client.call("GET", f"/api/catalog/sources/{sha}")
    if sha256(data) != sha:
        raise CatalogError(f"source {sha[:12]} does not match its name")
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / sha).write_bytes(data)
    return data


# --- commands -------------------------------------------------------------------------------------

def pull(client: Client, content: Path, state_file: Path | None = None, cache: Path | None = None) -> dict[str, Any]:
    """Replace the item folders under ``content`` with the live catalogue's. Collections and contributors stay.

    The state written to ``state_file`` is what :func:`push` starts from."""
    live = client.live()
    if live is None:
        raise CatalogError("nothing is published in storage yet")
    items: dict[str, dict[str, str]] = live["content"]
    bad = [k for k in items if not _ITEM.match(k)]
    if bad:
        raise CatalogError(f"unexpected item name {bad[0]!r}")
    with ThreadPoolExecutor(8) as pool:
        data = dict(zip(items, pool.map(lambda v: _source(client, v["sha"], cache), items.values()), strict=True))
    for d in ITEM_DIRS:
        shutil.rmtree(content / d, ignore_errors=True)
    state: dict[str, Any] = {"id": live["id"], "code": live["code"], "site": live["site"], "items": {}}
    for item, archive in data.items():
        state["items"][item] = {**items[item], "tar": untar_item(archive, content / item)}
    if state_file:
        state_file.write_text(json.dumps(state, indent=1))
    return state


def site_files(site: Path) -> tuple[dict[str, list[Any]], dict[str, bytes]]:
    """The built site as (URL path -> [sha, size, gzipped], sha -> stored bytes). Empty files are left out."""
    files: dict[str, list[Any]] = {}
    blobs: dict[str, bytes] = {}
    for p in sorted(site.rglob("*")):
        raw = p.read_bytes() if p.is_file() else b""
        if not raw:
            continue
        body, zipped = raw, 0
        if p.suffix in _TEXT or p.name in ("_headers", "_redirects"):
            packed = gzip.compress(raw, 6, mtime=0)
            if len(packed) < len(raw):
                body, zipped = packed, 1
        sha = sha256(body)
        files["/" + p.relative_to(site).as_posix()] = [sha, len(raw), zipped]
        blobs[sha] = body
    return files, blobs


def push(client: Client, content: Path, site: Path, *, state: dict[str, Any] | None, action: str, by: str, code: str,
         slug: str = "", version: str = "", note: str = "") -> dict[str, Any]:
    """Publish the items under ``content`` and the site built from them as the new live state."""
    old: dict[str, dict[str, str]] = (state or {}).get("items", {})
    blobs: dict[str, bytes] = {}
    items: dict[str, dict[str, str]] = {}
    changed = []
    for item, folder in item_folders(content).items():
        tar = tar_item(folder)
        was = old.get(item)
        if was and was["tar"] == sha256(tar):
            items[item] = {"sha": was["sha"], "version": was["version"]}
            continue
        archive = gzip.compress(tar, 9, mtime=0)
        sha = sha256(archive)
        blobs[sha] = archive
        items[item] = {"sha": sha, "version": _version(folder)}
        changed.append(item)
    gone = sorted(set(old) - set(items))
    # Only a removal may drop an item, and only the one it names (an import mirrors a folder as it is).
    # Anything else is a bug upstream.
    if gone and action != "import" and not (action == "remove" and [g.split("/")[1] for g in gone] == [slug]):
        raise CatalogError(f"refusing to publish: {len(gone)} item(s) would disappear ({', '.join(gone[:5])})")
    if action == "code" and changed:
        raise CatalogError(f"refusing to publish: a code change altered items ({', '.join(changed[:5])})")
    files, site_blobs = site_files(site)
    if "/index.html" not in files or "/data/index.json" not in files:
        raise CatalogError(f"{site} is not a built site")
    manifest = json.dumps({"v": 1, "files": files}, separators=(",", ":"), sort_keys=True).encode()
    blobs |= site_blobs
    blobs[sha256(manifest)] = manifest
    new = client.upload(blobs)
    body = {"parent": (state or {}).get("id", 0), "action": action, "slug": slug, "version": version, "by": by,
            "note": note, "code": code, "content": items, "site": sha256(manifest),
            "siteFiles": sorted({f[0] for f in files.values()})}
    res = client.post("/api/internal/catalog/snapshots", body)  # pyfsr-gap: soarshelf's own API, not FortiSOAR
    return {"id": res["id"], "items": len(items), "changed": changed, "removed": gone, "uploaded": new,
            "files": len(files)}


def mirror(client: Client, content: Path, site: Path, *, by: str, code: str) -> dict[str, Any]:
    """Make storage equal to ``content`` and the site built from it, whatever was there before."""
    with tempfile.TemporaryDirectory() as tmp:
        state = pull(client, Path(tmp) / "content") if client.live() else None
    return push(client, content, site, state=state, action="import", by=by, code=code)


def app_files(client: Client, site_sha: str) -> dict[str, list[Any]]:
    """The live site's own code files (/_app/immutable/...)."""
    files = json.loads(client.blob(site_sha))["files"]
    return {p: f for p, f in files.items() if p.startswith("/_app/immutable/")}


def check_app(client: Client, state: dict[str, Any], site: Path) -> None:
    """Pages built here must load the code files that are deployed: refuse when this build made different ones."""
    live = set(app_files(client, state["site"]))
    mine = {"/" + p.relative_to(site).as_posix() for p in (site / "_app" / "immutable").rglob("*") if p.is_file()}
    extra = sorted(mine - live)
    if extra:
        raise CatalogError(f"this build has {len(extra)} code file(s) the deployed site lacks ({extra[0]})")


def keep_old_app(client: Client, state: dict[str, Any], site: Path) -> int:
    """Copy the live site's code files into a new build, so pages served before the switch keep working."""
    n = 0
    for path, (sha, _size, zipped) in app_files(client, state["site"]).items():
        dest = site / path.lstrip("/")
        if dest.exists() or not dest.resolve().is_relative_to(site.resolve()):
            continue
        data = client.blob(sha)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(gzip.decompress(data) if zipped else data)
        n += 1
    return n


def compare(client: Client, content: Path, site: Path | None = None) -> list[str]:
    """Differences between the live catalogue and a content folder (and, when given, its built site)."""
    live = client.live()
    if live is None:
        return ["nothing is published in storage"]
    out = []
    mine = item_folders(content)
    for item in sorted(set(mine) | set(live["content"])):
        if item not in live["content"]:
            out.append(f"{item}: only in the folder")
        elif item not in mine:
            out.append(f"{item}: only in storage")
        elif gzip.decompress(_source(client, live["content"][item]["sha"])) != tar_item(mine[item]):
            out.append(f"{item}: different")
    if site:
        files, _ = site_files(site)
        stored = json.loads(client.blob(live["site"]))["files"]
        for p in sorted(set(files) | set(stored)):
            if files.get(p) != stored.get(p):
                why = "only in storage" if p not in files else "only in the build" if p not in stored else "different"
                out.append(f"site {p}: {why}")
    return out


def restore(client: Client, content: Path, item: str, version: str) -> str:
    """Put an earlier published version of one item back into ``content``. ``version`` may be the start of its sha."""
    if not _ITEM.match(item):
        raise CatalogError(f"{item}: expected <folder>/<slug>, for example connectors/aws-extended")
    rows = client.get_json(f"/api/catalog/versions/{item}")
    now = _version(content / item) if (content / item).is_dir() else "nothing"
    row = next((r for r in rows if r["version"] == version or len(version) >= 8 and r["sha"].startswith(version)), None)
    if row is None:
        raise CatalogError(f"{item} was never published as {version} (has: {', '.join(r['version'] for r in rows[:10])})")
    archive = _source(client, row["sha"])
    shutil.rmtree(content / item, ignore_errors=True)
    untar_item(archive, content / item)
    return f"{now} -> {row['version']}"


def backup(client: Client, out: Path) -> int:
    """Every version ever published, plus the live state, as plain files."""
    rows = client.get_json("/api/catalog/sources")
    live = client.live()
    if not rows or live is None:
        raise CatalogError("nothing to back up")
    (out / "sources").mkdir(parents=True, exist_ok=True)
    shas = sorted({r["sha"] for r in rows})
    for sha in shas:
        dest = out / "sources" / f"{sha}.tar.gz"
        if not dest.is_file() or sha256(dest.read_bytes()) != sha:       # kept from the previous backup
            dest.write_bytes(_source(client, sha))
    (out / "versions.json").write_text(json.dumps(rows, indent=1))
    (out / "live.json").write_text(json.dumps(live, indent=1))
    return len(shas)


def start_change(client: Client, a: Any) -> None:
    """Start the catalog workflow for a maintainer's change. It runs with GitHub's own permission check."""
    if not _ITEM.match(a.item):
        raise CatalogError(f"{a.item}: expected <folder>/<slug>, for example connectors/aws-extended")
    rows = client.get_json(f"/api/catalog/versions/{a.item}")
    if not rows:
        raise CatalogError(f"{a.item} was never published")
    fields = {"action": a.catalog_cmd, "item": a.item, "note": a.note}
    if a.catalog_cmd == "restore":
        fields["version"] = a.version
    if a.catalog_cmd == "edit":
        if not (a.folder / "meta.yaml").is_file():
            raise CatalogError(f"{a.folder} has no meta.yaml")
        archive = gzip.compress(tar_item(a.folder), 9, mtime=0)
        fields["edit"] = sha256(archive)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / f"{fields['edit']}.tar.gz"
            f.write_bytes(archive)
            if subprocess.run(["gh", "release", "view", "catalog-edits", "-R", REPO], capture_output=True).returncode:
                _gh("release", "create", "catalog-edits", "-R", REPO, "--draft", "--title", "Edits in flight",
                    "--notes", "Working storage of the catalog workflow. Leave it as a draft.")
            _gh("release", "upload", "catalog-edits", str(f), "--clobber", "-R", REPO)
    _gh("workflow", "run", "catalog.yml", "-R", REPO, *(x for k, v in fields.items() if v for x in ("-f", f"{k}={v}")))
    print(f"started: https://github.com/{REPO}/actions/workflows/catalog.yml")


def _gh(*args: str) -> None:
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if r.returncode:
        raise CatalogError(f"gh {args[0]} {args[1]}: {(r.stderr or r.stdout).strip()[:300]}")


# --- command line ---------------------------------------------------------------------------------

def add_parser(sub: Any) -> None:
    p = sub.add_parser("catalog", help="the published catalogue in storage (docs/storage.md)")
    p.add_argument("--site-url", help=f"default: $SOARSHELF_SITE or {DEFAULT_SITE}")
    s = p.add_subparsers(dest="catalog_cmd", required=True)
    content, build = Path("content"), Path("site/build")
    x = s.add_parser("pull", help="replace the item folders under content/ with the published ones")
    x.add_argument("--content", type=Path, default=content)
    x.add_argument("--state", type=Path)
    x.add_argument("--cache", type=Path)
    x = s.add_parser("push", help="publish content/ and the site built from it")
    x.add_argument("--content", type=Path, default=content)
    x.add_argument("--site", type=Path, default=build)
    x.add_argument("--state", type=Path, help="from pull; leave out only for the first import")
    x.add_argument("--action", required=True)
    x.add_argument("--by", required=True)
    x.add_argument("--code", required=True, help="the commit the site was built from")
    for f in ("--slug", "--version", "--note"):
        x.add_argument(f, default="")
    x = s.add_parser("mirror", help="make storage equal to content/ and the built site (before the switch to storage)")
    x.add_argument("--content", type=Path, default=content)
    x.add_argument("--site", type=Path, default=build)
    x.add_argument("--by", required=True)
    x.add_argument("--code", required=True)
    x = s.add_parser("compare", help="list differences between storage and a content folder; exit 1 when there are any")
    x.add_argument("--content", type=Path, default=content)
    x.add_argument("--site", type=Path)
    x = s.add_parser("check-app", help="fail when the build's code files are not the deployed ones")
    x.add_argument("--state", type=Path, required=True)
    x.add_argument("--site", type=Path, default=build)
    x = s.add_parser("keep-app", help="add the live site's code files to a new build")
    x.add_argument("--state", type=Path, required=True)
    x.add_argument("--site", type=Path, default=build)
    x = s.add_parser("hold", help="store an upload that waits for a review; prints its two file names as JSON")
    x.add_argument("--item", type=Path, required=True)
    x.add_argument("--review", type=Path, required=True)
    x = s.add_parser("fetch", help="unpack a held upload")
    x.add_argument("sha")
    x.add_argument("--out", type=Path, required=True)
    x = s.add_parser("unpack", help="unpack an item archive")
    x.add_argument("archive", type=Path)
    x.add_argument("--out", type=Path, required=True)
    for name, text in (("restore", "switch a published item back to an earlier version"),
                       ("remove", "take a published item off the shelf; its versions stay stored"),
                       ("edit", "publish an edited copy of an item's folder")):
        x = s.add_parser(name, help=f"{text} (starts the catalog workflow; needs `gh` and write access)")
        x.add_argument("item", help="<folder>/<slug>, for example connectors/aws-extended")
        if name == "restore":
            x.add_argument("version")
        if name == "edit":
            x.add_argument("folder", type=Path)
        x.add_argument("--note", default="", help="why, for the history")
    x = s.add_parser("versions", help="every published version of an item, newest first")
    x.add_argument("item")
    x = s.add_parser("backup", help="download every published version")
    x.add_argument("--out", type=Path, required=True)
    p.set_defaults(fn=main)


def main(a: Any) -> int:
    client = Client(a.site_url)
    try:
        if a.catalog_cmd == "pull":
            st = pull(client, a.content, a.state, a.cache)
            print(f"snapshot {st['id']}: {len(st['items'])} items")
        elif a.catalog_cmd == "push":
            state = json.loads(a.state.read_text()) if a.state else None
            print(json.dumps(push(client, a.content, a.site, state=state, action=a.action, by=a.by, code=a.code,
                                  slug=a.slug, version=a.version, note=a.note)))
        elif a.catalog_cmd == "mirror":
            res = mirror(client, a.content, a.site, by=a.by, code=a.code)
            print(f"snapshot {res['id']}: {len(res['changed'])} item(s) changed, {res['uploaded']} file(s) uploaded")
        elif a.catalog_cmd == "compare":
            diff = compare(client, a.content, a.site)
            print("\n".join(diff) if diff else "storage and the folder match")
            return 1 if diff else 0
        elif a.catalog_cmd in ("restore", "remove", "edit"):
            start_change(client, a)
        elif a.catalog_cmd == "versions":
            if not _ITEM.match(a.item):
                raise CatalogError(f"{a.item}: expected <folder>/<slug>")
            for r in client.get_json(f"/api/catalog/versions/{a.item}"):
                print(f"{r['version']:12} {r['publishedAt'][:16].replace('T', ' ')}  {r['sha'][:12]}")
        elif a.catalog_cmd == "unpack":
            untar_item(a.archive.read_bytes(), a.out)
        elif a.catalog_cmd == "check-app":
            check_app(client, json.loads(a.state.read_text()), a.site)
        elif a.catalog_cmd == "keep-app":
            print(f"kept {keep_old_app(client, json.loads(a.state.read_text()), a.site)} older code file(s)")
        elif a.catalog_cmd == "hold":
            archive, review = gzip.compress(tar_item(a.item), 9, mtime=0), a.review.read_bytes()
            client.upload({sha256(archive): archive, sha256(review): review})
            print(json.dumps({"held": sha256(archive), "review": sha256(review)}))
        elif a.catalog_cmd == "fetch":
            untar_item(client.blob(a.sha), a.out)
        elif a.catalog_cmd == "backup":
            print(f"{backup(client, a.out)} versions saved in {a.out}")
    except CatalogError as exc:
        print(f"✗ {exc}")
        return 1
    return 0
