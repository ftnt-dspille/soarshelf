"""Each page's data file holds what that page shows, so one item's change stays in its own pages."""
import json
import shutil
from pathlib import Path

import yaml

from soarshelf.build import build, showcase

REPO = Path(__file__).resolve().parents[2]
PLAYBOOK = "abuseipdb-severity"
WIDGETS = ("multi-module-count", "soarshelf-updater")


def _content(tmp_path):
    content = tmp_path / "content"
    shutil.copytree(REPO / "content" / "playbooks" / PLAYBOOK, content / "playbooks" / PLAYBOOK)
    for w in WIDGETS:
        shutil.copytree(REPO / "content" / "widgets" / w, content / "widgets" / w)
    lists = content / "collections"
    lists.mkdir()
    (lists / "one.yaml").write_text(yaml.safe_dump({"title": "One", "summary": "s", "items": [PLAYBOOK, WIDGETS[0]]}))
    (lists / "two.yaml").write_text(yaml.safe_dump({"title": "Two", "summary": "s", "items": [WIDGETS[1]]}))
    return content


def _data(out):
    return {p.relative_to(out / "data").as_posix(): p.read_text() for p in (out / "data").rglob("*.json")}


def test_pages_carry_what_they_show(tmp_path):
    out = tmp_path / "out"
    assert build(_content(tmp_path), out) == 0
    data = {k: json.loads(v) for k, v in _data(out).items()}
    index = data["index.json"]
    facets = {c["name"]: {k: c[k] for k in ("name", "label", "icon")} for c in index["connectors"]}
    item = data[f"items/{PLAYBOOK}.json"]
    assert item["connectors"]
    assert item["page"]["connectors"] == [facets[n] for n in sorted(item["connectors"])]
    assert item["page"]["useCases"] == [{"id": u["id"], "label": u["label"]} for u in index["useCases"] if u["id"] in item["useCases"]]
    assert item["page"]["inCollections"] == [{"slug": "one", "title": "One"}]
    one = data["collections/one.json"]
    assert [m["slug"] for m in one["members"]] == [PLAYBOOK, WIDGETS[0]]
    assert {c["name"] for c in one["connectors"]} >= set(item["connectors"])
    assert data["use-cases.json"] == index["useCases"]


def test_a_change_to_one_item_leaves_other_pages_alone(tmp_path):
    content = _content(tmp_path)
    assert build(content, tmp_path / "a") == 0
    meta = content / "widgets" / WIDGETS[1] / "meta.yaml"
    raw = yaml.safe_load(meta.read_text())
    raw["summary"] = "A different summary for this widget."
    meta.write_text(yaml.safe_dump(raw))
    assert build(content, tmp_path / "b") == 0
    a, b = _data(tmp_path / "a"), _data(tmp_path / "b")
    changed = {k for k in a if a[k] != b[k]} - {"activity.json", "index.json", "search.json"}   # the whole catalogue; no item page embeds them
    assert changed == {f"items/{WIDGETS[1]}.json", "collections/two.json"}


def test_the_search_data_lists_what_connectors_do(tmp_path):
    connector = "manage-microsoft-sentinel-incidents-and-watchlists"
    content = _content(tmp_path)
    shutil.copytree(REPO / "content" / "connectors" / connector, content / "connectors" / connector)
    out = tmp_path / "out"
    assert build(content, out) == 0
    data = {k: json.loads(v) for k, v in _data(out).items()}
    search = data["search.json"]
    slugs = [i[0] for i in search["items"]]
    assert set(slugs) == {PLAYBOOK, connector, *WIDGETS}
    listed = {op for n, op, _, _ in search["actions"] if slugs[n] == connector}
    assert "get_incident" in listed
    assert listed == {o["operation"] for o in data[f"items/{connector}.json"]["operations"] if not o["operation"].endswith("_options")}
    assert all(len(text) <= 140 for *_, text in search["actions"])
    names = [pb["name"] for c in data[f"items/{PLAYBOOK}.json"]["collections"] for pb in c["playbooks"]]
    assert [name for n, _, name in search["playbooks"] if slugs[n] == PLAYBOOK] == names


