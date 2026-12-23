"""The storage client: archives that round-trip, a publish that can't lose items, versions that come back."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest

from soarshelf import catalog, review


class FakeSite(catalog.Client):
    """The site's catalogue API, in memory."""

    def __init__(self) -> None:
        super().__init__("https://soarshelf.example.com", "test")
        self.blobs: dict[str, bytes] = {}
        self.snapshots: list[dict] = []

    def call(self, method, path, body=None, ctype="application/json", tries=4):
        part = path.rsplit("/", 1)[-1]
        if path == "/api/catalog":
            if not self.snapshots:
                raise catalog.CatalogError("GET /api/catalog: 404 nothing published")
            return json.dumps({"id": len(self.snapshots), **self.snapshots[-1]}).encode()
        if path.endswith("/missing"):
            return json.dumps({"missing": [s for s in json.loads(body)["shas"] if s not in self.blobs]}).encode()
        if path.endswith("/snapshots"):
            data = json.loads(body)
            if data["parent"] != len(self.snapshots):
                raise catalog.CatalogError("POST: 409 someone else published")
            assert all(i["sha"] in self.blobs for i in data["content"].values())
            assert data["site"] in self.blobs and set(data["siteFiles"]) <= set(self.blobs)
            self.snapshots.append(data)
            return json.dumps({"id": len(self.snapshots)}).encode()
        if path == "/api/catalog/sources":
            return json.dumps([v for s in self.snapshots for v in s["content"].values()]).encode()
        if path.startswith("/api/catalog/versions/"):
            item = path.removeprefix("/api/catalog/versions/")
            return json.dumps([s["content"][item] for s in reversed(self.snapshots) if item in s["content"]]).encode()
        if method == "PUT":
            assert hashlib.sha256(body).hexdigest() == part
            self.blobs[part] = body
            return b"{}"
        return self.blobs[part]


def _item(content: Path, item: str, version: str, code: str = "x = 1\n") -> None:
    d = content / item
    (d / "package").mkdir(parents=True, exist_ok=True)
    (d / "meta.yaml").write_text(f"title: T\nversion: {version}\n")
    (d / "package" / "a.py").write_text(code)


@pytest.fixture
def world(tmp_path):
    content, site = tmp_path / "content", tmp_path / "build"
    _item(content, "connectors/one", "1.0.0")
    _item(content, "widgets/two", "1.0.0", "y = 1\n")
    (content / "collections").mkdir()
    (content / "collections" / "c.yaml").write_text("a: 1\n")
    for f, text in {"index.html": "<p>hello</p>" * 50, "data/index.json": "[]", "_app/immutable/a.js": "let a=1;" * 40}.items():
        (site / f).parent.mkdir(parents=True, exist_ok=True)
        (site / f).write_text(text)
    client = FakeSite()
    kw = {"by": "someone", "code": "a" * 40}
    catalog.push(client, content, site, state=None, action="import", **kw)
    return client, content, site, kw, tmp_path / "state.json"


def test_archive_depends_only_on_contents(tmp_path):
    _item(tmp_path, "connectors/one", "1.0.0")
    first = catalog.tar_item(tmp_path / "connectors/one")
    out = tmp_path / "copy"
    assert catalog.untar_item(gzip.compress(first), out) == catalog.sha256(first)
    assert catalog.tar_item(out) == first


@pytest.mark.parametrize("name,kind", [("../evil", tarfile.REGTYPE), ("/etc/evil", tarfile.REGTYPE), ("l", tarfile.SYMTYPE)])
def test_unsafe_archives_do_not_leave_the_folder(tmp_path, name, kind):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = tarfile.TarInfo(name)
        info.type, info.linkname = kind, "/etc/passwd" if kind == tarfile.SYMTYPE else ""
        t.addfile(info)
    try:
        catalog.untar_item(gzip.compress(buf.getvalue()), tmp_path / "in" / "out")
    except (catalog.CatalogError, tarfile.FilterError):
        pass
    outside = [p for p in tmp_path.rglob("*") if p.is_file() and not p.is_relative_to(tmp_path / "in" / "out")]
    assert not outside and not Path("/etc/evil").exists()


