# Microsoft Entra ID v2: live evidence

The Entra ID connector ingests Identity Protection risk events as FortiSOAR alerts. The Data Ingestion page lists no row for this connector, so the configuration and the run are the ingest-side evidence.

The Respond to Compromised User Report playbook lists risky users, asks an analyst to approve containment, and revokes sessions only when the analyst approves. In the captured run the analyst declined containment, so no session revoke is shown.

![Microsoft Entra ID v2 configuration with the lab configuration selected](entra-01-configuration.png)

![Respond to Compromised User Report run, finished, in the executed logs](entra-04-usecase-run.png)

The OUTPUT pane of the List Risky Users step: the live risky-user list the connector read.

![List Risky Users step output](entra-05-step-output.png)
