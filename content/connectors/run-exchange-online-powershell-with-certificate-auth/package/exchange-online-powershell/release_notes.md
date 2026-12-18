# Release notes

## 1.1.0

Typed operations for the common Exchange Online tasks, plus the free-form operation.

- Added 28 typed operations: mailbox get and statistics, mailbox permissions (Full Access, Send As,
  Send on Behalf) get, add and remove, mailbox forwarding get and clear, inbox rules get, disable
  and remove, mail flow rules get and enable or disable, message trace, quarantine list, release and
  delete, distribution groups and members get, add and remove, litigation hold, unified audit log
  search, mailbox auditing status, tenant allow/block list get, block and unblock sender, accepted
  domains and mail flow connectors.
- Every typed operation validates its inputs first and passes them to PowerShell as data (a JSON
  parameter block), never as text in the script. Write operations read the object back and return
  it as `readBack`, or as a `memberPresent`, `status` or `removed` field.
- Vendor and module errors are raised verbatim.
- `execute_powershell_command` keeps its behaviour (any PowerShell text) and now carries a high-risk
  warning in its description and in the README.
- Configuration: removed the hard-coded `nginx` user, module directory and Rocky comment. Added
  optional **PowerShell Path**, **PowerShell Module Path** and **Timeout (seconds)**. **Tenant ID**
  is now used: it is the Organization when the Organization field is blank, and it is validated as a
  GUID when set. **Organization** is no longer required on its own.
- App ID and Certificate Path are validated before any PowerShell runs.
- Health check: checks the configuration, signs in, and runs `Get-AcceptedDomain`.
- Playbooks: seven use-case playbooks in **Sample - Exchange Online** (built from
  `playbooks/playbooks.yaml` with fsrpb).
- README: setup from nothing, configuration fields, a permission table for every operation.

Live status for 1.1.0:

- Live tested: install on a FortiSOAR lab appliance without a release (29 operations listed);
  PowerShell 7.7.1 and ExchangeOnlineManagement 3.11.1 installed for all users; configuration
  checks; validation refusals (bad identity, bad enum) through the connector; a typed operation
  reaches `Connect-ExchangeOnline`, which fails with the module error verbatim.
- Not live tested: any successful Exchange Online call. The lab appliance could not reach
  `login.microsoftonline.com`, and there is no Entra app, certificate or Exchange role assignment
  for the test tenant yet. Permission basis is "inferred" for every operation.
- Playbooks: validated offline only (fsrpb validate, compile and graph). Not run live.

## 1.0.3

- Previous release: single free-form operation `execute_powershell_command`, certificate sign-in,
  hard-coded `nginx` user and module path. No README, no playbooks.
