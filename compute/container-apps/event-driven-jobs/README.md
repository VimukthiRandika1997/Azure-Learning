# Event-Driven Container Apps Job

This example deploys Azure Storage work and poison queues and an Azure Container Apps event-driven Job. The job scales from the work queue, uses a user-assigned managed identity for queue access and ACR image pulls, and sends logs to Log Analytics.

The custom Python worker in [worker/](./worker) uses managed identity for queue access.

## Architecture

Read [docs/README.md](./docs/README.md) for the system walkthrough, high-level and low-level diagrams, identity permissions, and deployment sequence. The editable Azure-icon diagrams are in [diagrams/architecture.drawio](./diagrams/architecture.drawio).

### High-level architecture

![Animated high-level event-driven architecture](./diagrams/high-level-architecture-flow.gif)

[Static high-level PNG](./diagrams/high-level-architecture.png) · [Interactive offline walkthrough](./diagrams/architecture-animated.html)

### Low-level runtime architecture

![Animated low-level event processing, identity, and retry flow](./diagrams/low-level-runtime-flow.gif)

[Static low-level PNG](./diagrams/low-level-runtime-architecture.png) · [Interactive offline walkthrough](./diagrams/architecture-animated.html)

## Files

| File | Purpose |
| --- | --- |
| [foundation.bicep](./foundation.bicep) | Creates the Storage account and work/poison queues, Container Apps environment, Log Analytics workspace, ACR, managed identity, and scoped role assignments. |
| [foundation.bicepparam](./foundation.bicepparam) | Development parameters for the foundation deployment. |
| [job.bicep](./job.bicep) | Deploys the event-triggered Container Apps Job using an image already pushed to ACR. |
| [job.bicepparam](./job.bicepparam) | Development parameters for the job deployment. Replace the image placeholder before deploying. |
| [modules/](./modules) | Focused wrappers around Azure Verified Modules for resource-specific settings and outputs. |
| [worker/](./worker) | Python queue worker, dependencies, Dockerfile, and Docker build context. |
| [worker/README.md](./worker/README.md) | Worker message contract, processing behavior, retry policy, identity, and image build instructions. |
| [docs/README.md](./docs/README.md) | High-level and low-level system architecture and runtime walkthrough. |
| [diagrams/architecture.drawio](./diagrams/architecture.drawio) | Editable high-level and low-level architecture diagrams with Azure service icons. |
| [diagrams/architecture-animated.html](./diagrams/architecture-animated.html) | Self-contained interactive walkthrough with play, pause, step, and speed controls. |
| [diagrams/high-level-architecture-flow.gif](./diagrams/high-level-architecture-flow.gif) | Animated four-step high-level message flow. |
| [diagrams/low-level-runtime-flow.gif](./diagrams/low-level-runtime-flow.gif) | Animated six-step runtime message flow. |
| [diagrams/high-level-architecture.png](./diagrams/high-level-architecture.png) | PNG export of the high-level architecture diagram. |
| [diagrams/low-level-runtime-architecture.png](./diagrams/low-level-runtime-architecture.png) | PNG export of the low-level runtime diagram. |
| [PLAN.md](./PLAN.md) | Approved architecture and implementation plan. |

## Prerequisites

- Azure CLI with Bicep available (`az bicep install` if needed).
- An existing resource group and permission to create resources and role assignments in it.
- A worker image built from [worker/](./worker) and pushed to the ACR created by the foundation deployment.
- The worker must read its queue and identity settings, authenticate with Entra ID, and delete a message only after successful processing. Make processing idempotent to tolerate duplicate delivery.
- Producers must send the versioned JSON message envelope described below. Keep messages under 40 KiB; store larger payloads in Blob Storage and enqueue a reference.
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

The deployment outputs the ACR login server, work and poison queue names, storage name, environment ID, and managed identity details.

## Build and push the worker image

