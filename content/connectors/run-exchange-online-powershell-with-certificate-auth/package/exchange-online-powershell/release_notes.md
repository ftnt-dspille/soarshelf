# Release notes

## 1.0.4

- Documentation only; no code or behavior change. This connector has no base-URL override: it runs commands through PowerShell (`pwsh`) and the Exchange Online module, which signs in and calls Exchange itself with a certificate, so the connector never makes an HTTP call it could redirect to a mock server. To demo or test playbooks that use it, replace the connector with a stub that returns recorded output.
