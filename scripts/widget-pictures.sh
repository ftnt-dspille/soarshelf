#!/bin/bash
# Take one widget's feature pictures from a FortiSOAR box with its docubot spec, then sync them into the package.
# Usage (through the Makefile): W=<slug> ENV=<env file> [ONLY=<step ids>] make widget-pictures
#   ENV is a dotenv file with FSR_BASE_URL, FSR_PORT (optional), FSR_USERNAME, FSR_PASSWORD. It is loaded with envrun
#   (literal values); the box coordinates reach the spec's `soar` device as DOCUBOT_SOAR_* and the file itself as
#   DOCUBOT_FSR_ENV_FILE. Never shell-source the file: a $ or quote in a password would be expanded.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KIT="${DOCUBOT_KIT:-$HOME/PycharmProjects/TEC/docubot}"
SLUG="${W:?W=<widget slug>, e.g. W=ztp-run-report}"
ENVF="${ENV:?ENV=/path/to/.env.box}"
[ -f "$ENVF" ] || { echo "no env file at $ENVF" >&2; exit 2; }
export DOCUBOT_FSR_ENV_FILE="$ENVF"
export WIDGET_ROOT="$ROOT" WIDGET_KIT="$KIT" WIDGET_SLUG="$SLUG" WIDGET_ONLY="${ONLY:-}" WIDGET_SCRIPT="${SCRIPT:-}" WIDGET_CLEAN="${CLEAN:-}"
exec envrun "$ENVF" -- bash -c '
set -euo pipefail
u="$FSR_BASE_URL"; case "$u" in http*) ;; *) u="https://$u";; esac
case "$u" in *://*:[0-9]*) ;; *) [ -n "$FSR_PORT" ] && u="${u%/}:$FSR_PORT";; esac
export DOCUBOT_SOAR_URL="$u" DOCUBOT_SOAR_USER="$FSR_USERNAME" DOCUBOT_SOAR_PASS="$FSR_PASSWORD"
cd "$WIDGET_KIT"
# Explore mode: one call at a time against the signed-in box (kit tools/explore.mts); no spec run, no sync.
if [ -n "$WIDGET_SCRIPT$WIDGET_CLEAN" ]; then exec make explore T="$WIDGET_ROOT" DEVICE=soar SCRIPT="$WIDGET_SCRIPT" CLEAN="$WIDGET_CLEAN"; fi
if [ -n "$WIDGET_ONLY" ]; then export DOCUBOT_ONLY_STEPS="$WIDGET_ONLY"; fi
DOCUBOT_TARGET="$WIDGET_ROOT" DOCUBOT_CONTENT_DIR="widgets/$WIDGET_SLUG" node_modules/.bin/playwright test --config=playwright.config.ts widget-"$WIDGET_SLUG"
cd "$WIDGET_ROOT"
"$WIDGET_ROOT/pipeline/.venv/bin/python" scripts/sync_widget_pictures.py "$WIDGET_SLUG"
'
