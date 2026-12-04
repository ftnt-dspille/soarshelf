# docubot picture specs for soarshelf widgets

Each widget's feature pictures are taken by a docubot spec from a live FortiSOAR box, staged, and then synced into the
widget's package (`content/widgets/<slug>/package/<top>/images/`), where soarshelf reads them. The pictures are real
screenshots of the widget, one per feature, and nothing ad hoc: every click, navigation and seed lives in the spec and
its driver.

## Run one widget

```sh
make widget-pictures W=ztp-run-report ENV=/path/to/.env.box            # every picture step
make widget-pictures W=ztp-run-report ENV=/path/to/.env.box ONLY=zrr01-03-date-range   # one step
```

`ENV` is a dotenv file with `FSR_BASE_URL`, `FSR_PORT` (optional), `FSR_USERNAME`, `FSR_PASSWORD`. The wrapper
(`scripts/widget-pictures.sh`) loads it with `envrun` (literal values, never shell-sourced), runs the spec through the
docubot kit's Playwright config (never `docubot run`), then runs `scripts/sync_widget_pictures.py`. Staged pictures land
in `.docubot/staging/widgets/<slug>/` (gitignored). The sync copies the first twelve, by file name, into the package and
says which staged ones it left out (soarshelf takes at most twelve).

## Layout of a widget spec

```
docubot/
  labconfig.yaml                       the `soar` gui device (placeholders; the box comes from ENV)
  widget-<slug>/
    driver.ts                          the widget's own controls (data-testid) and arrival waits
    widget-<slug>.spec.ts              chapter('widget-<slug>'), one step per picture
```

## Template: add a widget

1. Pick the picture list first: one step per feature, at most twelve packaged. Number them `NN-<feature>` in the order the
   package should show them (steps past 12 are staged but not packaged).
2. Map the controls by hand with the kit's explore tool, one call at a time, before any spec run:
   `make explore T=<this repo> DEVICE=soar SCRIPT=<file.mts>` (the kit's `tools/explore.mts`; scripts stay out of the repo).
   Use the widget's own `data-testid` values; dump them per view. Clean up what an explore call tracked with `CLEAN=1`.
3. Write `driver.ts`: a helper per control, each proving its arrival (the view's loaded rows, a visible popup) before the
   shot. Keep the widget's markup in this file only.
4. Write the spec. Use ids that match the kit's step-id pattern `^[a-z]+\d+-\d{2}[a-z]?(-[a-z0-9]+)+$`, e.g.
   `zrr01-03-date-range` (a title that does not match always runs, which defeats `ONLY=`). Declare the content policy
   once: `redact: true`, `scrubSkip: ['date-or-time']`, `maskText` for every IPv4 address and e-mail, and `ctx.shownAs`
   placeholders for lab device names read from the box at run time. Shoot the widget element with `target:` (for a long
   list, shoot one bounded row, never the whole widget).
5. Seed on a scratch object created through the API and tracked (`ctx.scratch.track`); teardown removes it and reads it
   back. The `dashboard` scratch module is in the kit's default list.
6. The chapter folder name must be the one the run stages under: the wrapper sets `DOCUBOT_CONTENT_DIR=widgets/<slug>`.
7. Run one step with `ONLY=`, fix from the evidence (the failure's error context and screenshots), then one final full
   run for the widget. Run `make widget-pictures` only when a step's inputs change; a re-run with `ONLY=` is cheaper.
8. Sync and check: the sync script refuses nothing it cannot read and skips pictures under 320x200; then
   `pipeline/.venv/bin/soarshelf check` (see the README) and commit the package images with the spec and driver. Commit
   only the widget's own paths with a pathspec.

## Content rules (public repo)

- No lab IPs, hosts, serials or credentials in any picture or tracked file. The scrub gate refuses IPs and hosts
  unconditionally; device names are placeholders via `shownAs`.
- Dates are UI content and stay. Run and step names from the box stay (they are box data, not lab identity).
