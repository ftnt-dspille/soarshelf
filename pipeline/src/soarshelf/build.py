"""Build the site's data from ``content/``.

Layout::

    content/
      contributors.yaml            # github handle -> trust tier
      playbooks/<slug>/meta.yaml + one .json payload (+ playbook.yaml, a generated review view)
      solution-packs/<slug>/meta.yaml + one .zip payload (+ playbooks/*.yaml, generated review views)
      connectors/<slug>/meta.yaml + info.json, or + package/<folder>/... (the source, rebuilt into the .tgz)
      collections/<slug>.yaml      # a curated, ordered list of items

Content on the main branch has been approved (merged), so the build publishes
everything that has no blocking finding, and fails if anything does.
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from . import PAGES_URL, SITE_NAME, SITE_URL, config, maintainers, refs
from .grade import quality_for_item
from .hubindex import ICON_DIR, LOCAL_ICON_DIR, HubIndex, hub_index
from .process import Processed, process

TYPE_DIRS = {"playbooks": "playbook", "solution-packs": "solution-pack", "connectors": "connector", "widgets": "widget"}
SUMMARY_KEYS = ("slug", "type", "title", "displayName", "summary", "useCases", "tags", "connectors", "triggers",
                "playbookCount", "stepCount", "hubStatus", "hasCode", "author", "version",
                "minVersion", "published", "updated", "lastChange", "tested", "enhanced")
ACTIVITY_MAX = 300
FEED_MAX = 50


TIERS = ("new", "contributor", "trusted", "maintainer")


def _hand_icon(name: str, icon_dir: Path, icons: dict[str, str]) -> bool:
    """Serve a hand-sourced icon for a connector, if the maintainers placed one.

    ``pipeline/data/icons-local/`` holds icons curated by hand for connectors the
    automation can't cover: built-ins with no package (code-runner) and community
    packages whose icon is a placeholder. Hand beats everything else - the hub
    fetch never touches the directory, and the file deliberately outlives a
    later hub icon, so what the site shows stays a reviewed decision.
    """
    src = LOCAL_ICON_DIR / f"{name}.png"
    if not src.is_file():
        return False
    shutil.copyfile(src, icon_dir / f"{name}.png")
    icons[name] = f"/icons/{name}.png"
    return True


def _blank_icon(path: Path) -> bool:
    """A package logo that is (almost) one flat colour says nothing: the site shows none instead of a dark square."""
    from PIL import Image, ImageStat

    if not path.is_file():
        return False
    with Image.open(path) as im:
        logo = im.convert("RGBA")
    paper = Image.new("RGBA", logo.size, "white")
    paper.alpha_composite(logo)
    return ImageStat.Stat(paper.convert("L")).stddev[0] < 18


def load_trust(content: Path) -> dict[str, tuple[str, int | None]]:
    """login -> (tier, numeric GitHub id) from contributors.yaml."""
    f = content / "contributors.yaml"
    data = yaml.safe_load(f.read_text()) if f.exists() else {}
    out: dict[str, tuple[str, int | None]] = {}
    for k, v in (data or {}).items():
        if isinstance(v, dict) and v.get("trust") in TIERS:
            uid = v.get("id")
            out[str(k).lower()] = (str(v["trust"]), uid if isinstance(uid, int) and not isinstance(uid, bool) else None)
        elif v in TIERS:
            out[str(k).lower()] = (str(v), None)
    return out


def tier_for(table: dict[str, tuple[str, int | None]], login: str, uid: int | None = None) -> str:
    """A tier only counts for the account it was granted to. Logins can be
    renamed and re-registered, so an entry without an id, a caller without
    one, or a mismatch is 'new'. Items carry ``author_id`` for this."""
    tier, want = table.get(login.lower(), ("new", None))
    if want is None or uid is None or uid != want:
        return "new"
    return tier


def item_dirs(content: Path) -> list[tuple[str, Path]]:
    out = []
    for d, kind in TYPE_DIRS.items():
        for item in sorted((content / d).glob("*/meta.yaml")):
            out.append((kind, item.parent))
    return out


def payload_of(item: Path) -> Path:
    """The item's one payload file, or its ``package/`` folder (connector/widget source)."""
    if (item / "package").is_dir():
        return item / "package"
    files = [p for p in item.iterdir() if p.is_file() and p.name not in ("meta.yaml", "playbook.yaml") and not p.name.startswith(".")]
    if len(files) != 1:
        raise SystemExit(f"{item}: expected exactly one payload file next to meta.yaml, found {len(files)}")
    return files[0]


