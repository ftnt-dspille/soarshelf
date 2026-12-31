# Connector grading rubric

Two independent grades per connector, each 0-100 with a letter (A >= 85, B >= 70,
C >= 55, D >= 40, F < 40). Run it with `soarshelf grade` (offline; reads each
connector's own `info.json` + `connector.py` and its `meta.yaml`). The current
results are in [connector-grades.md](connector-grades.md).

The two axes are deliberately orthogonal. **Quality** asks "how well is this built?";
**Use-case fitness** asks "how much can a playbook do with it?". A connector can score
high on one and low on the other  -  a thin read-only connector can be beautifully built
(high Q, low U), and a sprawling action connector can ship with no output contracts
(high U, low Q).

## Axis 1  -  Quality (how well-built), 100 pts

| Dimension | Pts | Signal | Why it matters |
|---|--:|---|---|
| Output schemas | 12 | fraction of operations with a non-empty `output_schema` | Without a declared output, a playbook author can't map a step's result into the next step or a record. This is the single biggest driver of whether a connector is pleasant to orchestrate. |
| Typed output models | 8 | fraction of operations that are keys of the package's operation-to-model map (`OPERATION_MODELS` or `OUTPUT_MODELS` in `typed/*.py`), read statically | A schema says what a step returns; a typed model is checked against real responses by the connector's own tests, so a renamed or retyped vendor field fails a test instead of a playbook. |
| Capability breadth | 12 | `min(n_ops / 12, 1)` | More operations = more you can do, with diminishing returns past ~12. |
| Real health check | 10 | `check_health()` in `connector.py` actually makes a network call (not a stub that returns `True`) | A health check that only returns success hides misconfiguration until a playbook fails mid-run. |
| Documentation | 12 | op descriptions (4) + top-level description (3) + `help_online` link (3) + parameter descriptions (2) | An analyst configures from these strings; blanks mean guesswork. |
| Usability | 10 | parameter docs (5) + any dynamic/`apiOperation` dropdown pickers (5) | Dynamic dropdowns (pick a group/policy/mailbox) prevent fat-finger errors and make steps editable with Jinja. |
| Config hygiene | 5 | config has fields (3) + secret fields typed `password` (2) | Secrets rendered in plain text are a real leak; a config with zero fields usually means an under-modelled connector. |
| Packaging & provenance | 8 | `requirements.txt` (2) + icons (2) + latin-1 clean (2) + a `source` repo link (2) | FortiSOAR loads sources latin-1, so an en/em dash breaks install; icons and a source repo are table stakes for a published item. |
| Testing | 13 | offline suite present (3) + live/e2e suite present (3) + line coverage `7 * min(coverage / 80, 1)` (7) | Measured from the source repo into `meta.tests` by `scripts/populate_test_signals.py`. A connector with a real offline suite, a live suite, and high coverage is far more trustworthy than one that only parses. Replaces the old self-declared "live-verified" flag with measured evidence. |
| Response mocks | 10 | per operation: success mock (6) and error-class mock (4); a recorded mock earns full credit, a hand-derived mock half (`mockpack` stubs, see `docs/MOCKS.md`). An error class counts only when the operation's own call answers with the error: a case whose only error is the sign-in (the token request refused) is the same stub for every operation and earns nothing | An operation with no saved response cannot be built, tested or demoed without a live tenant, and one with no saved refusal cannot be tested for how it fails. |

### v2 connectors: everything works offline

Everything a connector whose name ends in `v2` needs or proves must be possible offline, with local mocks and no
vendor account: building it, testing it, running its playbooks and grading it. Its quality score is held down until
that is true:

| Missing | Highest quality |
|---|---|
| a saved success response for any operation, or any real response at all, or an offline test suite | 69 (C), which is under the CI gate's floor of 70 |
| a real (recorded) success response for any operation, or a saved refusal of the operation's own call | 84 (B) |
| nothing | no limit |

A hand-written response lets an operation run offline, so it lifts the first limit, not the second. A refusal may be
hand-written, because many cannot be provoked on demand.

A new v2 connector that cannot run fully offline is refused by the gate. One that is already published may still be
updated, as long as its score does not drop. The gap list starts with a `v2 requirement:` line that says what is
missing. How to record: [MOCKS.md](MOCKS.md).

A use-case playbook run on FortiSOAR with the connector pointed at its mock counts as a run (`tested`), the same as one
against the vendor. For every connector, a real response for every operation earns the points of a live suite.

## Axis 2  -  Use-case fitness (how much it enables), 100 pts

| Dimension | Pts | Signal | Why it matters |
|---|--:|---|---|
| Enrichment | 25 | has read/get/list/query/lookup ops | Nearly every playbook starts by pulling context. |
| Action | 30 | has containment (block/isolate/quarantine/remediate/disable/revoke/...) **or** CRUD (create/update/delete/send/approve/...) ops | A connector that can only read can't *do* anything  -  the heart of orchestration is acting. |
| Scheduled ingestion | 25 | has a fetch/pull op over incidents/alerts/events/cases/feeds | Ingestion connectors seed the whole SOC workflow (alerts -> triage -> response). |
| Curated use cases | 10 | `min(len(meta.use_cases) / 2, 1)` | Two or more curated use-case tags on the listing means the value is articulated, not just implied. |
| Use cases run live | 10 | `min(n / 2, 1)`, where n is the use-case playbooks a `tested` entry with result `ran` or `passed` names: the connector's own entries, plus every playbook item and solution pack whose playbooks call this connector (one per item when its entry names no playbooks) | A use case that has never run on a box is a claim. The gap list names each linked playbook item with no live run. |

**Missing undo (penalty).** Each containment action with no release, in the connector or in its own playbooks,
takes 5 points off use-case fitness, 10 at most, and is listed first among the gaps. Containment is blocking,
isolating, quarantining, disabling, restricting or blocklisting. Ending sessions and revoking credentials are
not counted. An action that cannot be undone by design can be listed with its reason in `meta.yaml` under
`undo_exempt`. `soarshelf check` gives the same warning for playbook items.

## Playbook score (use-case playbooks), 100 pts

A third number, separate from the two axes: how well the connector's own use-case playbooks are
built. Ingestion playbooks and one-operation wrappers (named after the operation, or one operation
with no decision and no summary) are not scored, and a connector with no
use-case playbook has no score. A playbook called by another one is read as part of its caller.
It is read statically, and it does not move the quality or use-case score or block a publish.

| Dimension | Pts | Signal |
|---|--:|---|
| Chains operations | 20 | share of use cases that use 2+ of the connector's operations |
| Handles the other outcome | 15 | share with a decision step |
| Reports | 10 | share that set a `summary` |
| Approval before destructive steps | 20 | of those that block, isolate, disable, delete and so on, the share with an approval or input step before it. Deleting what the same playbook made is cleanup, and a playbook that gives something back (unblock, restore, release) is not destructive |
| Reads a change back | 15 | of those that change something, the share that read afterwards |
| Operation coverage | 20 | share of the connector's operations used by some use case |

## How to read a grade

- **High Q, high U**  -  flagship. Feature it, verify it, lead with it.
- **Low Q, high U**  -  valuable capability, rough build. The fastest wins live here:
  add `output_schema` and typed output models to the operations, add a real health check, verify it.
- **High Q, low U**  -  polished but narrow (often read-only). Fine as-is; pair it with a
  use-case playbook that shows where it fits.
- **Low Q, low U**  -  candidate for a rework or for removal if the Content Hub already
  covers it (see the hub-duplicate rule).

## Deliberate non-signals

- **Operation count alone** is capped at 12 ops  -  a 67-op connector isn't 5x better
  than a 13-op one.
- **Testing** rewards an offline suite, a live/e2e suite, and coverage, but a connector
  with none still keeps the other 83 pts; testing lifts the well-tested ones rather than
  punishing the rest. Coverage saturates at 80% (line coverage), so chasing 100% buys
  nothing here.
- The rubric never reads a live box or the network, so it runs as a PR check. Test
  signals are measured out-of-band (from the source repo, by
  `scripts/populate_test_signals.py`) and cached in `meta.tests`; the grader only reads
  that block.

## Without mockpack installed

The grader reads response mocks through `mockpack.coverage` when mockpack is installed. CI does not
install it (it is not published), so `soarshelf.mockcov` reads the pack's stubs directly in that case,
with the same result for the parts the grader uses. The op-level error check is soarshelf's own on
both paths.

## Extending it

Add a dimension in `pipeline/src/soarshelf/grade.py` (`grade_connector`), document it
here with its weight and rationale, and keep the weights per axis summing to 100.
Candidate future signals once the data exists: per-operation example outputs, a bundled
sample playbook, changelog recency, and dependency CVE cleanliness.

## The CI gate

`ci.yml` runs `soarshelf grade --gate --min-quality 70 --min-use-case 70 --base <ref>`
on every push and pull request. A connector that is **added or changed** in the diff
must score at least **B (70)** on *both* axes or the build fails. The gate is scoped to
changed connectors (`--base` diffs against the PR base, or the push's previous commit),
so the existing catalog's lower-graded connectors never block an unrelated change -- only
new work is held to the bar. A connector already below the bar at the base may still be
updated: it passes as long as neither axis drops, so improvements are never blocked. A
new connector must meet the bar outright. Submissions go through the same gate: the intake opens a PR,
and that PR's CI runs the gate.

The same changed connectors must also pass `soarshelf loadcheck`: no connector-lint
errors, every `.py` file byte-compiles, and `connector.py` imports in a FortiSOAR-like
environment (Python 3.12, the libraries FortiSOAR ships per
`pipeline/src/soarshelf/fsr_runtime_requirements.txt`, then the connector's own
`requirements.txt`) and defines a `Connector` subclass with `execute` and `check_health`.
A library the code imports but `requirements.txt` does not list, and FortiSOAR does not
ship, fails here instead of on the first box that installs it.

Response-mock coverage is opt-in as a floor: `soarshelf grade --gate --min-mocks PCT` also fails
changed connectors whose mock coverage is below PCT (default 0, off). Mock gaps are printed as
"N of M operations have no response mock: ..." and the report shows success and error-class counts.

Run it locally before opening a PR:

```
soarshelf grade --gate --base origin/main          # only what you changed
soarshelf grade --content content                  # the full ranked table
```

## Widgets

`soarshelf grade --widgets --out docs/widget-grades.md` grades each widget's committed package on one
quality axis, 0-100, with the same letters. The current results are in [widget-grades.md](widget-grades.md).
There is no gate: widgets are reported, not blocked. The devkit's AngularJS linter runs when
`SOARSHELF_WIDGET_LINT` points at its `lint-angular.js` (CI pins that file); without it the lint
dimension scores zero and the report says "not run".

| Dimension | Pts | Signal |
|---|--:|---|
| Identity | 20 | package folder is the manifest `name` or `name-version` (5); every `ng-controller` is defined by a `.controller()` (5); every `widgetAssets/...` path the views use exists in the package (10) |
| Lifecycle | 15 | each listener, timer or observer has a matching cleanup, and a `$destroy` handler exists (full credit; half without `$destroy`). No registrations, full credit |
| Edit defaults | 10 | each `config.<field>` the editor shows has a default in the edit controller |
| Tests | 10 | a test or spec file in the package (6), and fixtures (4). Coverage isn't measured for widgets: the package doesn't carry a coverage run |
| Docs and screenshots | 15 | a README.md in the package (7); it shows an image from the package (8), or images exist but the README doesn't show them (4) |
| Manifest text | 10 | title, subTitle, description and publisher carry no template text ("One-line description shown in the widget picker.", "Your Team"): -5 per field, up to two; -2 for an empty title or subTitle |
| Data access | 10 | no hard-coded external hosts (-3 each, up to two) or private addresses (-4) in the code. Data should come from FortiSOAR's own APIs (`/api/query`, `/api/3`) |
| Devkit lint | 10 | 10 minus 3 per error and 1 per warning; not run scores zero |
