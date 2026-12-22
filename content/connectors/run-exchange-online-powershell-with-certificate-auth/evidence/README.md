# Evidence

Microsoft-side pictures of the setup the README describes, taken with docubot in the Entra admin center.
Account and tenant names are masked by the picture policy.

| Picture | Shows |
|---|---|
| `exo-certificate-uploaded.png` | App registration > Certificates & secrets: the certificate's public part uploaded (thumbprint, start and end dates). |
| `exo-api-permission-granted.png` | App registration > API permissions: Office 365 Exchange Online > `Exchange.ManageAsApp` (Application), admin consent granted. |
| `exo-directory-role-global-reader.png` | Roles & admins > Global Reader > Active assignments: the app's service principal, assignment type Direct. |

Live status: read operations were run with this setup (README table, column "Run live with Global Reader").
Write operations were not run. Recorded outputs are in `tests/mockpack/pwsh/` (see `docs/MOCKS.md`).