def process_item(item: Path, trust_map: dict[str, tuple[str, int | None]], hub: HubIndex,
                 registry: dict[str, Any] | None = None) -> Processed:
    meta = yaml.safe_load((item / "meta.yaml").read_text()) or {}
    meta["slug"] = item.name
    uid = meta.get("author_id")
    trust = tier_for(trust_map, str(meta.get("author", "")), uid if isinstance(uid, int) else None)
    res = process(meta, payload_of(item), trust, hub, registry)
    if res.review_files is not None:
        source = item / "bundle-source"
        actual = {p.relative_to(source).as_posix(): p.read_bytes() for p in source.rglob("*")
                  if p.is_file() and not p.is_symlink()} if source.is_dir() else {}
        if actual != res.review_files or any(p.is_symlink() for p in source.rglob("*")):
            raise SystemExit(f"{item}: widget bundle source does not match its installers")
    # Who else may update this item, with their own tier: shown on the item page.
    res.detail["maintainers"] = [{"github": login, "trust": tier_for(trust_map, login, mid)}
                                 for login, mid in maintainers.pairs(meta)]
    return res


FEATURED_MAX = 6


def _interest(pb: dict[str, Any]) -> float:
    """How good a playbook looks as a front-page graph: varied step types and
    real branching, big enough to be interesting, small enough to read."""
    nodes, edges = pb["nodes"], pb["edges"]
    if not 4 <= len(nodes) <= 18:
        return 0.0
    out_degree: dict[str, int] = {}
    for e in edges:
        out_degree[e["source"]] = out_degree.get(e["source"], 0) + 1
    families = {n["family"] for n in nodes}
    branches = sum(1 for d in out_degree.values() if d > 1)
    return (3 * len(families) + 2 * branches + 0.5 * min(len(nodes), 12)
            + (2 if "connector" in families else 0) + (1 if any(e["label"] for e in edges) else 0))


