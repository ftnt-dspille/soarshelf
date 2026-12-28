# Contributing

You can share a playbook collection, a solution pack, a connector or a widget. Pick one of three ways.
All three run the same checks, and a maintainer reviews every item before it goes live.

## Option 1: Upload on the website (easiest)

1. Export the item from FortiSOAR:
   - a playbook collection: export it as JSON;
   - a solution pack or configuration export: export it as a zip;
   - a connector or widget: the `.tgz` file you install.
2. Go to https://soarshelf.pages.dev/submit and sign in with GitHub.
3. Drop the file in, give it a title, a one-line summary and a use case, and click **Submit**.

## Option 2: Ask your AI agent (FortiSOAR agentic toolkit)

If you use the [FortiSOAR agentic toolkit](https://ftnt-dspille.github.io/fsr-agentic-toolkit/), your agent
exports the item from your box and submits it for you.

1. Install the soarshelf checks next to the toolkit, once:

   ```
   pip install "soarshelf @ git+https://github.com/ftnt-dspille/soarshelf.git#subdirectory=pipeline"
   ```

2. Ask the agent: "Sign me in to soarshelf." Your browser opens; sign in with GitHub and click **Approve**.
   This lasts 90 days.
3. Ask the agent to share the item, for example: "Share my playbook collection *NOC Firewall Rule Change*
   to soarshelf." It shows you what it found first (a dry run). Fix anything it marks as blocking.
4. Tell it to submit.

Details: the toolkit's `docs/share-to-soarshelf.md`.

## Option 3: From a terminal

```
pip install "soarshelf @ git+https://github.com/ftnt-dspille/soarshelf.git#subdirectory=pipeline"
soarshelf login                       # browser opens: sign in with GitHub, Approve
soarshelf submit <file> --meta meta.json
```

`soarshelf whoami` shows who you are and how many uploads you have left today; `soarshelf logout` signs out.

## What happens next

The site checks the item (no credentials, no lab addresses, no copies of official content). It goes live by
itself, or a maintainer looks at it first; your submissions page shows which, and why. To update your item later, submit the new version the same way.

---

# Reference: what an item is made of

Items are not added to this repository. They are published through the site and kept in storage
([docs/storage.md](docs/storage.md)). This part explains the files behind an item and how to check one yourself.

## A1. Export

- **Playbooks:** export the collection from the platform as JSON.
- **Solution packs and configuration exports:** export as a zip. A configuration
  export can contain widget installers; each widget is checked and its source is
  included in the review. Connector installers must be listed separately. Content Hub
  connectors your playbooks use are declared in the pack for you, so
  installing it installs them.
- **Connectors and widgets:** upload the `.tgz` you install on your platform.
  A maintainer reviews the source, and the download is rebuilt from it. No
  compiled code or bundled archives: list Python dependencies in
  `requirements.txt`. Images in the package (e.g. `images/`) become screenshots.
  A connector whose name ends in `v2` must also work fully offline: a saved response for every operation, recorded
  from the real vendor API where possible, in `tests/mockpack/` ([docs/MOCKS.md](docs/MOCKS.md)).

## A2. Check and clean

```bash
pip install ./pipeline
soarshelf check export.json --meta meta.yaml --clean-out playbook.json
```

Fix anything marked `✗`. Share the file written by `--clean-out`, **never the
raw export**: it can contain environment details.

## A3. The item folder

```
<slug>/
  meta.yaml
  playbook.json         # the cleaned file
```

```yaml
title: Set alert severity from reputation score     # what it does, not a product name
summary: One line, up to 160 characters.
description: |
  Markdown. Explain what it does, what to tune, and where to get any
  connector that isn't on the Content Hub.
use_cases: [enrichment, triage]     # see pipeline/src/soarshelf/config.py USE_CASES
tags: [ip, reputation]
author: your-github-handle
author_id: 12345678        # your numeric GitHub id: gh api users/<handle> --jq .id
version: 1.0.0
min_version: 7.4.0
license: MIT
published: 2026-10-05
# connectors only:
# source: https://github.com/you/your-connector
# playbook items that need an official solution pack installed first (name as on the Content Hub):
# solution_packs:
#   - {name: fortiManagerZTPFlow, min_version: 1.2.0}
# playbook items that are a deliberate fork of an official playbook (maintainers only; each needs a reason):
# official_fork:
#   - {playbook: "> my fixed copy", of: "> pack playbook name", reason: "What changed and why"}
```

`solution_packs:` lists official packs the item calls into. A reference step that
points at one of their playbooks is then covered (no "not included" warning), and the
item page asks users to install that pack first at `min_version`. A pack the Content
Hub does not list, or a minimum newer than the hub has, is a warning.

`official_fork:` is the one exception to "Matches an official playbook". Maintainers
use it when a playbook copies an official one on purpose and changes it (a fixed
typo, a safer lookup). Only the named playbooks are excused, each becomes an INFO that
shows its reason on the item's Checks tab, and an entry without a reason is rejected.

Solution packs with official playbook matches in less than half of their playbooks
are sent for review. Reviewers must check the matches and the contributor's rights
to share them. Packs where at least half match, and copied official collection
identities, remain blocked.

Or let `soarshelf add` do steps 2 and 3. It runs the same checks as the
upload page and writes the folder, crediting your `gh` login:

```bash
soarshelf add export.json --title "..." --summary "..." --use-case triage
soarshelf add https://github.com/you/your-connector --use-case utility      # packages the repo
soarshelf add https://github.com/you/kit/tree/main/widgets/x --use-case reporting
```

Add `--dry-run` to see the report without writing anything.

Playbooks and solution packs also carry a readable YAML view next to the JSON
(`playbook.yaml`, or `playbooks/<collection>/<playbook>.yaml` in a pack): the
playbook as `fsr-playbooks` authoring YAML, one block per step with its connector,
arguments and where it goes next, minus canvas positions and uuids. Reviewers read
that instead of the export. It is generated, not edited, and the JSON stays the
source of truth. `soarshelf add` and the upload pipeline write it, and
`soarshelf yaml` refreshes it. CI fails if one is out of date
(`soarshelf yaml --check`). Run it from the pipeline venv: the views are generated
with the exact `fsr-playbooks` release pinned in `pipeline/pyproject.toml`.

## Updating your item

Upload the new version on the upload page, the same way as the first time.
If it's the same playbook, pack, connector or widget (matched by its playbooks'
ids and steps, or by the connector/widget manifest `name`) and you uploaded the
original, it replaces your item in place: same page and link, a higher version,
and a changelog entry from "What changed". Updates go through the same checks
and review as new items. Items a maintainer added for you are updated by a
maintainer.

