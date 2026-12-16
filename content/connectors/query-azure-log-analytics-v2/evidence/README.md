# Azure Log Analytics v2: live evidence

The Log Analytics connector runs KQL hunts against a workspace. The Failed Sign-in Hunt found no rows in its window, so the run took the no-rows branch and the query-save step was skipped.

![Azure Log Analytics configuration with the lab configuration selected](log-analytics-01-configuration.png)

![Failed Sign-in Hunt run, finished, in the executed logs](log-analytics-04-usecase-run.png)

The OUTPUT pane of the Run Hunt step: the response the workspace returned.

![Run Hunt step output](log-analytics-05-step-output.png)
