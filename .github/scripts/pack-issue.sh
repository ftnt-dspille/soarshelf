#!/usr/bin/env bash
# Open one issue per solution pack whose bundled item has a new version its maintainer has to look at first.
# usage: pack-issue.sh <result.json from `soarshelf publish --report`>
set -euo pipefail
jq -c '.waiting[]?' "$1" | while read -r w; do
  title=$(jq -r 'if .pack == "" then "Solution packs could not be brought up to date" else "Pack \(.pack): \(.item) \(.version) waits for review" end' <<<"$w")
  found=$(gh issue list --state open --search "in:title \"$title\"" --json title --jq 'map(.title)[]' | grep -Fx -- "$title" || true)
  [ -z "$found" ] || continue
  jq -r '"The pack was left as it was.\n\n\(.reasons | map("- " + .) | join("\n"))\n\nTo accept it, upload the pack with the new version."' <<<"$w" > /tmp/issue.md
  gh issue create --title "$title" --body-file /tmp/issue.md
done
