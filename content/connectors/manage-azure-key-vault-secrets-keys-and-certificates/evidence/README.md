# Azure Key Vault v2: live evidence

The Key Vault connector reads certificate metadata. The KV Certificate Inventory playbook is the run shown. The secret-rotation runs in the lab carried errors, so no rotation is claimed here.

![KV Certificate Inventory run, finished, in the executed logs](key-vault-04-usecase-run.png)

The OUTPUT pane of the List Certificates step: the live certificate metadata the connector read.

![List Certificates step output](key-vault-05-step-output.png)
