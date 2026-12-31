# Response mocks: how a connector gets a recorded pack

Every connector's operations can be recorded from the real vendor into a **mock pack**, so the connector can be built,
tested, graded and demoed with no live tenant. The pack format, server and state engine are the `mockpack` project
(its own repository; the spec is `SPEC.md` there). This page is the soarshelf side: where a pack lives and how to
record, check and grade one.

## Where a pack lives

Canonical location: the connector package, next to its tests, one pack per package:

```
content/connectors/<slug>/package/<package>/tests/mockpack/
    pack.json                              name, vendor, product, connector, operations, data_class
    auth.json                              optional: how the sign-in is served (profile and routes)
    recording.json                         the recording plan (cases, config overrides, `$env:NAME` secrets)
    mappings/<operation>--<case>--<NN>.json  one WireMock stub per file; scenarios chain the steps of a case
```

A connector that has its own repository keeps the pack there, in the package's `tests/mockpack/`.

The release packager skips every folder named `tests`, and an update then keeps the recordings the published item
already has. A new connector's first upload must contain `tests/mockpack/`, or the grade sees no responses.

**A v2 connector must work fully offline.** A connector whose name ends in `v2` cannot pass the quality gate as a new
item unless every operation has a saved response, at least one of them real. For an A, every operation needs a real
response and a refusal of its own ([RUBRIC.md](RUBRIC.md)).

## Commands

Install the recorder once (`pip install -e <mockpack checkout>[record]`), then from the soarshelf checkout:

```
mockpack record content/connectors/<slug> --env-file <local-only KEY=VALUE file> --dry-run
mockpack record content/connectors/<slug> --env-file <local-only KEY=VALUE file>
mockpack check content/connectors/<slug>/package/<package>/tests/mockpack
mockpack coverage content/connectors/<slug>/package/<package>/tests/mockpack --connector-dir content/connectors/<slug>
soarshelf grade --content content --out docs/connector-grades.md
```

- `record` runs each planned case live, read-only by default, sanitizes every exchange (tokens, secrets, tenant and
  object ids, e-mail addresses, private IPs, capture dates) and writes stubs. It refuses (exit 3) and writes nothing
  for a case if a value from the env file survives. Writes to the vendor need the plan's `writes: true`,
  `throwaway_ids` and `--allow-writes`.
- Credentials come only from the env file (kept out of the repo) or the process environment.
- Hand-derived cases (for example a 429 or 5xx the vendor will not produce on demand) are kept as `derived` stubs
  outside the plan, so `record` does not touch them.
- `check` validates every file against the schemas, checks names and metadata, and scans for leaked values.
- `coverage` prints each operation's success and error-class mocks and the gap lines the grader reports.

## What the grader scores

`soarshelf grade` reads the pack through `mockpack.coverage` and adds 10 points to Quality (docs/RUBRIC.md, Response
mocks): 6 for a success mock per operation, 4 for an error-class mock, recorded in full and derived at half. An
error-class case counts only when the operation's own call answers with the error; a case whose only error is the
sign-in earns nothing. Gaps are listed as `<operation>: no success mock`, `<operation>: no error-class mock`,
`<operation>: only derived mocks`, `<operation>: error mocks are sign-in failures only`.
`soarshelf grade --gate --min-mocks PCT` (off by default) also fails changed connectors below PCT percent of success
mocks.

## Writing a new pack

1. `mockpack new-pack <name> --dir <package>/tests --connector <slug>` (or copy an existing pack's `pack.json`).
2. Write `recording.json` with one case per operation outcome (`ok-normal`, `ok-paged`, `err-404`, `err-401`, and the
   vendor's refusals). Run `mockpack record ... --dry-run`, then record.
3. Hand-write a stub only for an outcome the vendor cannot produce on demand, and mark it `derived` with a note.
4. `mockpack check`, then `soarshelf grade`.

A pack that is generated rather than recorded keeps its generator next to the pack, and the package's tests prove the
committed stubs and the generator have not drifted (see aws-iam's `tests/mockpack/generate.py`, which renders every
stub from botocore's service models, and the `test_pack_matches_generator` test that re-runs it).

## Not in this repository

- The server (`mockpack serve`), the state engine, the auth profiles and the web view live in the mockpack repo.
- The base-URL override a connector needs to talk to a served pack is described in the mockpack repo's
  `docs/connector-override.md`. Connectors keep their real hosts as the default.
