# Microsoft Defender for Office 365 v2: live evidence

The Defender for Office 365 connector ingests alerts with the mapped `Suspicious Email` type. The office alert triage playbook finds office alerts in its window and works them.

![Microsoft Defender for Office 365 v2 configuration with the lab configuration selected](dfo-01-configuration.png)

![Data Ingestion row with the wizard link and schedule state](dfo-02-ingestion.png)

One Defender for Office 365 alert with the mapped `Suspicious Email` type and its vendor-following status.

![Defender for Office 365 alert as a FortiSOAR alert](dfo-03-ingested-alert.png)

![Defender O365 - Office alert triage run, finished, in the executed logs](dfo-04-usecase-run.png)

The OUTPUT pane of the Find Office Alerts step. The window held no office alerts in this run, so the no-alerts branch was taken.

![Find Office Alerts step output with no alerts](dfo-05-step-output.png)
