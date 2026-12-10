#!/bin/bash
# Take a connector's feature pictures from a FortiSOAR box with its docubot spec, then copy them into the connector's
# images folder (the spec pictures only: NN-*.png; icons and other files stay).
# Usage: ENV=/path/to/.env.box [ONLY=<step ids>] [DEST=<connector images dir>] scripts/connector-pictures.sh
#   ENV is a dotenv file with FSR_BASE_URL, FSR_PORT (optional), FSR_USERNAME, FSR_PASSWORD, loaded with envrun (literal
#   values, never shell-sourced). The spec is docubot/connector-fortindr-cloudv2/ in this repo.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KIT="${DOCUBOT_KIT:-$HOME/PycharmProjects/TEC/docubot}"
ENVF="${ENV:?ENV=/path/to/.env.box}"
DEST="${DEST:?DEST=<connector package images dir>}"
[ -f "$ENVF" ] || { echo "no env file at $ENVF" >&2; exit 2; }
export DOCUBOT_FSR_ENV_FILE="$ENVF" CONN_ROOT="$ROOT" CONN_KIT="$KIT" CONN_ONLY="${ONLY:-}" CONN_DEST="$DEST"
exec envrun "$ENVF" -- bash -c '
set -euo pipefail
u="$FSR_BASE_URL"; case "$u" in http*) ;; *) u="https://$u";; esac
case "$u" in *://*:[0-9]*) ;; *) [ -n "$FSR_PORT" ] && u="${u%/}:$FSR_PORT";; esac
export DOCUBOT_SOAR_URL="$u" DOCUBOT_SOAR_USER="$FSR_USERNAME" DOCUBOT_SOAR_PASS="$FSR_PASSWORD"
cd "$CONN_KIT"
if [ -n "$CONN_ONLY" ]; then export DOCUBOT_ONLY_STEPS="$CONN_ONLY"; fi
DOCUBOT_TARGET="$CONN_ROOT" DOCUBOT_CONTENT_DIR="connectors/fortindr-cloudv2" node_modules/.bin/playwright test --config=playwright.config.ts connector-fortindr-cloudv2
cd "$CONN_ROOT"
"$CONN_ROOT/pipeline/.venv/bin/python" - "$CONN_ROOT/.docubot/staging/connectors/fortindr-cloudv2" "$CONN_DEST" <<PY
import re, shutil, sys
from pathlib import Path
from PIL import Image
staging, dest = Path(sys.argv[1]), Path(sys.argv[2])
name = re.compile(r"^\d{2}-[a-z0-9-]+\.png$")
staged = sorted(p for p in staging.glob("*.png") if name.match(p.name)) if staging.is_dir() else []
if not staged:
    sys.exit(f"no staged pictures under {staging}")
keep = []
for p in staged:
    with Image.open(p) as im:
        w, h = im.size
    if w < 320 or h < 200:
        print(f"skip {p.name}: {w}x{h} is under the 320x200 minimum")
        continue
    keep.append(p)
dest.mkdir(parents=True, exist_ok=True)
for old in (p for p in dest.glob("*.png") if name.match(p.name)):
    old.unlink()
for p in keep[:6]:
    shutil.copyfile(p, dest / p.name)
    print(f"copied {p.name}")
for p in keep[6:]:
    print(f"staged only (over the six-picture cap): {p.name}")
PY
'
