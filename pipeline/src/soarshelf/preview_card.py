"""The picture a chat or social app shows when someone shares an item's link (1200 x 630 PNG).

Same input, same bytes: a publish then stores a new picture only for an item whose card changed."""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from . import SITE_NAME

FONT = Path(__file__).resolve().parents[2] / "data" / "fonts" / "inter-latin-wght-normal.woff2"
W, H, PAD = 1200, 630, 80
# The site's dark theme (site/src/app.css).
BG, PANEL, FG, MUTED, ACCENT = "#111728", "#1e293b", "#e6e7ea", "#9ca3af", "#f06292"
KIND = {"playbook": "Playbook", "solution-pack": "Solution pack", "connector": "Connector", "widget": "Widget"}


@lru_cache
def _font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONT), size)
    font.set_variation_by_axes([weight])
    return font


def _lines(text: str, font: ImageFont.FreeTypeFont, width: int, most: int) -> list[str]:
    """Word-wrapped to `width`; what doesn't fit in `most` lines ends in an ellipsis."""
    out: list[str] = []
    words = text.split()
    while words and len(out) < most:
        line = words.pop(0)
        while words and font.getlength(f"{line} {words[0]}") <= width:
            line += " " + words.pop(0)
        out.append(line)
    if words:
        out[-1] += "…"
    for i, line in enumerate(out):
        while font.getlength(line) > width:
            line = line.rstrip("…")[:-1].rstrip() + "…"
        out[i] = line
    return out


def _facts(d: dict[str, Any]) -> str:
    def n(count: int, what: str) -> str:
        return f"{count:,} {what}{'' if count == 1 else 's'}"
    facts = []
    if d["type"] == "connector":
        facts.append(n(len(d.get("operations") or []), "action"))
    if d["type"] != "widget" and d.get("playbookCount"):
        facts.append(n(d["playbookCount"], "playbook"))
    return "  ·  ".join([KIND[d["type"]], *facts])


def draw(detail: dict[str, Any], icon: Path | None) -> bytes:
    im = Image.new("RGB", (W, H), BG)
    g = ImageDraw.Draw(im)
    g.rectangle((0, 0, W, 10), fill=ACCENT)
    x, y = PAD, 96
    if icon:
        try:
            with Image.open(icon) as src:
                logo = src.convert("RGBA")
            logo.thumbnail((96, 96), Image.Resampling.LANCZOS)
            g.rounded_rectangle((x, y, x + 128, y + 128), 24, fill="#ffffff")
            im.paste(logo, (x + (128 - logo.width) // 2, y + (128 - logo.height) // 2), logo)
            x += 160
        except (OSError, UnidentifiedImageError):
            pass   # a card without its logo is still a card
    g.text((x, y + 64), _facts(detail), font=_font(34, 500), fill=ACCENT, anchor="lm")
    y = 268
    title = detail.get("displayName") or detail["title"]
    big = _font(68, 700)
    for line in _lines(title, big, W - 2 * PAD, 2):
        g.text((PAD, y), line, font=big, fill=FG, anchor="lt")
        y += 82
    y += 14
    small = _font(32, 400)
    for line in _lines(detail["summary"], small, W - 2 * PAD, 2):
        g.text((PAD, y), line, font=small, fill=MUTED, anchor="lt")
        y += 46
    g.text((W - PAD, H - 40), SITE_NAME, font=_font(30, 600), fill=FG, anchor="rs")
    buf = io.BytesIO()
    im.quantize(64, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
    return buf.getvalue()
