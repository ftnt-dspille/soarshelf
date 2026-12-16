# Microsoft Sentinel v2: live evidence

The Sentinel v2 connector ingests Sentinel incidents as FortiSOAR alerts with their mapped type and status and a `sentinel-` source identifier. Two Sentinel installs share the tile title in FortiSOAR. The pictures show the v2 install, which carries the configuration.

![Microsoft Sentinel v2 configuration with the lab configuration selected](sentinel-01-configuration.png)

![Data Ingestion row for the v2 install, with the wizard link and schedule state](sentinel-02-ingestion.png)

![One Sentinel incident as a FortiSOAR alert, with its sentinel- source identifier](sentinel-03-ingested-alert.png)

![Sentinel Incident Triage run, finished, in the executed logs](sentinel-04-usecase-run.png)

The OUTPUT pane of the Comment With Bookmarks step: the incident comment the connector created, with its bookmark references.

![Comment With Bookmarks step output](sentinel-05-step-output.png)