def test_update_uploads_only_what_changed_and_keeps_the_rest(world):
    client, content, site, kw, state = world
    st = catalog.pull(client, content, state)
    assert (content / "collections" / "c.yaml").is_file()
    _item(content, "connectors/one", "1.1.0", "x = 2\n")
    (site / "index.html").write_text("<p>new</p>" * 50)
    res = catalog.push(client, content, site, state=st, action="update", slug="one", version="1.1.0", **kw)
    assert res["changed"] == ["connectors/one"] and res["uploaded"] == 3      # archive, index.html, file list
    assert catalog.compare(client, content, site) == []


def test_a_publish_cannot_drop_items(world):
    client, content, site, kw, state = world
    st = catalog.pull(client, content, state)
    (content / "widgets/two/meta.yaml").unlink()
    with pytest.raises(catalog.CatalogError, match="would disappear"):
        catalog.push(client, content, site, state=st, action="update", slug="one", **kw)
    assert catalog.push(client, content, site, state=st, action="remove", slug="two", **kw)["removed"] == ["widgets/two"]


def test_a_code_deploy_cannot_change_items(world):
    client, content, site, kw, state = world
    st = catalog.pull(client, content, state)
    _item(content, "connectors/one", "9.9.9")
    with pytest.raises(catalog.CatalogError, match="altered items"):
        catalog.push(client, content, site, state=st, action="code", **kw)


def test_restore_brings_an_older_version_back(world):
    client, content, site, kw, state = world
    st = catalog.pull(client, content, state)
    _item(content, "connectors/one", "1.1.0", "x = 2\n")
    catalog.push(client, content, site, state=st, action="update", slug="one", **kw)
    st = catalog.pull(client, content, state)
    assert catalog.restore(client, content, "connectors/one", "1.0.0") == "1.1.0 -> 1.0.0"
    assert (content / "connectors/one/package/a.py").read_text() == "x = 1\n"
    with pytest.raises(catalog.CatalogError, match="never published as 7"):
        catalog.restore(client, content, "connectors/one", "7.0.0")


def test_a_build_with_other_code_files_is_refused_and_old_ones_can_be_kept(world):
    client, content, site, kw, state = world
    st = catalog.pull(client, content, state)
    catalog.check_app(client, st, site)
    old = site / "_app/immutable/a.js"
    text = old.read_text()
    old.rename(old.with_name("b.js"))
    with pytest.raises(catalog.CatalogError, match="deployed site lacks"):
        catalog.check_app(client, st, site)
    assert catalog.keep_old_app(client, st, site) == 1 and old.read_text() == text


def test_backup_holds_every_version(world, tmp_path):
    client, content, *_ = world
    assert catalog.backup(client, tmp_path / "bk") == 2
    assert len(list((tmp_path / "bk/sources").iterdir())) == 2


def test_review_lists_changed_files_with_diffs(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        d.mkdir()
        (d / "same.txt").write_text("same")
    (a / "x.py").write_text("a\nb\n")
    (b / "x.py").write_text("a\nc\n")
    (b / "p.png").write_bytes(b"\x89PNG\0\0")
    (b / "playbook.json").write_text("{}")
    rows = {r["path"]: r for r in review.changes(a, b)["files"]}
    assert set(rows) == {"x.py", "p.png", "playbook.json"}
    assert (rows["x.py"]["added"], rows["x.py"]["removed"]) == (1, 1) and "+c" in rows["x.py"]["diff"]
    assert rows["p.png"]["diff"] is None and rows["playbook.json"]["diff"] is None


def test_review_compares_a_versioned_package_folder_with_its_predecessor(tmp_path):
    for root, version in (("a", "1.0.2"), ("b", "1.0.3")):
        d = tmp_path / root / "package" / f"w-{version}"
        d.mkdir(parents=True)
        (d / "same.js").write_text("same")
        (d / "info.json").write_text(version)
    rows = review.changes(tmp_path / "a", tmp_path / "b")["files"]
    assert [(r["path"], r["status"]) for r in rows] == [("package/w-1.0.3/info.json", "changed")]
