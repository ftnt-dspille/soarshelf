import json
from pathlib import Path

from soarshelf import drift


def _meta(root: Path, kind: str, slug: str, body: str, pkg: str) -> None:
    d = root / kind / slug
    (d / "package" / pkg).mkdir(parents=True)
    (d / "meta.yaml").write_text(body)


def test_states(tmp_path, monkeypatch):
    _meta(tmp_path, "connectors", "a", "version: 1.0.0\nsource: https://github.com/ftnt-dspille/connector-a\n", "a")
    _meta(tmp_path, "connectors", "b", "version: 2.0.0\n", "b-v2")
    _meta(tmp_path, "widgets", "w", "version: 1.0.1\n", "myWidget-1.0.1")
    _meta(tmp_path, "connectors", "c", "version: 1.0.0\n", "gone")
    monkeypatch.setattr(drift, "_manifest", lambda: {"myWidget": "widget-my"})
    seen = {}

    def fake_gh(query):
        seen["q"] = query
        info = lambda v: {"f0": {"text": json.dumps({"version": v})}, "f1": None, "refs": {"nodes": [{"name": "v0.9"}]}}
        # items sort as connectors a, b, c then widget w; alias r<item>_<candidate>
        data = {"r0_0": info("1.0.1"), "r1_2": info("2.0.0"), "r3_0": info("1.0.0")}
        return data

    monkeypatch.setattr(drift, "_gh", fake_gh)
    rows = {r["item"]: r for r in drift.check(tmp_path)}
    assert rows["a"]["state"] == "behind" and rows["a"]["latest"] == "1.0.1"
    assert rows["b"]["state"] == "ok" and rows["b"]["source"] == "ftnt-dspille/b"
    assert rows["w"]["state"] == "ahead" and rows["w"]["tag"] == "0.9"
    assert rows["c"]["state"] == "no-source"
    assert seen["q"].count("repository(") >= 4


def test_version_compare():
    assert drift._vt("v1.10.0") > drift._vt("1.9.9")
    assert drift._vt("release-1.1.0") == (1, 1, 0)
    assert drift._vt("main") == ()
