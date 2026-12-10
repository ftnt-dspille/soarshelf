from pathlib import Path

from soarshelf.submission import _publisher_blocks, _repo_of


def _item(tmp: Path, source: str, extra: str = "") -> Path:
    d = tmp / "content" / "widgets" / "x"
    d.mkdir(parents=True)
    (d / "meta.yaml").write_text(f"title: X\nsource: {source}\n{extra}")
    return d


def test_repo_of():
    assert _repo_of("https://github.com/Owner/Repo") == "owner/repo"
    assert _repo_of("https://github.com/owner/repo.git") == "owner/repo"
    assert _repo_of("https://gitlab.com/owner/repo") == ""


def test_release_from_the_source_repo_is_allowed(tmp_path):
    item = _item(tmp_path, "https://github.com/ftnt-dspille/widget-x")
    assert _publisher_blocks({"repository": "ftnt-dspille/widget-x"}, item) == []


def test_release_from_another_repo_is_blocked(tmp_path):
    item = _item(tmp_path, "https://github.com/ftnt-dspille/widget-x")
    (b,) = _publisher_blocks({"repository": "someone/fork-of-x"}, item)
    assert b.id == "provenance.publisher"


def test_trusted_publishers_list(tmp_path):
    item = _item(tmp_path, "https://github.com/a/b", "trusted_publishers: [c/d]\n")
    assert _publisher_blocks({"repository": "C/D"}, item) == []


def test_release_cannot_create_a_new_item():
    (b,) = _publisher_blocks({"repository": "a/b"}, None)
    assert "existing item" in b.detail
