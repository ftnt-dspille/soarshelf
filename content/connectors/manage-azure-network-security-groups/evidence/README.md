# Azure Network Security Group v2: live evidence

The NSG connector runs a full write round trip. The NSG Provision and Retire playbook creates a test network security group, reads it back and deletes it. Each leg is marked finished in the run's step records.

![Azure Network Security Group v2 configuration with the lab configuration selected](nsg-01-configuration.png)

![NSG Provision and Retire run, finished, in the executed logs](nsg-04-usecase-run.png)

The OUTPUT pane of the Create Test NSG step: the live provisioning response for the new test group.

![Create Test NSG step output](nsg-05-step-output.png)
