# Microsoft 365 Defender v2: live evidence

The Defender v2 connector ingests Microsoft 365 Defender incidents as FortiSOAR alerts. The source ID keeps its `m365d-` prefix. The Triage Defender Incident to Response playbook works an incident from that alert.

The pictures below come from a FortiSOAR lab: the connector's configuration, its Data Ingestion row, one ingested incident, and the playbook's executed run.

![Microsoft 365 Defender v2 configuration with the lab configuration selected](defender-01-configuration.png)

![Data Ingestion row with the wizard link and schedule state](defender-02-ingestion.png)

![A migrated incident as a FortiSOAR alert, with source ID m365d-42](defender-03-ingested-alert.png)

![Triage Defender Incident to Response run, finished, in the executed logs](defender-04-usecase-run.png)
