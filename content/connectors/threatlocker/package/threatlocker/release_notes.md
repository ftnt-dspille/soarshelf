# 1.0.0 -- 2026-11-03

First release.

- 54 operations covering the ThreatLocker PortalAPI: computers and groups,
  maintenance mode, elevation / permit approval requests and their temporary
  approve / reject handling, the allowlist Action Log, applications, policies,
  child organizations, system audit, tags, scheduled agent actions, a generic
  Invoke ThreatLocker REST API, and normalized Action Log ingestion for
  scheduled runs.
- Two sample playbook collections ship with the connector: the Data
  Ingestion Wizard chain that pulls Action Log decisions (true denies by
  default) into upserted alerts, watermark-tracked per ingestion
  configuration, and a Use Cases collection (elevation-request decisions with
  the evidence on screen, deny-alert triage, approval-gated maintenance
  windows, and an approval-queue digest) that carries no ingestion tags so
  the wizard never mistakes it for a configuration candidate.
- Two authentication methods, matching what a ThreatLocker API user can be
  created with: a static API token, or an OAuth 2.0 client whose bearer token
  is minted on demand and cached on the configuration.
- Instance-based addressing (the single letter from the ThreatLocker portal's
  Help popover) with a custom Server URL override.
- Not yet verified against a live ThreatLocker tenant: the operation set is
  built from ThreatLocker's published swagger and API documentation and
  tested against a faithful mock. The sample playbooks are likewise compiled
  and machine-checked offline only. See COVERAGE.md for the verification
  status of each area before relying on a state-changing operation.