Widgets, connectors and playbooks with code steps are reviewed, with two exceptions: a new version of an
existing item of any kind, uploaded by its author or a listed maintainer at trusted tier or above, publishes
on its own when the automatic checks find nothing (no warnings about secrets, environment details or
provenance, and no blocking findings); and a maintainer's upload publishes whenever nothing blocks it.
Anything else they flag still goes to a maintainer.

### Release a widget from its GitHub repo with a tag

A widget repo can release by tag: push `v1.2.3` and the reusable workflow
`.github/workflows/release-widget.yml` sets that version everywhere (info.json and the controller names),
runs the tests, commits the version, publishes a GitHub release with the package, and uploads it here as
an update of your item. The widget can live in `widget/` (the usual layout) or at the repo root. Add this to the widget repo as `.github/workflows/release.yml`:

```yaml
on:
  push:
    tags: ["v*.*.*"]
jobs:
  release:
    uses: ftnt-dspille/soarshelf/.github/workflows/release-widget.yml@main
    permissions:
      contents: write
      id-token: write
    with:
      item: <your-item-slug>
```

No secret is needed: this is trusted publishing, like PyPI's. The workflow asks GitHub for a signed token
for the run, and the site accepts it only from this release workflow, run from a `v*` tag, by a trusted
author or maintainer of the item (the account that pushed the tag), and only to update the item whose
`source:` (or `trusted_publishers:` list) names the repository. The tag must be newer than the version on the site. The tag message, or
the commit subjects since the previous tag, becomes the changelog entry.

