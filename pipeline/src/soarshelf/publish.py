"""Publish one change to the catalogue in storage: no commit, no pull request (docs/storage.md).

Each attempt starts from the live state in a fresh workspace, applies the change, brings solution packs that bundle
the item up to date, builds the whole site with the code that is deployed, and switches the live state. When
something else was published meanwhile the storage API refuses and the next attempt starts from the new state.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from . import catalog
from .catalog import CatalogError, Client

ATTEMPTS = 6
TYPE_DIRS = {"playbook": "playbooks", "solution-pack": "solution-packs", "connector": "connectors", "widget": "widgets"}
PAYLOADS = {"playbook": "playbook.json", "solution-pack": "pack.zip"}
# Shelf-owned folders and files beside the uploaded part. An update takes them from the published item, never from
# the upload job's output.
SHELF_OWNED = ("icon.svg", "evidence", "docs", "tests")


class Refused(CatalogError):
    """The change may not be published. The message is for the person who sent it."""


def _git(where: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True).stdout.strip()


def workspace(client: Client, repo: Path, where: Path, cache: Path | None = None) -> dict[str, Any]:
    """``where/content`` with the live items and the repo's collections and contributors. It is staged in a git repo
    of its own: the checks that compare with a git ref take the returned state's ``base`` (a tree)."""
    content = where / "content"
    content.mkdir(parents=True)
    for p in (repo / "content").iterdir():
        if p.name in catalog.ITEM_DIRS:
            continue
        if p.is_dir():
            shutil.copytree(p, content / p.name)
        else:
            shutil.copy2(p, content / p.name)
    state = catalog.pull(client, content, where / "state.json", cache)
    _git(where, "init", "-q")
    _git(where, "add", "-Af", "content")
    state["base"] = _git(where, "write-tree")
    return state


def _meta(folder: Path) -> dict[str, Any]:
    try:
        return yaml.safe_load((folder / "meta.yaml").read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raise Refused(f"{folder.name} has no meta.yaml") from None


def _owned_by(meta: dict[str, Any], login: str, uid: int) -> bool:
    from .maintainers import is_maintainer
    uploader = str(meta.get("author") or "").lower() == login.lower() and meta.get("author_id") == uid
    return uploader or is_maintainer(meta, login, uid)


def place_upload(content: Path, staged: Path, login: str, uid: int) -> tuple[str, str, str]:
    """Put a checked upload (``staged``: report.json and content/<type>/<slug>/) into ``content``.

    The upload job handled untrusted input, so nothing it wrote is taken on faith: one item folder, only the files an
    upload may bring, and for an update an item this account owns. Returns (action, item, version)."""
    report = json.loads((staged / "report.json").read_text(encoding="utf-8"))
    folder, slug = TYPE_DIRS.get(str(report.get("type"))), str(report.get("slug"))
    item = f"{folder}/{slug}"
    if folder is None or not catalog._ITEM.match(item):
        raise Refused("the check result names no valid item")
    src, dest = staged / "content" / item, content / item
    links = [p for p in (staged / "content").rglob("*") if p.is_symlink() or not (p.is_file() or p.is_dir())]
    if links:
        raise Refused("links are not allowed in an upload")
    stray = [p for p in (staged / "content").rglob("*") if p.is_file() and not p.is_relative_to(src)]
    if stray:
        raise Refused("the upload touches more than one item")

    meta, update = _meta(src), report.get("update") is True
    packaged = (src / "package").is_dir()
    if packaged and report["type"] not in ("connector", "widget"):
        raise Refused(f"a {report['type']} cannot carry a package folder")
    payload = PAYLOADS.get(report["type"], "info.json")
    if not packaged and not (src / payload).is_file():
        raise Refused(f"the upload has no {payload}")
    allowed = {"meta.yaml", "package"} if packaged else {"meta.yaml", payload, "bundle-source"}
    # The readable view is written again below, by this code, from the payload.
    unexpected = {p.name for p in src.iterdir()} - allowed - set(SHELF_OWNED if update else ())
    if unexpected:
        raise Refused(f"unexpected files in the upload: {', '.join(sorted(unexpected))}")
    if not _owned_by(meta, login, uid):
        raise Refused("the item is credited to someone else")

    kept: dict[str, bytes] = {}
    if update:
        if not dest.is_dir():
            raise Refused("this item is no longer on the shelf")
        old = _meta(dest)
        if not _owned_by(old, login, uid):
            raise Refused("this item belongs to someone else")
        if str(old.get("version")) != str(report.get("previousVersion")):
            raise Refused(f"version {old.get('version')} was published after this upload was checked. Upload it again")
        for name in SHELF_OWNED:
            top = dest / name
            for p in [top] if top.is_file() else sorted(top.rglob("*")):
                if p.is_file():
                    kept[p.relative_to(dest).as_posix()] = p.read_bytes()
        shutil.rmtree(dest)
    elif any((content / d / slug).exists() for d in catalog.ITEM_DIRS):
        raise Refused("another item took this name meanwhile. Upload it again")
    dest.mkdir(parents=True)
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if p.is_file() and rel.parts[0] in allowed:
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest / rel)
    for rel, data in kept.items():
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest / rel).write_bytes(data)
    return ("update" if update else "add"), item, str(meta.get("version") or "")


