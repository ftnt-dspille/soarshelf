#!/usr/bin/env python3
"""Generate the widget icons the site shows on cards and item pages.

Each widget gets content/widgets/<slug>/icon.svg: a rounded tile in its family's
color with one Lucide glyph (the site's own icon set, ISC) drawn in white. One
template for every widget, so the set reads as a set. FortiSOAR does not show
these; they are for the site only.

    python3 scripts/widget_icons.py            # write every icon in GLYPHS
    python3 scripts/widget_icons.py --check    # exit 1 if a widget has no entry or an icon is stale

Glyph shapes come from site/node_modules/@lucide/svelte (run `npm ci` in site/ first).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LUCIDE = ROOT / "site" / "node_modules" / "@lucide" / "svelte" / "dist" / "icons"

# Family colors: one per kind of widget, so related widgets look related.
FAMILY = {
    "assistant": ("#7c3aed", "#5b21b6"),
    "fortiguard": ("#e11d48", "#9f1239"),
    "ztpf": ("#2563eb", "#1e40af"),
    "dashboard": ("#0d9488", "#115e59"),
    "authoring": ("#475569", "#1e293b"),
}

# widget slug -> (Lucide glyph, family)
GLYPHS = {
    "action-renderer": ("mouse-pointer-click", "authoring"),
    "agentic-assistant": ("sparkles", "assistant"),
    "agentic-assistant-monitor": ("activity", "assistant"),
    "chart-widget-for-dashboards-and-record-views": ("chart-column", "dashboard"),
    "firewall-owner-dashboard": ("shield-user", "dashboard"),
    "fortiedr-command-timeline": ("square-terminal", "dashboard"),
    "fortiguard-threat-landscape": ("radar", "fortiguard"),
    "jinja-editor": ("braces", "authoring"),
    "live-global-cyber-attack-map": ("earth", "fortiguard"),
    "live-global-cyber-attack-map-demo-data": ("earth", "fortiguard"),
    "multi-module-count": ("sigma", "dashboard"),
    "soc-report": ("file-chart-column", "dashboard"),
    "soarshelf-updater": ("download", "authoring"),
    "threat-analytics-dashboard-demo-data": ("chart-pie", "fortiguard"),
    "ztpf-automation-graph": ("workflow", "ztpf"),
    "ztpf-group-timer": ("timer", "ztpf"),
    "ztpf-run-report": ("clipboard-list", "ztpf"),
    "ztpf-template-map": ("table-2", "ztpf"),
}


def glyph_nodes(name: str) -> list:
    src = (LUCIDE / f"{name}.svelte").read_text()
    m = re.search(r"__iconData = (\{.*?\});\n", src)
    if not m:
        raise SystemExit(f"{name}: no __iconData in the Lucide package")
    return json.loads(m.group(1))["node"]


def element(tag: str, attrs: dict) -> str:
    return f"<{tag} " + " ".join(f'{k}="{v}"' for k, v in attrs.items()) + "/>"


def render(slug: str) -> str:
    glyph, family = GLYPHS[slug]
    top, bottom = FAMILY[family]
    body = "".join(element(t, a) for t, a in glyph_nodes(glyph))
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient></defs>'
        '<rect width="64" height="64" rx="14" fill="url(#g)"/>'
        '<g transform="translate(14 14) scale(1.5)" fill="none" stroke="#fff" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</g></svg>\n'
    )


def main() -> int:
    check = "--check" in sys.argv[1:]
    widgets = sorted(p.parent.name for p in (ROOT / "content" / "widgets").glob("*/meta.yaml"))
    bad = [w for w in widgets if w not in GLYPHS]
    for w in bad:
        print(f"✗ {w}: no icon entry in scripts/widget_icons.py GLYPHS")
    for w in widgets:
        if w not in GLYPHS:
            continue
        dest = ROOT / "content" / "widgets" / w / "icon.svg"
        want = render(w)
        if check:
            if not dest.is_file() or dest.read_text() != want:
                bad.append(w)
                print(f"✗ {w}: icon.svg missing or stale (run scripts/widget_icons.py)")
        else:
            dest.write_text(want)
            print(f"✓ {w}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
