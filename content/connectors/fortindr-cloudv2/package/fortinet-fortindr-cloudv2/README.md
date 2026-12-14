# Fortinet FortiNDR Cloud v2 connector for FortiSOAR

Connect FortiSOAR to FortiNDR Cloud. The connector reads detections, rules, sensors,
telemetry and entity intelligence, changes rules and devices, runs investigations, and can
bring FortiNDR detections into FortiSOAR as alerts on a schedule.

## What you can do

- **Ingest detections as alerts.** A Data Ingestion wizard setup pulls FortiNDR detections
  into the Alerts module. Each detection becomes one alert, with its own rule name, severity,
  MITRE ATT&CK IDs, device IP and indicators.
- **Investigate.** Look up detections, detection events, rule details, sensors, telemetry,
  entity summaries and passive DNS. Download or stop PCAP tasks.
- **Tune rules and devices.** Mute or unmute detections, create, update, enable, disable and
  share rules, and manage muted and excluded devices, the IP blacklist and subscriptions.
- **Work in investigations.** Create investigations, run queries, add notes and playbooks, and
  read results in bulk.
- **Annotate.** Add, read, change and remove annotations on entities.
- **Call any endpoint.** Execute an API Request reaches any FortiNDR Cloud endpoint the typed
  operations do not cover.

## Before you start

You need:

- A FortiNDR Cloud API key, with access to the account you want to use.
- The account UUID of that account.
- The region your FortiNDR Cloud tenant runs in (US or EU).

## Configure the connector

Create a configuration under **Connectors**, then fill in:

| Field | What to enter |
|---|---|
| Cloud Region | **US Region** or **EU Region**, matching your tenant. |
| API Key | Your FortiNDR Cloud API key. The field is masked in FortiSOAR. |
| Account UUID | The account the operations act on. Used as the default for list and create calls. |
| Verify SSL | Leave on unless your network inspects TLS. |

Run the health check. The configuration shows **Available** when the key and account work.

## Operations

Each operation has a title and a short description in FortiSOAR. The full list of endpoints
and how each one maps to an operation is in `API_COVERAGE.md` in the source repository.

| Group | Operations |
|---|---|
| Detections | Get Detections List, Get Detection Alerts (Enriched for Ingestion), Get Detection Events, Get Devices with Detection, Resolve Detection, Mute Detection, Unmute Detection |
| Rules | Get Detection Rules List, Get Detection Rule Details, Get Detection Rule Events List, Get Detection Rule Indicators, Get Rules By UUID, Create Rule, Update Rule, Delete Rule, Enable Rule, Disable Rule, Share Rule, Mute Rule For Account, Unmute Rule For Account |
| Rule counts | Get Active Detection Counts, Get Detected Resolved Counts, Get Rule Device Counts, Get Rule Event Counts |
| Rule muted devices | Get Rule Muted Devices, Create Rule Muted Device, Update Rule Muted Device, Delete Rule Muted Device |
| Muted and excluded devices | List Muted Devices, Get Muted Device, Create Muted Device, Update Muted Device, Delete Muted Device, List Excluded Devices, Get Excluded Device, Create Excluded Device, Update Excluded Device, Delete Excluded Device |
| Subscriptions | List Subscriptions, Create Subscription, Update Subscription, Delete Subscription, Enable Subscription, Disable Subscription |
| Entities and IP | Get Entity Tracking, Get Entity Summary, Get Passive DNS Details, Bulk Get IP Tracking, Get IP Blacklist, Add IP Blacklist, Update IP Blacklist, Delete IP Blacklist |
| Annotations | Add Annotation, Retrieve Annotations, Modify Annotation, Delete Annotation, Retrieve Annotation for Entities, Add or Replace Entities to Annotation, Get Annotated Entities, Get Annotated Values |
| Sensors and telemetry | Get Sensors List, Update Sensor, Add Sensor Tag, Delete Sensor Tag, Get Sensor History, Get Telemetry Events, Get Telemetry Bandwidth, Get Telemetry Packetstats |
| PCAP tasks | Get PCAP Tasks, Download PCAP Task File, Terminate PCAP Task, Delete PCAP Task |
| Investigations | List Investigations, Get Investigation, Create Investigation, Update Investigation, Update Investigation Status, Delete Investigation, Bulk Read Investigations, Create Investigation Query, Delete Investigation Query, Add Investigation Note, Delete Investigation Note |
| Playbooks | List Playbooks, Get Playbook, Add Investigation Playbook, Delete Investigation Playbook |
| Generic | Execute an API Request |

## Dropdowns

Where an operation takes a rule, sensor, investigation, playbook, subscription or muted
device, the field is a dropdown. It lists the items in your account. Pick one and the
connector uses its ID. You can still type an ID directly.

## Data ingestion

FortiNDR Cloud detections reach FortiSOAR through the **Data Ingestion** wizard. Choose the
FortiNDR Cloud v2 connector, its configuration, and the Get Detection Alerts operation.

### Settings

| Setting | Default | Meaning |
|---|---|---|
| Detection Status | active | Which detections to ingest: **active**, **resolved**, or both. |
| Backfill | 7 days | How far back the first run reaches. Later runs start where the last one stopped. |
| Maximum records per run | 1000 | The most detections one run fetches. If a window holds more, the run keeps the first 1000 and the watermark still moves on, so the rest of that window is not ingested. Shorten the schedule interval or raise the cap if you see this. |
| Lag | 5 minutes | Detections created in the last five minutes are left for the next run, so none are missed while FortiNDR is still writing them. |