### Release a connector from its GitHub repo with a tag

Connectors release the same way with `.github/workflows/release-connector.yml`. It finds the connector's
`info.json` (at the repo root or one folder down), sets the version from the tag, runs the repo's pytest tests
if it has any, commits the version, and packages only what FortiSOAR runs: tests, fixtures, tooling, reference
copies and compiled binaries stay out. The listing text and the enhanced-fork details are kept from the item
already on the site. Add this to the connector repo as `.github/workflows/release.yml`:

```yaml
on:
  push:
    tags: ["v*.*.*"]
jobs:
  release:
    uses: ftnt-dspille/soarshelf/.github/workflows/release-connector.yml@main
    permissions:
      contents: write
      id-token: write
    with:
      item: <your-item-slug>
```

### Release a playbook or solution pack from its GitHub repo with a tag

`.github/workflows/release-playbook.yml` uploads a playbook export (.json) or a solution pack (.zip) kept in a
repo, as an update of its item, from a `v*.*.*` tag. Give it the item, the file and, if the file is built (for
example compiled from YAML), the command that builds it:

```yaml
on:
  push:
    tags: ["v*.*.*"]
jobs:
  release:
    uses: ftnt-dspille/soarshelf/.github/workflows/release-playbook.yml@main
    permissions:
      contents: write
      id-token: write
    with:
      item: <your-item-slug>
      file: playbooks/<your-export>.json
```

The repo must be the item's `source:` (or listed in its `trusted_publishers:`).

### Update an item from your machine

Without a repo or a workflow, one command updates an item you own, of any kind:

```
soarshelf login
soarshelf submit <file> --item <slug> [--version 1.2.3] [--changes "what changed"]
```

It keeps the listing as it is on the site and sets the new version (from the package's own info.json for a
connector or widget, otherwise a patch bump). An update of your own item at trusted tier or above publishes
when the checks find nothing beyond its kind or its code steps; a maintainer's upload publishes whenever
nothing blocks it. Either way no pull request waits for a reviewer.

## Maintainers and bundled packs

An item can list other GitHub accounts that may update it in place, with their numeric ids,
the same way as `author`/`author_id`:

```yaml
maintainers: [your-handle, a-colleague]
maintainer_ids: [12345678, 87654321]
```

A maintainer uploads new versions like the author does, and the update replaces the item. The author
and the maintainer list stay as they are, and the maintainer's own trust tier decides whether it
publishes automatically.

A solution pack can carry widgets or connectors from this site. Its meta.yaml lists them, each pinned or
following the item's latest version:

```yaml
bundles:
  - item: ztpf-automation-graph
    version: latest        # or a pin such as 1.0.46, which never moves
```

When a bundled item is published, `soarshelf follow` (run by the `pack-follow` workflow) rebuilds the
pack with the new copy, bumps its PATCH version and adds "<item> updated to <version>" to its changelog.
It merges by itself when the item's publisher is trusted or a maintainer of the pack. Otherwise the pull
request is labelled `needs-review` for the pack's maintainer.

Renamed items keep their old links: list the old slug under `aliases:` and the build redirects its
item page and downloads.

## Rules

- Share only what you have the rights to share. No re-uploads of official
  Content Hub content: link to it instead.
- No credentials, internal IPs or hostnames, real email addresses, customer
  names or ticket numbers.
- Don't describe your item as official, certified or endorsed by any vendor.
- Content is published under the MIT licence.

## Review

| Your tier | What happens |
|---|---|
| new | A maintainer reviews every submission. |
| contributor (3 approved, no strikes) | Auto-published when there are no warnings. |
| trusted | Auto-published unless there are secret, environment or provenance warnings. |

Connectors and anything with code steps are always reviewed.
