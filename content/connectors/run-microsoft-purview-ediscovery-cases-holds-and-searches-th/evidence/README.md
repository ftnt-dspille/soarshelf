# Microsoft Purview eDiscovery v2: evidence

## Status (connector 2.0.2)

The sample collection "Sample - Microsoft Purview eDiscovery" ships with 2.0.2: nine jobs that
use all 38 operations (see `docs/use-cases.md` in the connector source). Their live proof is
not in this folder yet:

- Not yet run on a FortiSOAR box. A lab box needs a trusted path to Microsoft's sign-in endpoint
  before the connector's health check passes (see the connector README, "Lab networks").
- No SOAR run pictures and no Purview portal pictures for the nine jobs. The plan is, for each
  job, a working run and a refused run, each with a run-graph picture and the summary step's
  OUTPUT picture, plus the Purview-side picture of what the job did (the case, its custodians and
  hold, the search and its statistics, the export, the purge operation, the closed state).

## Pictures in this folder

The three pictures below come from the earlier 2.0.1 sample, a mock-based playbook
("EDiscovery Multi Mailbox Search and Triage") that is not in the 2.0.2 package. They show the
connector running in SOAR. They are not proof of the 2.0.2 jobs.

![Microsoft Purview eDiscovery v2 configuration with the lab configuration selected](purview-01-configuration.png)

![EDiscovery Multi Mailbox Search and Triage run, finished, in the executed logs](purview-04-usecase-run.png)

The OUTPUT pane of the Create Search step: the search-creation response from that run.

![Create Search step output](purview-05-step-output.png)
