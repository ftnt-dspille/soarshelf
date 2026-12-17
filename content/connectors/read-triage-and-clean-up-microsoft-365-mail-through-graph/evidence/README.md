# Microsoft Graph Mail v2: live evidence

The Graph Mail connector ingests reported messages as `Phishing` alerts. The phishing report triage playbook reads the reported message from the mailbox.

The lab keeps ingestion schedules off, so the Data Ingestion picture shows the wizard and schedule state, not a running timer.

![Microsoft Graph Mail v2 configuration with the lab configuration selected](graph-mail-01-configuration.png)

![Data Ingestion row with the wizard link and schedule state](graph-mail-02-ingestion.png)

The OUTPUT pane of the Fetch Reported Message step. It shows the reported message as the connector fetched it. The message triaged clean in this run, so no quarantine move is shown.

![Phishing report triage run, Fetch Reported Message step output](graph-mail-05-step-output.png)
