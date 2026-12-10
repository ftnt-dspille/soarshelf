"""Item maintainers: the PR author gate, the upload path's in-place update, and the ``owns`` check."""
import copy
import json

import yaml

from soarshelf.authors import changed_items, file_reader, verify
from soarshelf.maintainers import is_maintainer, pairs, problems
from soarshelf.submission import intake

PATH = ["content/playbooks/a/meta.yaml"]
FORM = {"title": "Enrich alert source IPs!", "summary": "Looks up the source IP.", "description": "x",
        "useCases": ["enrichment"], "tags": ["ip"], "version": "1.2.0", "minVersion": None, "source": None,
        "rightsConfirmed": True}


def _item(author="alice", author_id=2, maintainers=None, maintainer_ids=None, **extra):
    meta = {"author": author, "author_id": author_id, **extra}
    if maintainers is not None:
        meta["maintainers"] = maintainers
        meta["maintainer_ids"] = maintainer_ids
    return meta


def _tree(root, meta, maintainer_trust=("boss",)):
    (root / "content").mkdir(parents=True)
    ids = {"boss": 1, "alice": 2, "bob": 3, "mallory": 666}
    (root / "content" / "contributors.yaml").write_text(
        yaml.safe_dump({m: {"trust": "maintainer", "id": ids[m]} for m in maintainer_trust}))
    if meta is not None:
        d = root / "content" / "playbooks" / "a"
        d.mkdir(parents=True)
        (d / "meta.yaml").write_text(yaml.safe_dump(meta))
    return root


def _verify(tmp_path, base_meta, head_meta, who, uid):
    base = _tree(tmp_path / "base", base_meta)
    head = _tree(tmp_path / "head", head_meta)
    return verify(PATH, who, set(), base, file_reader(base), file_reader(head), pr_author_id=uid)


# --- the helpers -----------------------------------------------------------------

def test_maintainer_needs_login_and_id_to_match():
    meta = _item(maintainers=["Bob"], maintainer_ids=[3])
    assert is_maintainer(meta, "bob", 3)
    assert not is_maintainer(meta, "bob", 4)          # a re-registered login
    assert not is_maintainer(meta, "bob", None)
    assert pairs(meta) == [("Bob", 3)]


def test_malformed_maintainer_lists_are_reported():
    assert problems(_item()) is None
    assert problems(_item(maintainers=["bob"], maintainer_ids=[])) is not None
    assert problems(_item(maintainers=["bob"], maintainer_ids=["3"])) is not None
    assert problems({"maintainers": "bob", "maintainer_ids": 3}) is not None
    assert pairs(_item(maintainers=["bob"], maintainer_ids=[])) == []


# --- the PR author gate ----------------------------------------------------------

def test_maintainer_can_edit_the_item_in_place(tmp_path):
    base = _item(maintainers=["bob"], maintainer_ids=[3], title="Old")
    head = _item(maintainers=["bob"], maintainer_ids=[3], title="New")
    assert _verify(tmp_path, base, head, "bob", 3) == []


def test_maintainer_cannot_change_author_or_maintainers(tmp_path):
    base = _item(maintainers=["bob"], maintainer_ids=[3])
    errors = _verify(tmp_path / "a", base, _item(author="bob", author_id=3, maintainers=["bob"], maintainer_ids=[3]),
                     "bob", 3)
    assert any("'author'" in e for e in errors)
    errors = _verify(tmp_path / "b", base, _item(maintainers=["bob", "mallory"], maintainer_ids=[3, 666]), "bob", 3)
    assert any("'maintainers'" in e or "'maintainer_ids'" in e for e in errors)
    errors = _verify(tmp_path / "c", base, _item(maintainers=[], maintainer_ids=[]), "bob", 3)
    assert errors


def test_maintainer_cannot_publish_a_verification_record(tmp_path):
    base = _item(maintainers=["bob"], maintainer_ids=[3])
    head = {**base, "tested": [{"platform": "8.0.1", "version": "1.0.0", "result": "ran"}]}
    assert _verify(tmp_path, base, head, "bob", 3)


def test_non_maintainer_still_cannot_change_someone_elses_item(tmp_path):
    base = _item(maintainers=["bob"], maintainer_ids=[3])
    errors = _verify(tmp_path, base, base, "mallory", 666)
    assert errors and "belongs to 'alice'" in errors[0]


def test_renamed_maintainer_login_cannot_edit(tmp_path):
    base = _item(maintainers=["bob"], maintainer_ids=[3])
    assert _verify(tmp_path, base, base, "bob", 4242)


