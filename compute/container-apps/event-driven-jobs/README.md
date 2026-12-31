# Event-Driven Container Apps Job

This example deploys an Azure Storage Queue and an Azure Container Apps event-driven Job. The job scales from the queue length, uses a user-assigned managed identity for queue access and ACR image pulls, and sends logs to Log Analytics.

The resource flow follows Microsoft's [event-driven jobs tutorial](https://github.com/MicrosoftDocs/azure-docs/blob/main/articles/container-apps/tutorial-event-driven-jobs.md). The custom Python worker in [worker/](./worker) uses managed identity for queue access. Microsoft's tutorial sample uses a connection string and is not used unchanged by this setup.

## Architecture

Read [docs/README.md](./docs/README.md) for the system walkthrough, high-level and low-level diagrams, identity permissions, and deployment sequence. The editable Azure-icon diagrams are in [diagrams/architecture.drawio](./diagrams/architecture.drawio).

## Files

| File | Purpose |
| --- | --- |
| [foundation.bicep](./foundation.bicep) | Creates the Storage account and queue, Container Apps environment, Log Analytics workspace, ACR, managed identity, and scoped role assignments. |
| [foundation.bicepparam](./foundation.bicepparam) | Development parameters for the foundation deployment. |
| [job.bicep](./job.bicep) | Deploys the event-triggered Container Apps Job using an image already pushed to ACR. |
| [job.bicepparam](./job.bicepparam) | Development parameters for the job deployment. Replace the image placeholder before deploying. |
| [modules/](./modules) | Focused wrappers around Azure Verified Modules for resource-specific settings and outputs. |
| [worker/](./worker) | Python queue worker, dependencies, Dockerfile, and Docker build context. |
| [docs/README.md](./docs/README.md) | High-level and low-level system architecture and runtime walkthrough. |
| [diagrams/architecture.drawio](./diagrams/architecture.drawio) | Editable high-level and low-level architecture diagrams with Azure service icons. |
| [PLAN.md](./PLAN.md) | Approved architecture and implementation plan. |

## Prerequisites

- Azure CLI with Bicep available (`az bicep install` if needed).
- An existing resource group and permission to create resources and role assignments in it.
- A worker image built from [worker/](./worker) and pushed to the ACR created by the foundation deployment.
- The worker must read `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_QUEUE_NAME`, and `AZURE_CLIENT_ID`, authenticate with Entra ID, and delete a message only after successful processing. Make processing idempotent to tolerate duplicate delivery.
- The signed-in operator needs queue data-plane permission to enqueue a verification message.

The templates use pinned Azure Verified Module versions. Storage account and registry names are derived deterministically from the resource group and `resourcePrefix`; verify that the generated names are available before deployment.

## Deploy the foundation

From this directory, preview and deploy the foundation into an existing resource group:

```powershell
az deployment group what-if `
  --resource-group <resource-group> `
  --template-file ./foundation.bicep `
  --parameters ./foundation.bicepparam

az deployment group create `
  --resource-group <resource-group> `
  --template-file ./foundation.bicep `
  --parameters ./foundation.bicepparam
```

The deployment outputs the ACR login server, queue and storage names, environment ID, and managed identity details.

## Build and push the worker image

The `worker/` folder contains a Python worker and Dockerfile. The worker reads one queue message, runs the `process_message` starter function, and deletes the message after that function succeeds. Replace the starter function with your business logic before using this beyond a demo.

From this project directory, build and push the image directly in ACR (Docker does not need to be installed locally):

```powershell
az acr build `
  --registry <container-registry-name> `
  --image queue-reader-job:1.0 `
  ./worker
```

`queue-reader-job:1.0` is the image tag; ACR stores the finished image at `<container-registry-login-server>/queue-reader-job:1.0`. Set `containerImage` in [job.bicepparam](./job.bicepparam) to that full image reference. The worker uses `DefaultAzureCredential` and `AZURE_CLIENT_ID`; do not use a Storage connection string because Shared Key authorization is disabled.

To build a local image instead, run `docker build --tag queue-reader-job:1.0 ./worker` from this directory. Push it to ACR before deploying the job.

## Deploy the job

Keep `resourcePrefix`, `queueName`, and `location` aligned with the foundation deployment, then preview and deploy:

```powershell
az deployment group what-if `
  --resource-group <resource-group> `
  --template-file ./job.bicep `
  --parameters ./job.bicepparam

az deployment group create `
  --resource-group <resource-group> `
  --template-file ./job.bicep `
  --parameters ./job.bicepparam
```

The default scale rule polls every 60 seconds, targets one queued message per execution, scales from zero, and allows up to 10 executions per polling interval. Adjust the parameters for the worker's processing time and expected queue volume.

## Verify processing

Before enqueueing, grant the signed-in CLI user queue data-plane access as described in [Grant queue access to your CLI user](./docs/README.md#grant-queue-access-to-your-cli-user). The `--auth-mode login` option uses Entra ID instead of a storage key:

```powershell
az storage message put `
  --account-name <storage-account-name> `
  --queue-name <queue-name> `
  --content "hello from the event-driven job" `
  --auth-mode login
```

Inspect executions in the Azure portal or with `az containerapp job execution list`, and inspect console logs in the Log Analytics workspace. The queue message should be deleted only after the worker completes the processing successfully.

## Resource settings

- Storage uses `StorageV2`, Standard LRS, HTTPS-only traffic, TLS 1.2 minimum, no anonymous blob access, and no Shared Key authorization. Its service endpoint is public in this tutorial-sized deployment; queue access is controlled by Entra ID RBAC.
- The job has no ingress. It uses a user-assigned identity with `Storage Queue Data Contributor` scoped to the queue and `AcrPull` scoped to the registry.
- ACR uses the Basic SKU and ARM audience token authentication for managed-identity pulls.
- The Container Apps environment uses the Consumption workload profile and writes logs to Log Analytics.
- The default retry limit is three; tune it with the worker's queue visibility and poison-message strategy.

## Clean up

Remove the resource group only if it contains no resources you need to keep:

```powershell
az group delete --name <resource-group>
```

## References

- [Microsoft tutorial: Deploy an event-driven job by using Azure Container Apps](https://github.com/MicrosoftDocs/azure-docs/blob/main/articles/container-apps/tutorial-event-driven-jobs.md)
- [Managed identities in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)
- [Scaling in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/scale-app)
- [Container Apps Jobs Bicep reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.app/jobs)
