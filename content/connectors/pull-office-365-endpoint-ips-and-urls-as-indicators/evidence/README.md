# Microsoft Office 365 Feed v2: live evidence

The Office 365 Feed connector syncs the Microsoft 365 endpoint allow list as indicators. Its incremental indicator pull playbook fetches the feed from the stored watermark.

In the captured run the feed was already up to date, so the up-to-date branch ran and no new indicators are claimed.

![Microsoft Office 365 Feed v2 configuration with the lab configuration selected](o365-feed-01-configuration.png)

![Data Ingestion row for the allow-list sync collection, with the wizard link and schedule state](o365-feed-02-ingestion.png)

![Office 365 feed - Incremental indicator pull run, finished, in the executed logs](o365-feed-04-usecase-run.png)

The OUTPUT pane of the Fetch Indicators step: the live feed response at the run's watermark.

![Fetch Indicators step output](o365-feed-05-step-output.png)
