# Response mocks (mockpack): HOW-TO

Every connector can be recorded into a **mock pack** and served without a live vendor, so it can be built,
tested, graded and demoed with no developer account. A pack is one folder of standard files. The server is
vendor-neutral: it serves any pack by name.

Status: the stored format, recorder, replay engine, auth profiles, HAR import/export, the `mockpack` CLI and
the grader signals are implemented. Not yet built: the state store (data-backed create/update/list over
requests), the web view, and packs beyond Microsoft Graph and the Office 365 endpoint feed. See
"Not yet built" at the end.

## Format

Stored format: **WireMock stub mappings**, one stub per file, plus a small `pack.json`. Stubs are readable as
plain WireMock. Mockpack keeps its own facts under `metadata.mockpack`, which other WireMock tools ignore.

```
package/<package>/tests/mockpack/
    pack.json                              pack name, auth profile and options, path mounts, permission rules
    recording.json                         the live recording plan (read by `mockpack record`; optional)
    mappings/<op>--<case>--<NN>.json       one WireMock mapping per stored vendor exchange (NN = step)
```

- A **case** is one operation outcome: `ok-normal`, `ok-paged`, `err-404`, `err-401`, and so on. Case names are
  lower-case words joined by hyphens.
- **kind** is `success` or `error`. **provenance** is `recorded` (from the live vendor) or `derived` (hand-written
  from the vendor docs; a derived case needs a `note`).
- A multi-request case (paging, a token exchange followed by a call) is several stubs in one WireMock
  **scenario**, numbered by step (`scenarioName` = `<op>/<case>`, `requiredScenarioState` chains the steps).
- A case with no vendor exchange (a local validation error) is one marker stub with `metadata.mockpack.local`.
- `metadata.mockpack` holds the case facts: connector, operation, case, variant, kind, provenance, data_class,
  source (vendor, API version; no capture dates), the connector config and params used, the result or error
  expected, and the exchange details WireMock does not match on (query, request headers and body).

Supported WireMock subset: `request.method`, `request.urlPath`, `response.status`, `response.headers`,
`response.jsonBody` / `body` / `base64Body`, `scenarioName`, `requiredScenarioState`, `newScenarioState`,
`priority`, `name`, `metadata`. Anything else in a stub is ignored by mockpack and not written.

HAR 1.2 is the capture interchange: `mockpack import-har` turns a browser or proxy capture into one case,
`mockpack export-har` writes every stored exchange of a pack as a HAR document.

## Commands

Run from the soarshelf checkout (`pipeline/.venv`, or any environment with `pip install -e pipeline`).

| Command | What it does |
|---|---|
| `mockpack init <connector>` | create `pack.json` (auth profile, mounts). Existing files are never changed. |
| `mockpack record <connector> --env-file F [--case op/case] [--dry-run]` | run the plan's cases against the live vendor, sanitize, write stubs. Refuses writes unless the plan and `--allow-writes` both allow them. |
| `mockpack derive <connector> <case.json>` | write a hand-derived case (provenance `derived`, with a note). |
| `mockpack import-har <connector> <file.har> --operation O --case C` | import one capture as one case. |
| `mockpack export-har <connector> [--out F]` | export the pack as HAR 1.2. |
| `mockpack check <connector>` or `--all` | validate every stub and replay every case through its operation. |
| `mockpack coverage <connector>` or `--all` | per-operation table: success and error-class provenance. |
| `mockpack serve <connector>... [--port N] [--cert C --key K]` | one server for every named pack. |

`<connector>` is any folder holding `package/**/info.json`, for example `content/connectors/<slug>`.

### Recording a connector

1. `mockpack init` and pick the auth profile in `pack.json` (see Auth profiles).
2. Write `tests/mockpack/recording.json`: connector config (`$env:NAME` values come from the env file, never
   from the repo), and one entry per case with operation, case, kind, variant, read_only and params.
3. `mockpack record <connector> --env-file <local-only file> --dry-run`, then without `--dry-run`.
4. `mockpack check <connector>`, then `soarshelf grade --content content` to see the coverage.

Writes to the vendor are refused unless the plan marks the case `read_only: false` and `--allow-writes` is
given. Recording never prints secret values; env values are replaced with `<env>` in any message.

### Sanitizing (what the stubs never keep)

Before a stub is written the recorder replaces, with stable placeholders:

- bearer and JWT tokens, client secrets, passwords, assertions and codes (`REDACTED`, including in form-encoded
  bodies and query strings);
- tenant ids and GUIDs become deterministic UUIDs; well-known public Microsoft GUIDs are kept;
- email addresses become `user-<hash>@example.com`; tenant hosts (`*.onmicrosoft.com`, `*.sharepoint.com`)
  become `t<hash>.example.com`;
- private and lab IP addresses become `198.51.100.x`; public IPs are kept only for `data_class: public`;
- capture timestamps inside responses become `1970-01-01T00:00:00`.

The write is refused (nothing written) if any value from the environment or plan survives, or a leak pattern
matches. Review the diff before committing; mocks are public. Do not add customer or lab names, lab hosts,
credentials or capture dates to a pack by hand.

## Auth profiles

`pack.json` names one profile: `"auth": {"profile": "...", "options": {...}}`.

| Profile | Serves | Options |
|---|---|---|
| `none` | no sign-in; every request is answered from stubs | |
| `oauth2` | token endpoint (client secret, certificate assertion, refresh token), OIDC discovery, JWKS, device-code start | `roles` (list, `*` = all), `claims` (merged into tokens), `bad_secret`, `lifetime`, `token_suffixes` |
| `static-bearer` | rejects a request without the configured bearer | `token` |
| `api-key` | rejects a request without the key in a header | `header`, `key` |
| `basic` | HTTP Basic | `username`, `password` |
| `hmac` | body signature in a header | `header`, `secret` |
| `session-cookie` | login returns a cookie; API needs it | `login_path`, `cookie` |

Tokens are unsigned, JWT-shaped and carry the configured claims and roles. Nothing is verified
cryptographically: this is a test double, not an identity provider. A client secret equal to `bad_secret`
returns `401 invalid_client`.

Permissions: `permissions` in `pack.json` is a list of `{method, path_prefix, required}`. A request whose
credential lacks `required` gets `403` with "Missing permission: <required>", so a connector's permission
error path can be exercised.

Mounts: `mounts` lists path prefixes a connector adds for one vendor service (for example `/login` for a
sign-in host). They are stripped before matching; the unstripped path is matched too.

## Base-URL convention (connector side)

A connector reaches the mock through a config field, never a hosts-file or certificate trick. The convention:

- one config field per vendor host the connector calls (for example `graph_host`, `authority_host`,
  `feed_base_url`), with a default equal to today's public host, so behaviour is unchanged when the field is
  left alone;
- the connector accepts plain `http` only for loopback hosts (`127.0.0.1`, `localhost`); every other host must
  be `https`;
- the field's description in `info.json` notes that pointing it at a loopback mock is for testing.

Pack URLs are `http(s)://<host>:<port>/<pack>/...`. For example, the Graph connector's `graph_host` takes
`127.0.0.1:<port>/microsoft-graph-generic-v2` and its `authority_host` takes the same server with the
`/<pack>` path. Mocks are not reached through any public host.

## Grader signals

`soarshelf grade` scores response mocks for every connector: per operation, a success mock (6 points) and an
error-class mock (4 points); recorded earns full credit, derived half. Gaps are printed as "N of M operations
have no response mock: ..." and the report shows success and error-class counts. `--min-mocks PCT` (off by
default) is an opt-in floor for changed connectors. See `docs/RUBRIC.md`.

## Deploying the server (svc-01)

`pipeline/deploy/mockpack.service` runs `mockpack serve` as a systemd unit with a placeholder service user,
loopback by default, the packs read-only from a mocks directory, and no container runtime. See
`pipeline/deploy/README.md`.

## Not yet built

- State store: data-backed create, read, update and delete over requests (for example block an address,
  then a list call shows it; unblock removes it). Planned as a documented extension next to the stubs, in
  separate files, so the static part stays plain WireMock.
- Web view: a single-page UI served by the same server, showing collections, change history and the request
  log. Planned as a generic, schema-driven UI with no per-product code.
- Packs beyond Microsoft (ServiceNow, FortiGate, Arctic Wolf) as the non-Microsoft proofs.
- Certificate-assertion sign-in is not exercised by a live recording (the loopback path supports client secret).
- Human sign-in flows (`complete_device_login`, `complete_auth_login`) cannot be recorded without a person;
  they stay gaps.