def test_maintainer_added_in_the_same_pr_grants_nothing(tmp_path):
    # Maintainers come from the base branch: a PR can't make itself a maintainer.
    base = _item()
    head = _item(maintainers=["mallory"], maintainer_ids=[666])
    assert _verify(tmp_path, base, head, "mallory", 666)


def test_maintainer_of_a_new_item_is_a_normal_change(tmp_path):
    assert _verify(tmp_path, None, _item(author="alice", author_id=2, maintainers=["bob"], maintainer_ids=[3]),
                   "alice", 2) == []


# --- the upload path -------------------------------------------------------------

def _content(tmp_path, trust):
    c = tmp_path / "content"
    (c / "playbooks").mkdir(parents=True)
    (c / "contributors.yaml").write_text(yaml.safe_dump(
        {login: {"trust": t, "id": i} for login, (t, i) in trust.items()}))
    return c


def _changed(doc):
    d = copy.deepcopy(doc)
    d["data"][0]["workflows"][0]["steps"][0]["name"] += " (edited)"
    return d


def _write(tmp_path, obj, name="upload.json"):
    p = tmp_path / name
    p.write_text(json.dumps(obj))
    return p


def test_maintainer_upload_replaces_the_item_and_keeps_its_author(tmp_path, doc, hub):
    content = _content(tmp_path, {"alice": ("contributor", 2), "bob": ("maintainer", 3)})
    first = intake(_write(tmp_path, doc), FORM, "alice", content, hub, author_id=2)
    assert first.written
    # Alice's item lists Bob as a maintainer.
    meta_path = first.written / "meta.yaml"
    meta = yaml.safe_load(meta_path.read_text())
    meta.update(maintainers=["bob"], maintainer_ids=[3])
    meta_path.write_text(yaml.safe_dump(meta, sort_keys=False))

    res = intake(_write(tmp_path, _changed(doc), "v2.json"), {**FORM, "version": "1.3.0"}, "bob", content, hub,
                 author_id=3)
    assert res.decision == "publish" and res.update and res.slug == first.slug
    out = yaml.safe_load((res.written / "meta.yaml").read_text())
    assert out["author"] == "alice" and out["author_id"] == 2
    assert out["maintainers"] == ["bob"] and out["maintainer_ids"] == [3]
    assert out["version"] == "1.3.0"
    assert [p.name for p in (content / "playbooks").iterdir()] == [first.slug]


def test_maintainer_upload_is_reviewed_by_the_uploaders_own_tier(tmp_path, doc, hub):
    content = _content(tmp_path, {"alice": ("maintainer", 2), "bob": ("new", 3)})
    first = intake(_write(tmp_path, doc), FORM, "alice", content, hub, author_id=2)
    meta_path = first.written / "meta.yaml"
    meta = yaml.safe_load(meta_path.read_text())
    meta.update(maintainers=["bob"], maintainer_ids=[3])
    meta_path.write_text(yaml.safe_dump(meta, sort_keys=False))
    res = intake(_write(tmp_path, _changed(doc), "v2.json"), {**FORM, "version": "1.3.0"}, "bob", content, hub,
                 author_id=3)
    assert res.update and res.decision == "review"


def test_maintainer_upload_with_wrong_id_is_a_duplicate(tmp_path, doc, hub):
    content = _content(tmp_path, {"alice": ("contributor", 2)})
    first = intake(_write(tmp_path, doc), FORM, "alice", content, hub, author_id=2)
    meta_path = first.written / "meta.yaml"
    meta = yaml.safe_load(meta_path.read_text())
    meta.update(maintainers=["bob"], maintainer_ids=[3])
    meta_path.write_text(yaml.safe_dump(meta, sort_keys=False))
    res = intake(_write(tmp_path, _changed(doc), "v2.json"), {**FORM, "version": "1.3.0"}, "bob", content, hub,
                 author_id=99)
    assert res.decision == "reject" and not res.update
    assert any(c["id"] == "provenance.duplicate-item" for c in res.checks)


def test_owns_accepts_maintainers_only_with_their_id(tmp_path):
    from soarshelf.cli import main
    item = tmp_path / "x"
    item.mkdir()
    (item / "meta.yaml").write_text("author: alice\nauthor_id: 2\nmaintainers: [bob]\nmaintainer_ids: [3]\n")
    assert main(["owns", "--item", str(item), "--login", "bob", "--id", "3"]) == 0
    assert main(["owns", "--item", str(item), "--login", "bob", "--id", "4"]) == 1
    assert main(["owns", "--item", str(item), "--login", "alice", "--id", "2"]) == 0
    assert main(["owns", "--item", str(item), "--login", "mallory", "--id", "666"]) == 1


def test_changed_items_unchanged_by_maintainers():
    assert changed_items(PATH)[0] == {"content/playbooks/a"}
