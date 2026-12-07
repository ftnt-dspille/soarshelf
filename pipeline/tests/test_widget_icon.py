import json
import shutil
from pathlib import Path

from soarshelf.build import build

REPO = Path(__file__).resolve().parents[2]
WIDGET = REPO / "content" / "widgets" / "multi-module-count"


def _content(tmp_path, with_icon):
    dest = tmp_path / "content" / "widgets" / WIDGET.name
    shutil.copytree(WIDGET, dest)
    if not with_icon:
        (dest / "icon.svg").unlink()
    return tmp_path / "content"


def test_widget_icon_reaches_card_and_item_page(tmp_path):
    out = tmp_path / "out"
    assert build(_content(tmp_path, True), out) == 0
    url = f"/icons/widget-{WIDGET.name}.svg"
    assert (out / "icons" / f"widget-{WIDGET.name}.svg").read_bytes() == (WIDGET / "icon.svg").read_bytes()
    assert json.loads((out / "data" / "items" / f"{WIDGET.name}.json").read_text())["icon"] == url
    rows = json.loads((out / "data" / "index.json").read_text())["items"]
    assert [s.get("icon") for s in rows if s["slug"] == WIDGET.name] == [url]


def test_widget_without_icon_builds_without_one(tmp_path):
    out = tmp_path / "out"
    assert build(_content(tmp_path, False), out) == 0
    assert json.loads((out / "data" / "items" / f"{WIDGET.name}.json").read_text()).get("icon") is None
