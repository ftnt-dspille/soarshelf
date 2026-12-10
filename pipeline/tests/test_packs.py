"""Solution packs that bundle soarshelf widgets: parsing, embedding, following, and the upload check."""
import io
import json
import zipfile
from types import SimpleNamespace

import yaml

from soarshelf import build, packs
from soarshelf.model import Severity

PACK_INFO = {"name": "pk", "label": "Pk", "version": "1.0.0", "type": "solutionpack"}


def _zip(members: dict[str, bytes]) -> bytes:
    return packs.write_members(members)


def _fixture_pack(carried_version="1.0.0", carried_tgz=b"tgz-old"):
    """A pack with one bundled widget ``wName`` at carried_version, and no playbooks."""
    members = {
        "pk/info.json": json.dumps({**PACK_INFO, "contents": {"widgets": [{"apiName": "wName", "title": "W"}]}}).encode(),
        "pk/widgets/data.json": json.dumps([{"name": "wName", "version": carried_version, "title": "W",
                                             "install_mode": "tgz",
                                             "installer_path": f"wName-{carried_version}.tgz"}]).encode(),
        f"pk/widgets/wName-{carried_version}.tgz": carried_tgz,
    }
    return members


def _write_tree(root, *, publisher="pub", publisher_id=5, pack_meta=None, bundles_list=None, trust=None,
                pinned=None):
    content = root / "content"
    (content / "widgets" / "w").mkdir(parents=True)
    (content / "widgets" / "w" / "meta.yaml").write_text(yaml.safe_dump(
        {"title": "W", "author": publisher, "author_id": publisher_id, "version": "1.0.1"}))
    pack = content / "solution-packs" / "pk"
    pack.mkdir(parents=True)
    meta = {"title": "Pk", "version": "1.0.0", "changelog": [{"version": "1.0.0", "date": "2026-01-01",
                                                               "notes": "First published."}],
            "bundles": bundles_list if bundles_list is not None else [{"item": "w", "version": "latest"}],
            **(pack_meta or {})}
    (pack / "meta.yaml").write_text(yaml.safe_dump(meta))
    (pack / "pack.zip").write_bytes(_zip(_fixture_pack(*(pinned or ()))))
    (content / "contributors.yaml").write_text(yaml.safe_dump(trust or {
        "pub": {"trust": "trusted", "id": 5}, "other": {"trust": "new", "id": 6}}))
    return content


def _fake_process(version="1.0.1", name="wName"):
    def fake(item_dir, trust_map, hub, registry=None):
        return SimpleNamespace(decision="publish", download=f"tgz-{version}".encode(),
                               detail={"_name": name, "version": version, "title": "W", "displayName": "W"})
    return fake


def test_bundles_parse_and_report_problems():
    got, bad = packs.bundles({"bundles": [{"item": "a", "version": "latest"}, {"item": "b", "version": "1.2.3"},
                                          {"item": "c"}]})
    assert [(b.item, b.version) for b in got] == [("a", "latest"), ("b", "1.2.3"), ("c", "latest")] and bad == []
    _, bad = packs.bundles({"bundles": [{"item": "Bad Slug"}, {"item": "a", "version": "soon"},
                                        {"item": "a"}, {"item": "a"}]})
    assert len(bad) == 3
    assert packs.bundles({})[0] == []


def test_embed_replaces_the_old_copy_and_lists_the_new_one():
    out = packs.embed(_fixture_pack(), "widget", "wName", "W", "1.0.1", b"tgz-new")
    assert "pk/widgets/wName-1.0.0.tgz" not in out
    assert out["pk/widgets/wName-1.0.1.tgz"] == b"tgz-new"
    assert packs.installed(out, "widget", "wName") == ("1.0.1", "wName-1.0.1.tgz")
    info = json.loads(out["pk/info.json"])
    assert info["contents"]["widgets"] == [{"apiName": "wName", "title": "W"}]


def test_bundled_installers_are_the_declared_copies():
    assert packs.bundled_installers(_fixture_pack()) == ["widgets/wName-1.0.0.tgz"]


