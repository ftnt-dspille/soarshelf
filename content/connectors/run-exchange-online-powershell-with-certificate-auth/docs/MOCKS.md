# Offline mocks: a fake pwsh with recorded output

The connector talks to Exchange Online by starting `pwsh` and reading one `EXO_RESULT:` JSON line from its output.
`tests/mockpack/pwsh/` replaces `pwsh` with a small script that answers from recorded fixtures, so every typed
operation, the health check and the free-form operation run with no tenant, no network and no
ExchangeOnlineManagement module. Use it to demo the connector, to test playbooks, or to grade it.

## Run it

Set the connector configuration field **PowerShell Path** to the fake:

```
<repo>/content/connectors/run-exchange-online-powershell-with-certificate-auth/tests/mockpack/pwsh/bin/pwsh
```

**Certificate Path** must point at any readable file (the fake never opens it), **App ID** at any GUID, and
**Organization** at any text. Nothing leaves the machine.

Run the proof (11 tests, a few seconds):

```
python3 -m pytest content/connectors/run-exchange-online-powershell-with-certificate-auth/tests/mockpack/pwsh -q
```

## Choose a case

`FAKE_PWSH_CASE` in the environment of the process that runs the connector picks the case. The default is
`ok-normal`.

| Value | Effect |
|---|---|
| `ok-normal` (default) | Populated results. An operation with no `ok-normal` fixture, or one asked for something else, falls back to the fixture whose inputs match. |
| `ok-empty` | Operations that have an empty-result fixture return it (no rules, no quarantined mail, no groups). |
| `err-bad-certificate` | Every operation fails as when the PEM's certificate is not uploaded to the app (`AADSTS700027`). |
| `err-bad-app-id` | Every operation fails as with a wrong App ID (`AADSTS700016`). |
| `err-bad-organization` | Every operation fails as with a wrong Organization (`AADSTS90002`). |
| `err-missing-role` | The role-gated cases answer as the real tenant did (see below). |

Fixtures that depend on the input are served on their own when the call matches them, whatever the case:
`get_mailbox` for an unknown mailbox, `get_transport_rules` for an unknown rule and
`get_distribution_group_members` for an unknown group return the real "couldn't be found" error.
`search_unified_audit_log` returns the real missing-role error (Global Reader does not expose the cmdlet).

A call with no matching fixture exits 3 and says `fake pwsh: no fixture matches this call`, with the
inputs it saw. That is a gap in the recording, not a silent success. `FAKE_PWSH_LOG=<file>` appends one line per
call with the fixture used.

## What the fixtures hold

Each file in `tests/mockpack/pwsh/cases/<operation>--<case>.json` has:

- `match`: `script_contains` (a line of the operation's PowerShell body), `params` (values that must equal the
  inputs the connector passes, in the `EXO_PARAMS` JSON), `command` (the exact text of the free-form operation),
  and `global` (a sign-in error that answers any operation).
- `response`: `stdout`, `stderr` and `exit_code`, as the real run produced them. Errors keep the module's own
  text, including its terminal colour codes.
- `provenance`: `recorded` (a real run) or `derived` (see below).

The recorded mailboxes use sanitized placeholders. The main subject is `user-e99be4b7@example.com`; ask for it by that
address. Other placeholder addresses are listed in `cases/get_mailbox--ok-list.json`. The placeholders come from the
mockpack sanitizer with a private salt, so they are stable inside the files but not guessable from real values.

### Cases

| Operation | Case | Provenance |
|---|---|---|
| `execute_powershell_command` | `err-missing-role` | recorded |
| `execute_powershell_command` | `ok-normal` | recorded |
| `get_accepted_domains` | `err-bad-app-id` | recorded |
| `get_accepted_domains` | `err-bad-certificate` | recorded |
| `get_accepted_domains` | `err-bad-organization` | recorded |
| `get_accepted_domains` | `ok-normal` | recorded |
| `get_connectors` | `ok-empty` | recorded |
| `get_connectors` | `ok-normal` | derived |
| `get_distribution_group_members` | `err-not-found` | recorded |
| `get_distribution_groups` | `ok-empty` | recorded |
| `get_distribution_groups` | `ok-normal` | derived |
| `get_inbox_rules` | `ok-empty` | recorded |
| `get_inbox_rules` | `ok-forwarding` | derived |
| `get_inbox_rules` | `ok-hidden` | recorded |
| `get_mailbox` | `err-not-found` | recorded |
| `get_mailbox` | `ok-list` | recorded |
| `get_mailbox` | `ok-normal` | recorded |
| `get_mailbox_audit_status` | `ok-normal` | recorded |
| `get_mailbox_forwarding` | `ok-forwarding` | derived |
| `get_mailbox_forwarding` | `ok-normal` | recorded |
| `get_mailbox_permissions` | `ok-delegated` | derived |
| `get_mailbox_permissions` | `ok-normal` | recorded |
| `get_mailbox_statistics` | `ok-normal` | recorded |
| `get_message_trace` | `ok-normal` | recorded |
| `get_quarantine_messages` | `ok-empty` | recorded |
| `get_quarantine_messages` | `ok-normal` | derived |
| `get_tenant_block_list` | `ok-empty` | recorded |
| `get_tenant_block_list` | `ok-normal` | derived |
| `get_transport_rules` | `err-not-found` | recorded |
| `get_transport_rules` | `ok-empty` | recorded |
| `get_transport_rules` | `ok-normal` | derived |
| `health_check` | `ok-normal` | recorded |
| `search_unified_audit_log` | `err-missing-role` | recorded |

### Recorded and derived

Recorded fixtures are real outputs from Exchange Online (read-only calls, with the app holding
`Exchange.ManageAsApp` and the Global Reader directory role), sanitized. The recording tenant had no mail flow
rule, quarantined message, connector, block-list entry, distribution group, forwarding or mailbox delegation, and
nothing was created to change that. The `derived` fixtures show those states with the cmdlet's documented
properties and placeholder values only (`derive.py` writes them). Treat them as shape examples, not captures.

Write and destructive operations (add or remove permission, clear forwarding, disable or remove a rule, release
or delete quarantine, group membership, litigation hold, block and unblock) have no fixture: the recording
was read only. Calling one against the fake exits 3.

## Record again

`record.py` runs the connector's real code path against a live tenant through the real `pwsh`, keeps each call's
output, sanitizes it with the mockpack sanitizer (`mockpack.recorder.sanitize`) and runs its `assert_clean` gate
before writing a file. It reads its settings from the environment (the app id, the organization, the PEM paths, the
mailbox list, optional name rewrites, the sanitizer salt and the path to a mockpack checkout) and prints no value.
Pass `<operation>--<case>` names to redo only those cases. It never calls a write operation; the one
write-shaped probe uses `-WhatIf` and is refused by the role before it could run.

Setup for the tenant side (certificate, `Exchange.ManageAsApp`, the directory role) is in the connector README,
step 4.
