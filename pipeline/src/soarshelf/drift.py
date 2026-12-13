"""Find shelf items that are behind their source repository.

One GitHub GraphQL request per 40 items (normally a single request for the whole
shelf). For each connector or widget it reads the source repo's info.json
on the default branch (widgets are found through the devkit's widgets.manifest) and
compares it with the version in meta.yaml. The repo's info.json on the default
branch is the truth; the newest tag is shown next to it.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml

OWNER = "ftnt-dspille"
DEVKIT = "fsr-widget-devkit"
_VER = re.compile(r"v?(\d+(?:\.\d+)*)$")


@dataclass
class Item:
    kind: str
    slug: str
    version: str
    repos: list[str]          # candidate repo names, first hit wins
    widget: str = ""          # package folder name (version stripped)


def _vt(v: str) -> tuple[int, ...]:
    m = _VER.search(v or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def _manifest() -> dict[str, str]:
    """devkit widgets.manifest: widget folder name -> repo name."""
    p = subprocess.run(["gh", "api", f"repos/{OWNER}/{DEVKIT}/contents/widgets.manifest",
                        "-H", "Accept: application/vnd.github.raw"], check=False, capture_output=True, text=True)
    out = {}
    for line in p.stdout.splitlines():
        f = line.split()
        if len(f) >= 2 and not f[0].startswith("#"):
            m = re.search(rf"github\.com[/:]{OWNER}/([^/]+?)(\.git)?$", f[1])
            if m:
                out[f[0]] = m.group(1)
    return out


def _kebab(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def _items(content: Path) -> list[Item]:
    manifest = _manifest()
    out: list[Item] = []
    for kind in ("connectors", "widgets"):
        for meta in sorted((content / kind).glob("*/meta.yaml")):
            m = yaml.safe_load(meta.read_text()) or {}
            src = str(m.get("source") or "")
            hit = re.match(rf"https://github\.com/{OWNER}/([^/#?]+)", src)
            pkgs = [p.name for p in (meta.parent / "package").glob("*") if p.is_dir()]
            pkg = re.sub(r"-\d+(\.\d+)*$", "", pkgs[0]) if pkgs else ""
            it = Item(kind, meta.parent.name, str(m.get("version") or ""), [], pkg)
            if hit and hit.group(1) != DEVKIT:
                it.repos = [hit.group(1).removesuffix(".git")]
            elif kind == "widgets":
                k = _kebab(pkg).replace("forti-guard", "fortiguard")
                it.repos = [r for r in (manifest.get(pkg), f"widget-{k}", f"widget-{k.replace('-demo', '')}") if r]
            elif pkg:
                base = re.sub(r"(_dev|-v2)$", "", pkg)
                it.repos = list(dict.fromkeys(
                    [f"connector-{pkg}", pkg, f"connector-{pkg.replace('_', '-')}", base, f"connector-{base}"]))
            out.append(it)
    return out


def _query(items: list[Item]) -> str:
    parts = []
    for i, it in enumerate(items):
        paths = ["info.json", "widget/info.json"] + ([f"{it.widget}/info.json"] if it.widget else [])
        for j, r in enumerate(it.repos):
            blobs = " ".join(
                f'f{n}:object(expression:"HEAD:{pth}"){{...on Blob{{text}}}}' for n, pth in enumerate(paths))
            parts.append(
                f'r{i}_{j}:repository(owner:"{OWNER}",name:"{r}"){{{blobs} '
                'refs(refPrefix:"refs/tags/",last:20,orderBy:{field:TAG_COMMIT_DATE,direction:ASC}){nodes{name}}}'
            )
    return "{" + " ".join(parts) + "}"


def _gh(query: str) -> dict:
    p = subprocess.run(["gh", "api", "graphql", "-f", f"query={query}"], check=False, capture_output=True, text=True)
    # Missing repos come back as null with NOT_FOUND errors: that is expected.
    data = json.loads(p.stdout or "{}").get("data")
    if data is None:
        raise RuntimeError(p.stderr.strip() or p.stdout.strip())
    return data


def check(content: Path, chunk: int = 40) -> list[dict]:
    items = _items(content)
    rows: list[dict] = []
    for start in range(0, len(items), chunk):
        part = items[start:start + chunk]
        data = _gh(_query(part))
        for k, it in enumerate(part):
            latest, tag, where = "", "", ""
            for j, r in enumerate(it.repos):
                repo = data.get(f"r{k}_{j}")
                if repo is None:
                    continue
                where = f"{OWNER}/{r}"
                tags = [n["name"] for n in repo["refs"]["nodes"] if _vt(n["name"])]
                tag = max(tags, key=_vt, default="").lstrip("v")
                for key, blob in sorted(repo.items()):
                    if key.startswith("f") and blob and blob.get("text"):
                        try:
                            latest = str(json.loads(blob["text"]).get("version", ""))
                        except ValueError:
                            continue
                        if latest:
                            break
                latest = latest or tag
                break
            if not where:
                state = "no-source"
            elif not latest:
                state = "no-release"
            elif _vt(latest) > _vt(it.version):
                state = "behind"
            elif _vt(latest) < _vt(it.version):
                state = "ahead"
            else:
                state = "ok"
            rows.append({"kind": it.kind, "item": it.slug, "shelf": it.version,
                         "latest": latest, "tag": tag, "source": where, "state": state})
    return rows