def test_latest_bundle_follows_the_item_and_bumps_the_pack(tmp_path, monkeypatch):
    content = _write_tree(tmp_path)
    monkeypatch.setattr(build, "process_item", _fake_process())
    changes, problems = packs.follow(content, hub=None)
    assert problems == [] and len(changes) == 1
    c = changes[0]
    assert (c.item, c.version, c.previous, c.decision) == ("w", "1.0.1", "1.0.0", "publish")

    meta = yaml.safe_load((content / "solution-packs" / "pk" / "meta.yaml").read_text())
    assert meta["version"] == "1.0.1"                                   # PATCH bump
    assert meta["changelog"][0] == {"version": "1.0.1", "date": meta["updated"], "notes": "w updated to 1.0.1"}
    assert meta["changelog"][1]["version"] == "1.0.0"
    members = packs.read_members((content / "solution-packs" / "pk" / "pack.zip").read_bytes())
    assert members["pk/widgets/wName-1.0.1.tgz"] == b"tgz-1.0.1"
    assert packs.installed(members, "widget", "wName")[0] == "1.0.1"
    assert json.loads(members["pk/info.json"])["version"] == "1.0.1"

    # Already current: nothing to do the second time.
    assert packs.follow(content, hub=None)[0] == []


def test_pinned_bundle_never_moves(tmp_path, monkeypatch):
    content = _write_tree(tmp_path, bundles_list=[{"item": "w", "version": "1.0.0"}], pinned=("1.0.0", b"tgz-old"))
    monkeypatch.setattr(build, "process_item", _fake_process("1.0.1"))
    changes, problems = packs.follow(content, hub=None)
    assert changes == [] and problems == []
    members = packs.read_members((content / "solution-packs" / "pk" / "pack.zip").read_bytes())
    assert members["pk/widgets/wName-1.0.0.tgz"] == b"tgz-old"


def test_pin_the_item_does_not_have_is_reported(tmp_path, monkeypatch):
    content = _write_tree(tmp_path, bundles_list=[{"item": "w", "version": "2.0.0"}], pinned=("1.0.0", b"tgz-old"))
    monkeypatch.setattr(build, "process_item", _fake_process("1.0.1"))
    changes, problems = packs.follow(content, hub=None)
    assert changes == [] and problems and "pinned to 2.0.0" in problems[0]


def test_untrusted_publisher_queues_the_change_for_review(tmp_path, monkeypatch):
    content = _write_tree(tmp_path, publisher="other", publisher_id=6)
    monkeypatch.setattr(build, "process_item", _fake_process())
    [c], _ = packs.follow(content, hub=None)
    assert c.decision == "review" and "neither trusted nor a maintainer" in c.reasons[0]


def test_pack_maintainer_may_publish_their_own_widget_updates(tmp_path, monkeypatch):
    content = _write_tree(tmp_path, publisher="other", publisher_id=6,
                          pack_meta={"maintainers": ["other"], "maintainer_ids": [6]})
    monkeypatch.setattr(build, "process_item", _fake_process())
    [c], _ = packs.follow(content, hub=None)
    assert c.decision == "publish"


def test_trust_needs_the_matching_id(tmp_path, monkeypatch):
    content = _write_tree(tmp_path, publisher="pub", publisher_id=77)   # trusted login, wrong account
    monkeypatch.setattr(build, "process_item", _fake_process())
    [c], _ = packs.follow(content, hub=None)
    assert c.decision == "review"


def test_unpublished_bundle_is_a_build_problem(tmp_path):
    content = _write_tree(tmp_path)
    assert packs.unpublished(content, {"w"}) == []
    assert packs.unpublished(content, set()) and "not published" in packs.unpublished(content, set())[0]


def test_pack_with_a_bundle_passes_the_upload_check(tmp_path, monkeypatch):
    """A pack declaring bundles keeps its carried .tgz; the same pack without the declaration is refused."""
    from soarshelf.process import process
    from soarshelf.hubindex import HubIndex
    members = _fixture_pack()
    members["pk/widgets/wName-1.0.0.tgz"] = b"\x1f\x8b" + b"x" * 8
    buf = io.BytesIO(_zip(members))
    path = tmp_path / "pack.zip"
    path.write_bytes(buf.getvalue())
    hub = HubIndex(snapshot="2026-01-01", connectors={}, packs={})
    base = {"slug": "pk", "title": "A pack", "summary": "Does pack things.", "use_cases": ["utility"],
            "author": "pub"}

    plain = process(dict(base), path, "new", hub)
    assert any(r.id == "pack.installers" and r.severity is Severity.BLOCK for r in plain.detail["_results"])

    bundled = process({**base, "bundles": [{"item": "w", "version": "latest"}]}, path, "new", hub)
    assert not any(r.id == "pack.installers" for r in bundled.detail["_results"])
    names = zipfile.ZipFile(io.BytesIO(bundled.download)).namelist()
    assert "pk/widgets/wName-1.0.0.tgz" in names
