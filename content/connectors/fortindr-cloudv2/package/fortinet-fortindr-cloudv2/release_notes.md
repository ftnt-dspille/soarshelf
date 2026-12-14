## What's New in 1.2.15

- 23 use-case playbooks in four sample collections (Investigation, Evidence, Sensors and Posture, Tuning and Response), run against a live FortiNDR Cloud tenant. They chain operations the way an analyst does: attach detection events or a covering packet capture to the alert, build a "real or noise" context pack, mute or exclude noisy devices and undo it, blacklist-track an IP, annotate entities, check sensor and telemetry health, report detection posture, review and disable a rule, hunt other devices that hit the same detection, close out an investigation, and find Shadow AI hits.
- Screenshots in the package are smaller (256 colours) so the package imports on a FortiSOAR appliance.

## What's New in 1.2.14

- Two use-case playbooks ship in the package, run against a live FortiNDR Cloud tenant: "Hunt: Open NDR Investigation for Alert" (opens an investigation, runs an activity query on the alert's source IP, adds a note) and "Enrich: NDR Entity Intel and Device History for Alert" (entity summary, tracking, passive DNS, sensor and other detections, in one alert comment).
- New pictures of how ingested detections look in FortiSOC: the alert list with Alert Types, the formatted description card and the mapped alert fields.

## What's New in 1.2.13

- Alert description card is built around FortiSOC's "View More" clip, which cuts a description at about 400 characters of visible text. Title, severity, category, confidence, MITRE technique, detection facts and the indicator table now all sit inside that first part, so the collapsed view is a complete triage summary and the cut lands in the rule explanation text.
- Detection is more compact: empty hostname and user rows are left out, first and last seen share one line, and timestamps drop the microseconds. The rule explanation and the Next Steps list follow side by side. The multi-column text flow is gone.

## What's New in 1.2.12

- Alert description card: the Indicators table is sized to its content instead of stretching across the card. Next Steps now sits beside Indicators, and the rule explanation runs full width below in columns of about 420px, so wide screens have no large empty areas. Everything still wraps to a single column on a narrow window.

## What's New in 1.2.11

- The alert description card uses the full width: Detection beside Indicators, and the rule explanation beside its Next Steps list. The columns wrap under each other on a narrow window. MITRE techniques moved up beside the severity and category pills, and the FortiNDR Cloud link sits in the title row.

## What's New in 1.2.10

- Ingested alerts now carry a formatted description: an inline-styled card with severity, category and confidence, a detection table (device, hostname, user, sensor, events, first and last seen), MITRE ATT&CK technique links, an indicator table, the rule explanation with its next steps as a list, and a link to the detection in FortiNDR Cloud. The plain-text form is kept in `description_text`.
- Ingestion maps many more alert fields: host name, user, destination IP and domain, URL, rule name, category, occurrence count, first seen, last seen, detection date, reporting sensor, information URL and source tool, and sets the Alert Type from the rule category (Command and Control, Lateral Movement, Data Exfiltration, Malware, Reconnaissance, Policy Violation; otherwise Other / Unknown).
- The connector classifies every mapped value; the ingestion playbook remains a plain 1:1 field map.

## What's New in 1.2.9

- Find AI Service Hits returns `username` and `hostname` (from the first hit that has them). FortiNDR-ingested alert records leave userName and hostName empty; the user and host are in the detection, so the Shadow AI playbook now takes them from this operation.

## What's New in 1.2.8

- New operation: Find AI Service Hits (`find_ai_service_hits`). Lists a device's detections that match an AI service (a rule name or category naming a generative-AI service, or an indicator on an AI service domain). Used by the Shadow AI use case. Classification runs in the connector (`classify_ai_hits`); the playbook only reads `hit_count` and `hits`.
- No change to the existing operations, the ingestion playbooks or the configuration.

## What's New in 1.2.7

- Version bump only (install-flow proof). The runtime and the ingestion playbooks are unchanged apart from the version stamp. 1.2.7 was installed on the test box from the source folder, which replaced 1.2.6 in place: one version on the box, the configuration and the Data Ingestion list kept.

## What's New in 1.2.6

- Data Ingestion: the connector appears in the Data Ingestion list again. The cause was a republish, which strips the ingestion flag from the installed record. This release was installed from its bundle, and the README now says to install by upload.
- Lint: the three update operations for muted and excluded devices (Update Rule Muted Device, Update Muted Device, Update Excluded Device) now send `account_uuid` in the request body when it is set, as the create operations do. A blank value is not sent.
- The ingestion playbooks are regenerated with the 1.2.6 version stamp.

## What's New in 1.2.5

- Documentation: the package README covers configuration, every operation group, the Data Ingestion setup and field mapping, the three use cases and their prerequisites, the dropdowns and the known limits.
- Feature pictures in `images/` show the configuration, the operation list, the ingestion settings, ingested alerts, a use-case playbook and an alert record.
- The connector runtime is unchanged from 1.2.4 apart from the fix below. The ingestion playbooks are regenerated with the 1.2.5 version stamp.

## What's Fixed in 1.2.5

- Get Detection Alerts: `max_results` is applied when the first page is shorter than the page size. Before, a window with fewer detections than the page size ignored the cap (the 1000-record wizard cap was unaffected).

## What's New in 1.2.4 (continued)

- Dropdowns: rule, sensor, investigation, playbook, subscription and muted-device parameters now pick from live lists (hidden `list_*_options` sources). Picked values are sent as the bare id.
- Output schemas: every operation declares an output schema (19 from captured responses; 45 write operations carry the generic message envelope until their live response is captured).
- Input checks: detection-alert `max_results` and `page_size` reject non-numeric values with a clear error.
- Test suite: contract table for every operation, schema and picker checks, use-case paths UC1-UC3, read-only live suite (skipped without credentials), release hygiene guard, coverage measured at 92 percent.

## What's Fixed (continued)

- Sensor and investigation write bodies follow the reference (see the earlier fixes above).
- Unknown operation names return a clear error; the execute log line names the operation.
- Use-case playbooks render a missing source IP as empty, so a contain action is not attempted on an alert without an IP.

#### What's New in 1.2.4

- Data Ingestion redesigned. The shipped per-rule loop (which mapped every alert from `rules[0]`) is replaced by the three-playbook ingestion chain. Fetch calls one operation, **Get Detection Alerts**, with the window, the detection-status filter and the cap. The operation pages FortiNDR, joins each detection to its own rule, normalises the filter values, and prepares FortiSOAR-ready alert fields (name, severity, status, description, MITRE ids). Create Record is a plain field map, upserted on the detection uuid, with status set on create only so analyst triage is never reset.
- Get Detection Alerts: `max_results` is now a text field (matches the wizard's setting type); the sort field is `first_seen` (the FortiNDR detections API rejects `created`).

#### What's Fixed

- Investigation API host: the region host is `investigation.icebrg.io` (US) and `investigation.eu.fortindr.forticloud.com` (EU). The 1.2.3 hosts (`investigations.*`) do not resolve, so every Investigation operation failed.
- Get Sensor History no longer sends `account_uuid` (the history endpoint rejects it).
- List Playbooks no longer sends `account_uuid`; it takes search, sort, paging parameters.
- Get Rules By UUID sends the bare UUID array the bulk endpoint expects.
- Bulk Get IP Tracking sends `entities: [{ip}]` instead of a flat field.
- Verified live against the FortiNDR Cloud API: Get Sensors, Get Detections, Get Detection Alerts, Get Telemetry, Get Entity, Get Annotations, Get Investigation, List Investigations, Get Playbook, Get Rules.

#### What's New in 1.2.3

Added 61 typed operations covering the gaps vs the official 2025 FortiNDR Cloud API:
- Detection response: Mute/Unmute Detection.
- Rule tuning: Create/Update/Delete Rule, Enable/Disable/Share Rule, Mute/Unmute Rule for Account, rule muted-devices CRUD, Get Rules By UUID.
- Counts: active-detection, detected/resolved, per-rule device and event counts.
- Devices: muted-devices and excluded-devices CRUD.
- Subscriptions: list/create/update/delete/enable/disable.
- Entity: IP blacklist CRUD, bulk IP tracking, annotated entities/values.
- Sensor: history, update, add/remove tags.
- Investigation API: investigations CRUD + status + bulk read, queries (run an NDR hunt), notes, playbooks list/add/remove.

Write operations accept any additional documented field via the `additional_fields` JSON input.
Note: the Investigations region host was corrected in 1.2.4 (see that section).

#### What's New in 1.2.2

- Added operation **Get Detection Alerts (Enriched for Ingestion)** (`get_detection_alerts`): one paged, windowed pull that joins every detection to its OWN detection rule by `rule_uuid` (never `rules[0]`) and flattens `indicators[]` into `{type, value}`. Returns rule name/category/severity/confidence/description, both MITRE ATT&CK ids, host/user/device, counts and seen-times, ready for a 1:1 Data Ingestion alert mapping.

#### What's Fixed

- Get Detection Rules List, Get Detections List, Get Detection Rule Indicators and the event/sensor operations no longer fail with `'list' object has no attribute 'lower'` when Severity, Confidence, Status, Include or Interval arrive as a list (the Data Ingestion settings pass multiselect lists). Strings, lists and nested lists are all accepted.

#### The following enhancements have been made to the Fortinet FortiNDR Cloud connector in version 1.2.0:

- Added the following new actions:
    - Add Annotation
    - Retrieve Annotations
    - Modify Annotation
    - Delete Annotation
    - Retrieve Annotation for Entities
    - Add or Replace Entities to Annotation
    - Execute an API Request
- The API currently does not support multiple values for the parameters `Severity`, `Confidence`, and `Category` in the action `Get Detection Rules List`.