def featured(details: list[tuple[dict[str, Any], dict[str, Any]]], hub: HubIndex, icons: dict[str, str] | None = None,
             labels: dict[str, str] | None = None) -> dict[str, Any]:
    """Pick the best playbook of each item, then the best items. ``meta.featured: true`` wins."""
    picks = []
    for detail, meta in details:
        # Templates have placeholder step names; only show one if it's pinned.
        if "template" in detail["tags"] and not meta.get("featured"):
            continue
        best = None
        for ci, coll in enumerate(detail["collections"]):
            for pi, pb in enumerate(coll["playbooks"]):
                score = _interest(pb)
                if score and (best is None or score > best[0]):
                    best = (score, ci, pi, coll, pb)
        if not best:
            continue
        score, ci, pi, coll, pb = best
        # Prefer what we've seen run on a live box.
        bonus = {"ran": 20, "imported": 5}.get((detail.get("tested") or {}).get("result"), 0)
        picks.append((score + bonus + (100 if meta.get("featured") else 0), {
            "slug": detail["slug"], "title": detail["title"], "summary": detail["summary"],
            "type": detail["type"], "useCases": detail["useCases"], "connectors": detail["connectors"],
            "hubStatus": detail["hubStatus"], "key": f"{ci}:{pi}", "collection": coll["name"],
            "playbook": {
                "name": pb["name"], "description": pb["description"], "trigger": pb["trigger"],
                # The front page only draws the graph; arguments stay on the item page.
                "nodes": [{k: v for k, v in n.items() if k != "args"} for n in pb["nodes"]],
                "edges": pb["edges"],
            },
        }))
    picks.sort(key=lambda p: -p[0])
    chosen = [p for _, p in picks[:FEATURED_MAX]]
    names = {n["connector"] for f in chosen for n in f["playbook"]["nodes"] if n.get("connector")}
    names |= {c for f in chosen for c in f["connectors"]}
    # One widget picture for the home page: wide enough for its tile, the most recently changed first.
    shots = [(bool(meta.get("featured")), detail["updated"], detail["slug"], detail["title"], s) for detail, meta in details
             if detail["type"] == "widget" for s in (detail.get("screenshots") or [])[:1] if 1.3 <= s["width"] / s["height"] <= 2.4]
    widget = max(shots, key=lambda s: s[:3], default=None)
    return {"items": chosen, "showcase": showcase(details, widget and widget[2]),
            "widget": {"slug": widget[2], "title": widget[3], **{k: widget[4][k] for k in ("path", "width", "height")}} if widget else None,
            "connectorLabels": {c: (hub.connectors.get(c) or {}).get("label") or (labels or {}).get(c) or c for c in sorted(names)},
            "connectorIcons": {c: (icons or {})[c] for c in sorted(names) if c in (icons or {})}}


def showcase(details: list[tuple[dict[str, Any], dict[str, Any]]], taken: str | None) -> list[dict[str, Any]]:
    """Two widgets with their pictures and one connector with its actions, shown between the home page's graphs.
    ``taken`` is the widget the page already shows on its tile."""
    def card(d: dict[str, Any], **more: Any) -> dict[str, Any]:
        return {"type": d["type"], "slug": d["slug"], "title": d.get("displayName") or d["title"], "summary": d["summary"], "icon": d.get("icon"), **more}

    # Widgets of one product share the first word of their slug (ztpf-run-report, ztpf-template-map): show one of them.
    seen, widgets = {(taken or "").split("-")[0]}, []
    for d, meta in sorted(details, key=lambda p: (bool(p[1].get("featured")), p[0]["updated"], p[0]["slug"]), reverse=True):
        shots = [{k: s[k] for k in ("path", "width", "height")} for s in d.get("screenshots") or [] if 1.3 <= s["width"] / s["height"] <= 2.4]
        if d["type"] != "widget" or d["slug"].split("-")[0] in seen or len(shots) < 3 or shots[0]["path"] != d["screenshots"][0]["path"]:
            continue
        seen.add(d["slug"].split("-")[0])
        widgets.append(card(d, shots=shots[:3]))

    def worth(d: dict[str, Any]) -> tuple[int, str]:
        ran = 20 if (d.get("tested") or {}).get("result") == "ran" else 0
        return ran + min(len(searchable_actions(d)), 30) + 2 * min(d["playbookCount"], 15), d["slug"]
    connectors = [d for d, _ in details if d["type"] == "connector" and d.get("icon") and 12 <= len(searchable_actions(d)) <= 60]
    best = max(connectors, key=worth, default=None)
    actions = [{"operation": o["operation"], "title": o.get("title")} for o in searchable_actions(best)] if best else []
    return [*widgets[:2], *([card(best, actions=actions)] if best else [])]


COLLECTION_ITEMS_MAX = 40