### How a detection becomes an alert

Each detection is one alert. The connector joins every detection to its own rule before
anything reaches FortiSOAR, so each alert shows the right rule.

| Alert field | Filled from |
|---|---|
| Name | The detection's alert name (the rule name). |
| Source | **Fortinet FortiNDR Cloud v2**. |
| Source ID | The detection UUID. Re-reading a detection updates its alert, so nothing is duplicated. |
| Severity | Critical, High, Medium or Low from the rule. Anything else becomes Medium. |
| Status | Open for active detections, Closed for resolved ones. Set when the alert is created and not changed afterwards, so an analyst's triage stays. |
| Source IP | The device IP. |
| MITRE ATT&CK ID | The rule's ATT&CK technique IDs. |
| Description | The rule description with the detection's confidence, category, host, user, event count, first and last seen times, and its indicators. |
| Source data | The detection record as FortiNDR returned it. |

The watermark moves forward only after the alerts are written. If a run fails part way,
the next run reads the same window again.

## Use cases

The package ships 23 playbooks in four sample collections, each started from an alert's Execute menu
(one is schedulable). They use the connector's default configuration, so set your FortiNDR Cloud
configuration as the default first. Clone a playbook before you edit it: a connector upgrade re-imports
the sample collections.

**Investigation.** Hunt: open an NDR investigation for the alert's IP and add a note. Enrich: entity
summary, tracking, passive DNS, sensor and other detections in one comment.

**Evidence and triage.**
- Attach the detection's events to the alert as a JSON file.
- Find a packet capture that covers the alert and attach it, or say which sensor to capture on. Starting a capture is not an operation of this connector.
- A context pack that answers "real or noise": rule details, how noisy the rule is, how many devices it hit, who else hit it.
- Resolve the detection in FortiNDR when you close the alert.

**Tuning and response.** Each has an undo.
- Mute a noisy device for one rule, or exclude a scanner or test device.
- Mute or unmute a detection.
- Add an IP to the NDR IP blacklist tracking, or remove it.
- Label the alert's entities with an annotation, or remove it.

**Sensors and posture.**
- Sensor and telemetry health, including a scheduled version that raises an alert only when a sensor is unhealthy.
- A detection posture report.
- Review a rule from an alert (keep, tune or disable) and re-enable it.
- Hunt the other devices that triggered the same detection.
- Close out an investigation.
- Find Shadow AI service hits for the alert's device.

The playbook-by-playbook description (chain of operations, inputs, branches and what was run on a live tenant) is in the repository under `use_cases/`.

## Pictures

![The connector's Configurations tab, with the region, API token and verify SSL fields (the account UUID is masked)](images/01-configuration.png)

![The Data Ingestion wizard for the connector, opened from its Settings link on the Data Ingestion page, at its Start step](images/03-ingestion.png)

![The connector's Actions and Playbooks tab, listing the FortiNDR Cloud v2 operations](images/02-operations.png)

![The Alerts list after an ingestion pull: one alert per detection, named after the device and rule, with the severity, an Alert Type set from the rule category (Malware, Command and Control, Data Exfiltration, Reconnaissance, Policy Violation) and the source](images/04-ingested-alerts.png)

![An ingested FortiNDR alert: the formatted description card with severity, category, confidence and MITRE technique, the detection facts, the indicator table and the start of the rule explanation](images/05-alert-record.png)

![The same alert further down: Type and MITRE technique, source IP and tool, destination IP, category, first and last seen, occurrence count, reporting sensor, rule name and URL, each in its own FortiSOAR field](images/07-alert-fields.png)

![The Hunt use case on the canvas: a manual start, a decision on the alert's IP and the account UUID, then create investigation, run activity query and add note, with a note on every step](images/06-use-case.png)

![The Enrich use case on the canvas: a decision on the alert's device IP, then entity summary, tracking, passive DNS, sensor and detections lookups](images/08-use-case-enrich.png)

![An alert after the Enrich playbook ran: one comment with first and last seen, hostname, MAC and vendor, passive DNS names, the reporting sensor and the other detections on the device](images/09-enrich-result.png)

![The Tuning and Response sample collection on the appliance: nine playbooks, each tune or respond action next to its undo](images/11-playbook-collections.png)

![An alert after the Evidence and Triage playbooks ran: one comment attaches the detection events as a file, another is the context pack with the rule, how noisy it is and the entity summary](images/10-context-pack-result.png)

## Known limits

- **Tenant on alerts.** Ingested alerts do not set a tenant. On a multi-tenant FortiSOAR,
  check the tenant of the ingested alerts before you rely on them.
- **PCAP download.** The download operation returns the file as an attachment. A successful
  download has not been run against a tenant that holds a finished PCAP, so check the first
  one you fetch.
- **Investigation creation.** The response shape of Create Investigation was not captured
  live. The hunt use case reads the new investigation's UUID from it, so check the first run.
- **Sensor update.** Update Sensor is part of the reference but has not been run against a tenant.
- **Install by file, not by republish.** A FortiSOAR republish (the dev-workspace publish) drops the
  connector's `publisher`, `cs_approved` and `ingestion_supported` from its installed record. The connector then
  disappears from the Data Ingestion list. Install a new version by uploading its `.tgz` bundle, and
  check that the connector shows in the Data Ingestion list after each install.