The `worker/` folder contains a Python worker and Dockerfile. The worker reads one queue message, validates its JSON envelope, runs the `process_business_message` starter function, and deletes the message after that function succeeds. Replace the starter function with idempotent business logic before using this beyond a demo.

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

For an existing deployment, redeploy the foundation first with the same parameters so it creates the poison queue and sender permission. Build the updated worker with a new image tag, update `containerImage` in [job.bicepparam](./job.bicepparam), then deploy the job. Keep the existing resource prefix and work-queue name so the job continues using the same resources.

The default scale rule polls every 60 seconds, targets one queued message per execution, scales from zero, and allows up to 10 executions per polling interval. The worker renews a 120-second message visibility lease while processing. Queue delivery owns retries: transient errors use bounded exponential backoff, and permanent errors or messages received five times are copied to the poison queue. Adjust the parameters for processing time and expected queue volume.

## Verify processing

Before enqueueing, grant the signed-in CLI user queue data-plane access as described in [Grant queue access to your CLI user](./docs/README.md#grant-queue-access-to-your-cli-user). The `--auth-mode login` option uses Entra ID instead of a storage key:

```powershell
az storage message put `
  --account-name <storage-account-name> `
  --queue-name <queue-name> `
  --content '{"messageId":"sample-001","messageType":"example.work","schemaVersion":1,"correlationId":"sample-001","payload":{"text":"hello from the event-driven job"}}' `
  --auth-mode login
```

Inspect executions in the Azure portal or with `az containerapp job execution list`, and inspect console logs in the Log Analytics workspace. On success, the worker deletes the message. A transient failure schedules a queue retry and exits with a failed job status. A permanent or exhausted message is copied to the poison queue before the original is deleted. If writing to the poison queue fails, the original remains in the work queue.

The expected work message is a JSON object with a stable idempotency key and correlation ID:

```json
{
  "messageId": "sample-001",
  "messageType": "example.work",
  "schemaVersion": 1,
  "correlationId": "sample-001",
  "payload": {
    "text": "hello from the event-driven job"
  }
}
```

`messageId` must be enforced as an idempotency key by the business operation. Queue delivery is at least once, so processing may repeat if the worker crashes after completing the business operation but before deleting the queue message.

### Inspect and replay poison messages

Use Azure portal Storage Browser or another authorized queue client to inspect the poison queue. Most poison messages are JSON envelopes containing the source queue message ID, attempt count, failure details, and the original message as Base64 in `originalContentBase64`. Very large original messages are stored unchanged in the poison queue; their diagnostic details are written to Log Analytics and correlated by `poisonQueueMessageId`.

Fix the cause before replaying. Decode `originalContentBase64` for an envelope, or use the message body as-is for an unchanged large message. Enqueue the original body back to the work queue, confirm it is processed, and only then remove the poison copy. A producer or operator needs queue data-plane permissions on both queues for this procedure. Replays can repeat business effects, so preserve the original `messageId` and rely on the worker's idempotency behavior.

## Resource settings

- Storage uses `StorageV2`, Standard LRS, HTTPS-only traffic, TLS 1.2 minimum, no anonymous blob access, and no Shared Key authorization. Its service endpoint is public in this baseline deployment; queue access is controlled by Entra ID RBAC.
- The job has no ingress. Its user-assigned identity has `Storage Queue Data Contributor` on the work queue, `Storage Queue Data Message Sender` on the poison queue, and `AcrPull` on the registry.
- ACR uses the Basic SKU and ARM audience token authentication for managed-identity pulls.
- The Container Apps environment uses the Consumption workload profile and writes logs to Log Analytics.
- Container Apps replica retries are disabled for the worker. Queue dequeue count and message visibility control business retries: five receives by default, starting at 30 seconds of delay and capped at 900 seconds. Visibility is renewed while work runs.

## Clean up

Remove the resource group only if it contains no resources you need to keep:

```powershell
az group delete --name <resource-group>
```

## References

- [Managed identities in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)
- [Scaling in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/scale-app)
- [Container Apps Jobs Bicep reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.app/jobs)
