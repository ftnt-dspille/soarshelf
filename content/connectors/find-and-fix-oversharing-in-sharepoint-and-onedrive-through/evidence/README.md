# Microsoft SharePoint and OneDrive v2: live evidence

The SharePoint connector ran a file quarantine round trip. It uploaded a seed file to a quarantine site, read the copy back and logged a content read-back mismatch. The sharing-link, revocation and delete steps are skipped in that run, so no further action is claimed.

![SharePoint and OneDrive v2 configuration with the lab site selected](sharepoint-01-configuration.png)

![SharePoint - File quarantine round trip run, finished, in the executed logs](sharepoint-04-usecase-run.png)

The OUTPUT pane of the Upload To Quarantine step: the live upload response.

![Upload To Quarantine step output](sharepoint-05-step-output.png)