def replace_item(content: Path, item: str, folder: Path) -> tuple[str, str, str]:
    """A maintainer's edit: the item folder as edited replaces the published one."""
    if not catalog._ITEM.match(item) or not (content / item).is_dir():
        raise Refused(f"{item} is not on the shelf")
    if not (folder / "meta.yaml").is_file():
        raise Refused("the edited folder has no meta.yaml")
    shutil.rmtree(content / item)
    shutil.copytree(folder, content / item)
    return "edit", item, str(_meta(content / item).get("version") or "")


def follow_packs(content: Path) -> list[dict[str, Any]]:
    """Bring solution packs up to date with the items they bundle. A pack whose maintainer has to look first is left
    as it was. Returns those."""
    from .hubindex import hub_index
    from .packs import follow
    changes, problems = follow(content, hub_index())
    waiting = [c.to_dict() for c in changes if c.decision != "publish"]
    for slug in {c["pack"] for c in waiting}:
        _git(content.parent, "checkout", "-q", "--", f"content/solution-packs/{slug}")
    return waiting + [{"pack": "", "item": "", "version": "", "decision": "review", "reasons": [p]} for p in problems]


def site_version(repo: Path, code: str) -> str:
    """Names a build after the site's own code. The name is written into every page, so with the commit in it
    a change anywhere in the repository would change (and upload) all of them."""
    return _git(repo, "rev-parse", f"{code}:site")


def build_site(repo: Path, content: Path, code: str) -> Path:
    """The whole site from ``content``, built with the checked-out code."""
    from .build import build
    if build(content, repo / "site" / "static"):
        raise CatalogError("the site data did not build; see the findings above")
    env = {**os.environ, "SITE_VERSION": site_version(repo, code)}
    env.pop("INTERNAL_TOKEN", None)          # the build needs no secrets
    subprocess.run(["pnpm", "run", "build"], cwd=repo / "site", check=True, env=env, stdout=sys.stderr)
    return repo / "site" / "build"


def use_code(repo: Path, code: str) -> None:
    """Build with the code that is deployed: check it out and start this command again under it."""
    if _git(repo, "rev-parse", "HEAD") == code:
        return
    if os.environ.get("SOARSHELF_CODE") == code:
        raise CatalogError(f"could not switch to the deployed code {code[:12]}")
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise CatalogError(f"the deployed site runs {code[:12]}; check that commit out first")
    print(f"switching to the deployed code {code[:12]}", file=sys.stderr)
    _git(repo, "fetch", "-q", "--depth=1", "origin", code)
    _git(repo, "checkout", "-q", "--force", "--detach", code)
    subprocess.run(["pnpm", "install", "--frozen-lockfile"], cwd=repo / "site", check=True, stdout=sys.stderr)
    os.environ["SOARSHELF_CODE"] = code
    os.execv(sys.executable, [sys.executable, "-m", "soarshelf.cli", *sys.argv[1:]])


Change = Callable[[Path], tuple[str, str, str]]


def publish(client: Client, repo: Path, change: Change, *, by: str, note: str = "",
            build_fn: Callable[[Path, Path, str], Path] = build_site) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        for attempt in range(ATTEMPTS):
            work = Path(tmp) / str(attempt)
            state = workspace(client, repo, work, Path(tmp) / "cache")
            use_code(repo, state["code"])
            content = work / "content"
            action, item, version = change(content)
            if (content / item).is_dir():
                from . import review_yaml
                review_yaml.sync_item(content / item, False)
            waiting = follow_packs(content)
            site = build_fn(repo, content, state["code"])
            catalog.check_app(client, state, site)
            try:
                res = catalog.push(client, content, site, state=state, action=action, by=by, code=state["code"],
                                   slug=item.split("/")[1], version=version, note=note)
            except CatalogError as exc:
                if ": 409 " in str(exc) and attempt < ATTEMPTS - 1:
                    print("something else was published meanwhile; starting again", file=sys.stderr)
                    continue
                raise
            return {**res, "action": action, "item": item, "slug": item.split("/")[1], "version": version, "waiting": waiting}
    raise AssertionError("unreachable")