def curated(content: Path, published: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """``content/collections/*.yaml``: hand-picked, ordered lists of published items.

    Returns the collections and a list of problems. An item that isn't published is a
    problem, so a renamed or removed item can't leave a silent gap in a list."""
    out, errors = [], []
    for f in sorted((content / "collections").glob("*.yaml")):
        slug = f.stem
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", slug):
            errors.append(f"collections/{f.name}: file name must be a slug ([a-z0-9-])")
            continue
        raw = yaml.safe_load(f.read_text()) or {}
        if not raw.get("title") or not raw.get("summary"):
            errors.append(f"collections/{f.name}: needs title and summary")
            continue
        items, seen = [], set()
        for e in raw.get("items") or []:
            e = {"slug": e} if isinstance(e, str) else e if isinstance(e, dict) else {}
            s = str(e.get("slug") or "")
            if s not in published:
                errors.append(f"collections/{f.name}: {s or e!r} is not a published item")
            elif s not in seen:
                seen.add(s)
                items.append({"slug": s, "note": str(e.get("note") or "")[:300]})
        if not items:
            errors.append(f"collections/{f.name}: no items")
            continue
        out.append({
            "slug": slug,
            "title": str(raw["title"])[:80],
            "summary": str(raw["summary"])[:200],
            "description": str(raw.get("description") or "")[:4000],
            "featured": bool(raw.get("featured")),
            "order": int(raw["order"]) if isinstance(raw.get("order"), int) else 100,
            "items": items[:COLLECTION_ITEMS_MAX],
        })
    out.sort(key=lambda c: (not c["featured"], c["order"], c["title"].lower()))
    return out, errors


def _dump(path: Path, data: Any) -> None:
    """Compact: the site embeds these files in its pages."""
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))


# Operations that only fill another operation's dropdown: nobody looks for them, and they'd crowd the search.
_DROPDOWN_HELPER = re.compile(r"_options$")
SEARCH_TEXT_MAX = 140


def searchable_actions(detail: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for o in detail.get("operations") or [] if not _DROPDOWN_HELPER.search(o["operation"])]


