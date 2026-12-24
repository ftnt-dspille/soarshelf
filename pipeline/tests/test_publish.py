"""Publishing one change: the upload job's output is not trusted, versions can't go backwards, races start again."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from soarshelf import catalog, publish
from soarshelf.publish import Refused

from .test_catalog import FakeSite

ANA = {"login": "ana", "uid": 11}


def item(root: Path, name: str, version: str, author: str = "ana", uid: int = 11, code: str = "x = 1\n") -> Path:
    d = root / name
    (d / "package" / "w").mkdir(parents=True, exist_ok=True)
    (d / "package" / "w" / "a.py").write_text(code)
    (d / "meta.yaml").write_text(yaml.safe_dump({"title": "T", "version": version, "author": author, "author_id": uid}))
    return d


def staged(tmp: Path, name: str, version: str, previous: str | None = None, **kw) -> Path:
    out = tmp / "staged"
    item(out / "content", name, version, **kw)
    kind = {"connectors": "connector", "widgets": "widget"}[name.split("/")[0]]
    (out / "report.json").write_text(json.dumps({"slug": name.split("/")[1], "type": kind, "update": previous is not None,
                                                 "previousVersion": previous, "version": version}))
    return out


def git(where: Path, *args: str, stdin: str | None = None) -> str:
    who = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True, input=stdin,
                          env={**os.environ, **who}).stdout.strip()


def commit(where: Path) -> None:
    git(where, "update-ref", "HEAD", git(where, "commit-tree", git(where, "write-tree"), "-m", "x"))


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    item(r / "content", "connectors/one", "1.0.0")
    (r / "content" / "connectors/one/evidence").mkdir()
    (r / "content" / "connectors/one/evidence/p.png").write_bytes(b"\x89PNG\0")
    item(r / "content", "widgets/two", "1.0.0", author="bo", uid=22)
    (r / "content" / "contributors.yaml").write_text("trusted: []\n")
    git(r, "init", "-q")
    git(r, "add", "-A")
    commit(r)
    return r


def fake_build(repo: Path, content: Path, code: str) -> Path:
    site = repo / "out"
    (site / "data").mkdir(parents=True, exist_ok=True)
    (site / "_app" / "immutable").mkdir(parents=True, exist_ok=True)
    (site / "_app" / "immutable" / f"{code[:6]}.js").write_text(code)
    for old in (site / "_app" / "immutable").iterdir():
        if old.name != f"{code[:6]}.js":
            old.unlink()
    (site / "index.html").write_text(" ".join(f"{k}@{catalog._version(v)}" for k, v in catalog.item_folders(content).items()))
    (site / "data" / "index.json").write_text("[]")
    return site


@pytest.fixture
def live(repo, monkeypatch):
    monkeypatch.setattr(publish, "follow_packs", lambda content: [])
    client = FakeSite()
    code = publish._git(repo, "rev-parse", "HEAD")
    catalog.push(client, repo / "content", fake_build(repo, repo / "content", code), state=None, action="import", by="ana", code=code)
    return client


def go(client, repo, change, **kw):
    return publish.publish(client, repo, change, by="ana", build_fn=fake_build, **kw)


def upload(client, repo, folder, login="ana", uid=11):
    return go(client, repo, lambda c: publish.place_upload(c, folder, login, uid))


def pulled(client, tmp_path) -> Path:
    out = tmp_path / "now"
    catalog.pull(client, out)
    return out


def test_an_update_goes_live_and_keeps_the_shelfs_own_files(live, repo, tmp_path):
    res = upload(live, repo, staged(tmp_path, "connectors/one", "1.1.0", "1.0.0", code="x = 2\n"))
    assert (res["action"], res["slug"], res["version"], res["changed"]) == ("update", "one", "1.1.0", ["connectors/one"])
    now = pulled(live, tmp_path)
    assert (now / "connectors/one/package/w/a.py").read_text() == "x = 2\n"
    assert (now / "connectors/one/evidence/p.png").is_file()
    assert publish._git(repo, "status", "--porcelain", "content") == ""       # the repo itself is not touched


def test_a_new_item_is_added(live, repo, tmp_path):
    assert upload(live, repo, staged(tmp_path, "widgets/three", "1.0.0"))["action"] == "add"
    assert (pulled(live, tmp_path) / "widgets/three").is_dir()


@pytest.mark.parametrize("name,previous,change,why", [
    ("widgets/two", "1.0.0", {}, "belongs to someone else"),
    ("widgets/two", "1.0.0", {"author": "bo", "uid": 22}, "credited to someone else"),
    ("connectors/one", "0.9.0", {}, "was published after"),
    ("connectors/one", None, {}, "took this name"),
    ("widgets/one", None, {}, "took this name"),
    ("widgets/gone", "1.0.0", {}, "no longer on the shelf"),
])
def test_uploads_that_may_not_be_published(live, repo, tmp_path, name, previous, change, why):
    with pytest.raises(Refused, match=why):
        upload(live, repo, staged(tmp_path, name, "2.0.0", previous, **change))
    assert len(live.snapshots) == 1


@pytest.mark.parametrize("extra", ["content/widgets/two/meta.yaml", "content/contributors.yaml", "content/connectors/one/run.sh"])
def test_extra_files_are_refused(live, repo, tmp_path, extra):
    out = staged(tmp_path, "connectors/one", "1.1.0", "1.0.0")
    (out / extra).parent.mkdir(parents=True, exist_ok=True)
    (out / extra).write_text("x")
    with pytest.raises(Refused, match="more than one item|unexpected files"):
        upload(live, repo, out)


def test_the_upload_job_cannot_change_evidence(live, repo, tmp_path):
    out = staged(tmp_path, "connectors/one", "1.1.0", "1.0.0")
    (out / "content/connectors/one/evidence").mkdir()
    (out / "content/connectors/one/evidence/p.png").write_bytes(b"other")
    upload(live, repo, out)
    assert (pulled(live, tmp_path) / "connectors/one/evidence/p.png").read_bytes() == b"\x89PNG\0"


def test_a_race_starts_again_from_the_new_state(live, repo, tmp_path):
    calls = []

    def change(content: Path):
        calls.append(1)
        if len(calls) == 1:         # someone else publishes while this one builds
            upload(live, repo, staged(tmp_path, "widgets/three", "1.0.0"))
        return publish.replace_item(content, "connectors/one", item(tmp_path / "e", "connectors/one", "1.0.1"))

    go(live, repo, change)
    now = pulled(live, tmp_path)
    assert len(calls) == 2 and (now / "widgets/three").is_dir()
    assert catalog._version(now / "connectors/one") == "1.0.1"


def test_new_code_is_deployed_once_with_the_old_code_files_beside_it(live, repo, tmp_path):
    (repo / "x").write_text("new")
    git(repo, "add", "-A")
    commit(repo)
    seen = []
    publish.publish_code(live, repo, by="ana", build_fn=fake_build,
                         deploy=lambda d: seen.append(sorted(p.name for p in (d / "_app/immutable").iterdir())))
    assert len(seen) == 1 and len(seen[0]) == 2
    assert len(catalog.app_files(live, live.live()["site"])) == 1             # and the list doesn't grow with every deploy


def test_a_checkout_that_is_not_the_deployed_code_is_refused(live, repo, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    live.snapshots[-1]["code"] = "b" * 40
    with pytest.raises(catalog.CatalogError, match="check that commit out"):
        go(live, repo, lambda c: ("edit", "connectors/one", "1"))


def test_a_build_is_named_after_the_sites_own_code(repo):
    (repo / "site").mkdir()
    names = []
    for path, text in (("site/a.ts", "1"), ("worker.ts", "2"), ("site/a.ts", "3")):
        (repo / path).write_text(text)
        git(repo, "add", "-A")
        commit(repo)
        names.append(publish.site_version(repo, git(repo, "rev-parse", "HEAD")))
    assert names[0] == names[1] != names[2]