def publish_code(client: Client, repo: Path, *, by: str, deploy: Callable[[Path], None],
                 build_fn: Callable[[Path, Path, str], Path] = build_site) -> dict[str, Any]:
    """New site code: build it with the live items, deploy it, then make the pages built by it live."""
    code = _git(repo, "rev-parse", "HEAD")
    deployed = False
    with tempfile.TemporaryDirectory() as tmp:
        for attempt in range(ATTEMPTS):
            work = Path(tmp) / str(attempt)
            state = workspace(client, repo, work, Path(tmp) / "cache")
            site = build_fn(repo, work / "content", code)
            if not deployed:
                # Pages served before the switch, or open in a browser, still ask for the previous code files.
                out = Path(tmp) / "deploy"
                shutil.copytree(site, out)
                catalog.keep_old_app(client, state, out)
                deploy(out)
                deployed = True
            try:
                return catalog.push(client, work / "content", site, state=state, action="code", by=by, code=code)
            except CatalogError as exc:
                if ": 409 " not in str(exc) or attempt == ATTEMPTS - 1:
                    raise
                print("something was published meanwhile; building again", file=sys.stderr)
    raise AssertionError("unreachable")


# --- command line ---------------------------------------------------------------------------------

def add_parser(sub: Any) -> None:
    p = sub.add_parser("publish", help="publish one change to the catalogue in storage (used by the workflows)")
    p.add_argument("--site-url")
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--by", required=True, help="GitHub login the change is recorded under")
    p.add_argument("--note", default="")
    p.add_argument("--report", type=Path, help="write the result as JSON")
    s = p.add_subparsers(dest="what", required=True)
    x = s.add_parser("upload", help="a checked upload")
    x.add_argument("--staged", type=Path, required=True, help="folder with report.json and content/")
    x.add_argument("--uid", type=int, required=True)
    x = s.add_parser("edit", help="replace an item's folder with an edited copy")
    x.add_argument("item")
    x.add_argument("folder", type=Path)
    x = s.add_parser("restore", help="switch an item back to an earlier version")
    x.add_argument("item")
    x.add_argument("version")
    x = s.add_parser("remove", help="take an item off the shelf (its versions stay stored)")
    x.add_argument("item")
    x = s.add_parser("code", help="deploy new site code and rebuild the pages with it")
    x.add_argument("--deploy", required=True, help="command that deploys the folder given as its last argument")
    p.set_defaults(fn=main)
    w = sub.add_parser("workspace", help="a folder with the published items; prints the git tree to compare changes with")
    w.add_argument("where", type=Path)
    w.add_argument("--repo", type=Path, default=Path("."))
    w.add_argument("--site-url")
    w.set_defaults(fn=main_workspace)


def main_workspace(a: Any) -> int:
    try:
        st = workspace(Client(a.site_url), a.repo, a.where)
    except CatalogError as exc:
        print(f"✗ {exc}")
        return 1
    print(st["base"])          # for `soarshelf grade --base` and `loadcheck --base`
    return 0


def main(a: Any) -> int:
    client, repo = Client(a.site_url), a.repo.resolve()

    def removed(content: Path) -> tuple[str, str, str]:
        if not catalog._ITEM.match(a.item) or not (content / a.item).is_dir():
            raise Refused(f"{a.item} is not on the shelf")
        shutil.rmtree(content / a.item)
        return "remove", a.item, ""

    def restored(content: Path) -> tuple[str, str, str]:
        print(catalog.restore(client, content, a.item, a.version), file=sys.stderr)
        return "rollback", a.item, str(_meta(content / a.item).get("version") or "")

    def deploy(folder: Path) -> None:
        import shlex
        subprocess.run([*shlex.split(a.deploy), str(folder)], check=True, cwd=repo / "site", stdout=sys.stderr)

    try:
        if a.what == "code":
            res = publish_code(client, repo, by=a.by, deploy=deploy)
        else:
            changes: dict[str, Change] = {
                "upload": lambda c: place_upload(c, a.staged, a.by, a.uid),
                "edit": lambda c: replace_item(c, a.item, a.folder),
                "restore": restored, "remove": removed}
            res = publish(client, repo, changes[a.what], by=a.by, note=a.note)
    except (CatalogError, subprocess.CalledProcessError) as exc:
        print(f"✗ {exc}")
        if a.report:
            a.report.write_text(json.dumps({"error": str(exc), "refused": isinstance(exc, Refused)}))
        return 1
    if a.report:
        a.report.write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return 0