def search_data(details: list[dict[str, Any]], connectors: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """What the search on every page looks through: each connector's actions, the playbooks and the items.

    Rows are arrays that name their item by position, because the browser downloads this file when someone searches."""
    def short(text: str | None) -> str:
        text = " ".join((text or "").split())
        return text if len(text) <= SEARCH_TEXT_MAX else text[:SEARCH_TEXT_MAX - 1].rstrip() + "…"

    items, actions, playbooks = [], [], []
    for n, d in enumerate(sorted(details, key=lambda d: d["slug"])):
        own = connectors.get(d["connectors"][0], {}).get("icon") if d["type"] == "connector" and d["connectors"] else d.get("icon")
        items.append([d["slug"], d["type"], d.get("displayName") or d["title"], short(d["summary"]), own])
        actions += [[n, o["operation"], o.get("title") or o["operation"], short(o.get("description"))]
                    for o in searchable_actions(d)]
        playbooks += [[n, f"{ci}:{pi}", pb["name"]] for ci, c in enumerate(d.get("collections") or [])
                      for pi, pb in enumerate(c["playbooks"])]
    return {"items": items, "actions": actions, "playbooks": playbooks}


def shelf_connectors(details: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Connector machine name -> the published item that provides it. A connector item lists its own name first."""
    return {d["connectors"][0]: {"slug": d["slug"], "title": d.get("displayName") or d["title"]}
            for d in details if d["type"] == "connector" and d["connectors"]}


def link_shelf(detail: dict[str, Any], shelf: dict[str, dict[str, str]]) -> dict[str, Any]:
    """The item with its setup steps and check pointing at the custom connectors that are published here.

    An item is processed alone, so its steps can only say "not on the Content Hub"; the whole catalogue is known here."""
    setup = []
    for step in detail["setup"]:
        step = dict(step)
        hit = shelf.get(step.pop("connector", ""))
        if hit:
            step["detail"] = step["detail"].replace(
                "**Not on the Content Hub.** You'll need this custom connector",
                f"Download [{hit['title']}](/items/{hit['slug']}) from this site and install it. "
                "It isn't on the Content Hub")
        setup.append(step)
    missing = [c["name"] for c in detail["dependencies"]["connectors"] if c["hub"] == "missing"]
    checks = detail["checks"]
    if missing and all(n in shelf for n in missing):
        checks = [{**c, "detail": ", ".join(missing) + ". Published on this site."}
                  if c["id"] == "deps.custom-connector" else c for c in checks]
    return {**detail, "setup": setup, "checks": checks}


def item_page(detail: dict[str, Any], connectors: dict[str, dict[str, Any]],
              collections: list[dict[str, Any]], shelf: dict[str, dict[str, str]]) -> dict[str, Any]:
    """What an item's page shows from the rest of the catalogue, so it needn't load (and embed) the whole index.

    A page embeds every file it loads: with the index in it, a change to one item changed every page."""
    names = set(detail["connectors"]) | {
        n["connector"] for c in detail.get("collections") or [] for pb in c["playbooks"] for n in pb["nodes"]
        if n.get("connector")}
    return {
        "connectors": _facets(names, connectors),
        "useCases": [{"id": i, "label": l} for i, l, _, _ in config.USE_CASES if i in detail["useCases"]],
        "inCollections": [{"slug": c["slug"], "title": c["title"]} for c in collections
                          if any(e["slug"] == detail["slug"] for e in c["items"])],
        # Connectors the Content Hub lacks that this site has: name -> item.
        "onShelf": {c["name"]: shelf[c["name"]] for c in detail["dependencies"]["connectors"]
                    if c["hub"] == "missing" and c["name"] in shelf},
    }


def collection_page(c: dict[str, Any], summaries: dict[str, dict[str, Any]],
                    connectors: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """One collection with the cards of its items (data/collections/<slug>.json)."""
    # Cards show neither the playbook names (browse search) nor the gap count (browse's Needs-work filter).
    members = [{k: v for k, v in summaries[e["slug"]].items() if k not in ("playbooks", "gapCount")} for e in c["items"]]
    return {**c, "members": members, "connectors": _facets({n for m in members for n in m["connectors"]}, connectors)}


def _facets(names: set[str], connectors: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: connectors[n][k] for k in ("name", "label", "icon")} for n in sorted(names) if n in connectors]


def activity(details: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every addition and update across the catalog, newest first.

    An item's changelog is newest first and its last entry is the first release, so
    that one becomes "added" and the rest become "updated". Items without a changelog
    have one "added" event on their publish date."""
    events: list[dict[str, Any]] = []
    for d in details:
        base = {"slug": d["slug"], "type": d["type"], "title": d["displayName"] or d["title"]}
        log = d.get("changelog") or []
        first = log[-1]["version"] if log else d["version"]
        events.append({**base, "kind": "added", "date": d["published"], "version": first, "notes": ""})
        for e in log[:-1]:
            events.append({**base, "kind": "updated", "date": e["date"] or d["updated"],
                           "version": e["version"], "notes": e["notes"]})
    # Same day: updates above additions, then by title, so the order is stable.
    events.sort(key=lambda e: (e["kind"] != "updated", e["title"].lower()))
    events.sort(key=lambda e: e["date"], reverse=True)
    return events[:ACTIVITY_MAX]


def atom_feed(events: list[dict[str, Any]], generated: str) -> str:
    """The activity log as an Atom feed, for feed readers."""
    from xml.sax.saxutils import escape

    base = SITE_URL.rstrip("/")
    entries = []
    for e in events:
        what = "Added" if e["kind"] == "added" else f"Updated to v{e['version']}"
        url = f"{base}/items/{e['slug']}"
        body = e["notes"] or f"{what}."
        entries.append(
            "  <entry>\n"
            f"    <id>{escape(url)}#{e['kind']}-{escape(e['version'])}</id>\n"
            f"    <title>{escape(e['title'])}: {escape(what)}</title>\n"
            f"    <link href=\"{escape(url)}\"/>\n"
            f"    <updated>{escape(e['date'])}T00:00:00Z</updated>\n"
            f"    <summary>{escape(body)}</summary>\n"
            "  </entry>")
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<feed xmlns="http://www.w3.org/2005/Atom">\n'
            f"  <title>{escape(SITE_NAME)}: new and updated</title>\n"
            f"  <id>{escape(base)}/changes</id>\n"
            f"  <link href=\"{escape(base)}/changes\"/>\n"
            f"  <link rel=\"self\" href=\"{escape(base)}/feed.xml\"/>\n"
            f"  <updated>{escape(generated)}</updated>\n"
            + "\n".join(entries) + "\n</feed>\n")


def sitemap(details: list[dict[str, Any]], collections: list[dict[str, Any]]) -> str:
    """Every public page, for search engines. An item's date is its last version's."""
    rows = [(p, None) for p in ("", "browse", "collections", "changes", "guide", "about")]
    rows += [(f"collections/{c['slug']}", None) for c in collections]
    rows += [(f"items/{d['slug']}", d["updated"]) for d in sorted(details, key=lambda d: d["slug"])]
    return ('<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{PAGES_URL}/{p}</loc>{f'<lastmod>{day}</lastmod>' if day else ''}</url>\n" for p, day in rows)
            + "</urlset>\n")


ALIAS_BEGIN = "# BEGIN item aliases (generated from meta.yaml aliases by soarshelf build)"
ALIAS_END = "# END item aliases"
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")


def alias_rules(published: list[tuple[dict[str, Any], dict[str, Any]]]) -> tuple[list[str], list[str]]:
    """Redirects for items renamed in place: ``aliases:`` in meta.yaml names the old slugs.

    The item page and its download folder move with the item, so both get a 301 to the new slug.
    Returns the Cloudflare Pages ``_redirects`` lines and any problems (bad or clashing aliases).
    """
    slugs = {d["slug"] for d, _ in published}
    owner: dict[str, str] = {}
    rules, problems = [], []
    for detail, meta in published:
        for old in meta.get("aliases") or []:
            old = str(old)
            if not _SLUG.fullmatch(old):
                problems.append(f"{detail['slug']}: alias {old!r} is not a slug")
            elif old in slugs or old in owner:
                problems.append(f"{detail['slug']}: alias {old!r} is already an item or another alias")
            else:
                owner[old] = detail["slug"]
                rules += [f"/items/{old}  /items/{detail['slug']}  301",
                          f"/downloads/{old}/*  /downloads/{detail['slug']}/:splat  301"]
    return rules, problems


def write_redirects(out: Path, rules: list[str]) -> None:
    """Put the alias rules in ``out/_redirects`` between markers, keeping the hand-written lines.

    The site's own ``static/_redirects`` is the output folder in CI, so only the marked block is replaced.
    """
    f = out / "_redirects"
    base = f.read_text() if f.exists() else ""
    base = re.sub(re.escape(ALIAS_BEGIN) + r".*?" + re.escape(ALIAS_END) + r"\n?", "", base, flags=re.S).rstrip("\n")
    block = ""
    if rules:
        block = "\n\n" + ALIAS_BEGIN + "\n" + "\n".join(rules) + "\n" + ALIAS_END + "\n"
    else:
        base += "\n"
    f.write_text((base + block) if base else block.lstrip("\n"))


def build(content: Path, out: Path) -> int:
    if not content.is_dir():
        print(f"✗ content folder not found: {content}")
        return 1
    hub = hub_index()
    trust_map = load_trust(content)
    data_dir, dl_dir, icon_dir = out / "data", out / "downloads", out / "icons"
    for d in (data_dir, dl_dir, icon_dir):
        if d.exists():
            shutil.rmtree(d)
    (data_dir / "items").mkdir(parents=True)
    (data_dir / "meta").mkdir()
    icon_dir.mkdir()

    summaries: list[dict[str, Any]] = []
    icons: dict[str, str] = {}      # connector machine name -> icon URL: its package, or its hub listing
    labels: dict[str, str] = {}     # connector machine name -> its own label, for connectors not on the hub
    published: list[tuple[dict[str, Any], dict[str, Any]]] = []
    # Which playbooks the whole tree ships, so a reference step in one item can
    # resolve to a playbook another item carries and pull its dependencies in.
    registry = refs.scan(content)
    failures = 0
    for kind, item in item_dirs(content):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", item.name):
            failures += 1
            print(f"✗ {item.relative_to(content)}: folder name must be a slug ([a-z0-9-])")
            continue
        res = process_item(item, trust_map, hub, registry)
        if res.decision == "reject":
            failures += 1
            print(f"✗ {item.relative_to(content)}")
            for r in res.reasons:
                print(f"    {r}")
            continue
        if res.detail["type"] != kind:
            failures += 1
            print(f"✗ {item.relative_to(content)}: payload is a {res.detail['type']}, folder says {kind}")
            continue
        detail = {k: v for k, v in res.detail.items() if not k.startswith("_")}
        # The grade report's gaps ride the same channel as the checks (connectors only):
        # the grader computes them here, so the site never parses the report itself.
        if detail["type"] == "connector" and (quality := quality_for_item(item)) is not None:
            detail["quality"] = quality
        # A widget's own icon (content/widgets/<slug>/icon.svg, made by
        # scripts/widget_icons.py) sits where a connector card shows its logo.
        if detail["type"] == "widget" and (item / "icon.svg").is_file():
            shutil.copyfile(item / "icon.svg", icon_dir / f"widget-{item.name}.svg")
            detail["icon"] = f"/icons/widget-{item.name}.svg"
        # The listing as its owner wrote it: release workflows and `soarshelf submit --item` start an update from it.
        (data_dir / "meta" / f"{item.name}.yaml").write_bytes((item / "meta.yaml").read_bytes())
        (dl_dir / item.name).mkdir(parents=True)
        base = (dl_dir / item.name).resolve()

        def inside(rel: str) -> Path:
            dest = (base / rel).resolve()
            if not dest.is_relative_to(base):
                raise SystemExit(f"{item}: refusing to write outside its download folder: {rel}")
            return dest

        if res.detail.get("download"):
            inside(res.filename).write_bytes(res.download)
        for rel, raw in (res.assets or {}).items():
            dest = inside(rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
        if detail["type"] == "connector" and res.detail.get("_name"):
            name = res.detail["_name"]
            # Hand-sourced icon first: a community package icon can be a
            # placeholder (a solid square), which reads as "missing" on the site.
            if _hand_icon(name, icon_dir, icons):
                detail["icon"] = icons[name]
            elif detail.get("icon") and _blank_icon(out / detail["icon"].lstrip("/")):
                detail["icon"] = None
            elif detail.get("icon"):
                icons[name] = detail["icon"]
        if detail["type"] == "connector" and detail.get("displayName") and res.detail.get("_name"):
            labels[res.detail["_name"]] = detail["displayName"]
        summary = {k: detail[k] for k in SUMMARY_KEYS}
        if detail["type"] == "widget" and detail.get("icon"):
            summary["icon"] = detail["icon"]
        # Browse cards need a badge, not the whole panel: an enhanced fork's
        # summary carries the locator and the size of the delta, nothing else.
        if isinstance(summary.get("enhanced"), dict) and summary["enhanced"]:
            e = summary["enhanced"]
            summary["enhanced"] = {"connector": e["connector"], "label": e["label"],
                                   "hubVersion": e["hubVersion"], "addedCount": len(e["added"])}
        # Playbook names per collection, so browse search finds an item by any playbook
        # inside it and can link to that playbook (#playbooks/<collection>:<playbook>).
        summary["playbooks"] = [[pb["name"] for pb in c["playbooks"]] for c in detail.get("collections") or []]
        # Browse cards need only the count, not the gap list itself (connectors only).
        if detail["type"] == "connector":
            summary["gapCount"] = len((detail.get("quality") or {}).get("gaps") or [])
        summaries.append(summary)
        published.append((detail, yaml.safe_load((item / "meta.yaml").read_text()) or {}))
        print(f"✓ {item.relative_to(content)}")

    summaries.sort(key=lambda s: s["published"], reverse=True)
    used: dict[str, int] = {}
    for s in summaries:
        for c in s["connectors"]:
            used[c] = used.get(c, 0) + 1
    # Connector icons: a community connector's own package icon wins over the
    # hub fetch, and a hand-sourced icon (pipeline/data/icons-local) wins over
    # both. The rest of the site picks them up through `icons`.
    for n in sorted(used):
        if n in icons:
            continue
        if _hand_icon(n, icon_dir, icons):
            continue
        src = ICON_DIR / f"{n}.png"
        if src.is_file():
            shutil.copyfile(src, icon_dir / f"{n}.png")
            icons[n] = f"/icons/{n}.png"
    index = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "hubSnapshot": hub.snapshot,
        "counts": {t: sum(1 for s in summaries if s["type"] == t) for t in TYPE_DIRS.values()},
        "actions": sum(len(searchable_actions(d)) for d, _ in published),
        "useCases": [{"id": i, "label": l, "description": d, "icon": ic} for i, l, d, ic in config.USE_CASES],
        "connectors": sorted(
            ({"name": n, "label": (hub.connectors.get(n) or {}).get("label") or labels.get(n) or n,
              "category": (hub.connectors.get(n) or {}).get("category"),
              "onHub": n in hub.connectors, "count": c, "icon": icons.get(n)} for n, c in used.items()),
            key=lambda f: (-f["count"], f["label"].lower())),
        "items": summaries,
    }
    _dump(data_dir / "index.json", index)
    _dump(data_dir / "use-cases.json", index["useCases"])
    events = activity([d for d, _ in published])
    (data_dir / "activity.json").write_text(json.dumps(
        {"generated": index["generated"], "events": events}, indent=1, ensure_ascii=False))
    (out / "feed.xml").write_text(atom_feed(events[:FEED_MAX], index["generated"]))
    (data_dir / "featured.json").write_text(json.dumps(featured(published, hub, icons, labels), indent=1, ensure_ascii=False))
    lists, problems = curated(content, {d["slug"]: d for d, _ in published})
    redirects, alias_problems = alias_rules(published)
    problems += alias_problems
    from . import packs, preview_card
    problems += packs.unpublished(content, {d["slug"] for d, _ in published})
    write_redirects(out, redirects)
    for msg in problems:
        failures += 1
        print(f"✗ {msg}")
    _dump(data_dir / "collections.json", {"collections": lists})
    facets = {c["name"]: c for c in index["connectors"]}
    details = [d for d, _ in published]
    _dump(data_dir / "search.json", search_data(details, facets))
    (out / "sitemap.xml").write_text(sitemap(details, lists))
    shutil.rmtree(out / "preview", ignore_errors=True)
    (out / "preview").mkdir()
    for d in details:
        own = facets.get(d["connectors"][0], {}).get("icon") if d["type"] == "connector" and d["connectors"] else d.get("icon")
        logo = out / own.lstrip("/") if own else None
        (out / "preview" / f"{d['slug']}.png").write_bytes(preview_card.draw(d, logo))
    shelf = shelf_connectors(details)
    for detail, _ in published:
        _dump(data_dir / "items" / f"{detail['slug']}.json",
              {**link_shelf(detail, shelf), "page": item_page(detail, facets, lists, shelf)})
    (data_dir / "collections").mkdir()
    by_slug = {s["slug"]: s for s in summaries}
    for c in lists:
        _dump(data_dir / "collections" / f"{c['slug']}.json", collection_page(c, by_slug, facets))
    print(f"\n{len(summaries)} published, {failures} failed → {out}")
    return 1 if failures else 0