def test_a_custom_connector_published_here_is_linked(tmp_path):
    playbook, connector = "sentinel-incident-triage-microsoft-sentinel-v2", "manage-microsoft-sentinel-incidents-and-watchlists"
    for with_it in (True, False):
        content = tmp_path / str(with_it) / "content"
        shutil.copytree(REPO / "content" / "playbooks" / playbook, content / "playbooks" / playbook)
        if with_it:
            shutil.copytree(REPO / "content" / "connectors" / connector, content / "connectors" / connector)
        out = tmp_path / str(with_it) / "out"
        assert build(content, out) == 0
        item = json.loads((out / "data" / "items" / f"{playbook}.json").read_text())
        step = next(s for s in item["setup"] if s["title"].startswith("Get the "))
        check = next(c for c in item["checks"] if c["id"] == "deps.custom-connector")
        assert "connector" not in step
        if with_it:
            assert item["page"]["onShelf"]["microsoft-sentinel-v2"]["slug"] == connector
            assert f"](/items/{connector})" in step["detail"]
            assert "elsewhere" not in check["detail"]
        else:
            assert item["page"]["onShelf"] == {}
            assert "You'll need this custom connector" in step["detail"]
            assert "elsewhere" in check["detail"]


def test_preview_pictures_and_sitemap(tmp_path):
    from PIL import Image
    content = _content(tmp_path)
    assert build(content, tmp_path / "a") == 0
    assert build(content, tmp_path / "b") == 0
    for slug in (PLAYBOOK, *WIDGETS):
        card = tmp_path / "a" / "preview" / f"{slug}.png"
        with Image.open(card) as im:
            assert im.size == (1200, 630)
        assert card.read_bytes() == (tmp_path / "b" / "preview" / f"{slug}.png").read_bytes()   # or every publish stores it again
        assert card.stat().st_size < 80_000
    text = (tmp_path / "a" / "sitemap.xml").read_text()
    assert f"<loc>https://soarshelf.pages.dev/items/{PLAYBOOK}</loc><lastmod>" in text
    assert "<loc>https://soarshelf.pages.dev/collections/one</loc>" in text


def test_the_home_page_gets_a_widget_picture(tmp_path):
    out = tmp_path / "out"
    assert build(_content(tmp_path), out) == 0
    widget = json.loads((out / "data" / "featured.json").read_text())["widget"]
    assert widget["slug"] in WIDGETS and widget["title"]
    assert 1.3 <= widget["width"] / widget["height"] <= 2.4
    assert (out / widget["path"].lstrip("/")).is_file()


def test_the_showcase_mixes_widgets_and_a_connector():
    def item(slug, kind, **more):
        return {"slug": slug, "type": kind, "title": slug, "summary": "s", "icon": "/i.png", "updated": "2026-01-01", "playbookCount": 0, **more}, {}

    wide = [{"path": f"/{n}.png", "width": 1600, "height": 1000} for n in range(4)]
    ops = [{"operation": f"get_{n}", "title": f"Get {n}"} for n in range(12)] + [{"operation": "user_options", "title": "User"}]
    cards = showcase([item("map", "widget", screenshots=wide), item("map-demo-data", "widget", screenshots=wide), item("on-tile", "widget", screenshots=wide),
                      item("flat", "widget", screenshots=[{"path": "/f.png", "width": 1400, "height": 200}] * 3), item("chart", "widget", screenshots=wide),
                      item("small", "connector", operations=ops[:3]), item("big", "connector", operations=ops)], "on-tile")
    assert [c["type"] for c in cards] == ["widget", "widget", "connector"]
    assert {c["slug"].removesuffix("-demo-data") for c in cards[:2]} == {"map", "chart"}
    assert [len(c["shots"]) for c in cards[:2]] == [3, 3]
    assert cards[2]["slug"] == "big" and len(cards[2]["actions"]) == 12
