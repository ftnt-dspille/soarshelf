#!/usr/bin/env python3
"""Copy a widget's staged docubot pictures into its package images folder (the soarshelf item page reads them).

Source:  .docubot/staging/widgets/<slug>/NN-<feature>.png      (written by the docubot spec, gitignored)
Target:  content/widgets/<slug>/package/<top>/images/NN-<feature>.png

soarshelf takes at most twelve pictures and sorts them by file name (pipeline/src/soarshelf/package.py screenshots), so
this copies the first twelve in name order and says which staged ones it left out. Every target picture is replaced:
the NN-<feature>.png pictures in the images folder are replaced (icons stay). Pictures under 320x200 are refused, as the pipeline would refuse them.

Usage: python3 scripts/sync_widget_pictures.py <slug>
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAP = 12
NAME = re.compile(r"^\d{2}-[a-z0-9-]+\.png$")


def main(slug: str) -> int:
    staging = ROOT / ".docubot" / "staging" / "widgets" / slug
    staged = sorted(p for p in staging.glob("*.png") if NAME.match(p.name)) if staging.is_dir() else []
    if not staged:
        print(f"no staged pictures under {staging}; run `make widget-pictures W={slug} ENV=...` first", file=sys.stderr)
        return 2
    tops = [p.parent for p in (ROOT / "content" / "widgets" / slug / "package").glob("*/info.json")]
    if len(tops) != 1:
        print(f"expected one package folder with info.json under content/widgets/{slug}/package, found {len(tops)}", file=sys.stderr)
        return 2
    images = tops[0] / "images"
    from PIL import Image

    keep = []
    for p in staged:
        with Image.open(p) as im:
            w, h = im.size
        if w < 320 or h < 200:
            print(f"skip {p.name}: {w}x{h} is under the 320x200 minimum")
            continue
        keep.append(p)
    chosen, left = keep[:CAP], keep[CAP:]
    images.mkdir(parents=True, exist_ok=True)
    for old in images.glob("*.png"):
        if NAME.match(old.name):   # only the NN-<feature>.png pictures; icons named in info.json stay
            old.unlink()
    for p in chosen:
        shutil.copyfile(p, images / p.name)
        print(f"synced {images.relative_to(ROOT) / p.name}")
    for p in left:
        print(f"staged only (over the {CAP}-picture cap): {p.name}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
