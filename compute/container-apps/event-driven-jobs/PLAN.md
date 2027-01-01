# Event-Driven Container Apps Job: Infrastructure Plan

**Status:** Approved  
**Updated:** 2026-12-31

## Goal

Create a repeatable Bicep deployment for an Azure Container Apps event-driven job that processes messages from an Azure Storage Queue. Follow the resource flow and processing behavior in Microsoft's [event-driven jobs tutorial](https://github.com/MicrosoftDocs/azure-docs/blob/main/articles/container-apps/tutorial-event-driven-jobs.md), while using managed identity for queue and registry access.

This implementation covers Azure infrastructure and deployment guidance. The worker image is built separately and must use the identity-based environment-variable contract documented in the README.

## Proposed architecture

```mermaid
flowchart LR
    Producer[Message producer] --> Queue[Azure Storage work queue]
    Queue -. queue length / KEDA polling .-> Job[Azure Container Apps Job]
    Job -->|read, process, delete after success| Queue
    Job -->|permanent / exhausted failures| Poison[Azure Storage poison queue]
    Job -->|execution logs| Logs[Log Analytics Workspace]
    Registry[Azure Container Registry] -->|image pull with managed identity| Job
    Identity[User-assigned managed identity] -. queue data access and ACR pull .-> Queue
    Identity -. image pull .-> Registry
    Environment[Container Apps managed environment] --- Job
```

The producer places work on the work queue. The Container Apps event scale rule checks its length and starts job executions when messages are available. Each execution processes one message and removes it only after successful processing. Permanent failures and messages that exceed the retry limit are copied to a poison queue for investigation. The worker must tolerate duplicate delivery through idempotent processing.

The [architecture guide](./docs/README.md) contains high-level and runtime-level diagrams and a system walkthrough. The editable [architecture diagram source](./diagrams/architecture.drawio) has matching pages with Azure service icons.

## Azure resources

| Resource | Planned configuration |
| --- | --- |
| Storage account | `StorageV2`, Standard LRS for the tutorial-sized development setup, secure transfer required, TLS 1.2 minimum. Use identity-based access; disable Shared Key access if the worker and scale rule use Entra ID as planned. |
| Storage Queues | A parameterized work queue and a poison queue in the same Storage account. The worker identity has contributor access on the work queue and sender-only access on the poison queue. |
| Container Apps managed environment | Consumption environment, no app ingress, connected to Log Analytics. |
| Container Apps Job | Event trigger using the `azure-queue` scale rule; default polling interval 60 seconds, queue target length 1, minimum executions 0, maximum executions 10, replica timeout 1800 seconds, and 0.5 vCPU / 1 GiB memory as tutorial-aligned starting values. Container Apps replica retries are disabled so queue visibility and dequeue count own message retries. Keep these tunable. |
| Log Analytics workspace | Stores job console and system logs; retention is parameterized, with a short development default. |
| Azure Container Registry | Basic SKU for the tutorial-sized example. Enable ARM audience token authentication for managed-identity pulls. |
| User-assigned managed identity | Assigned to the job and used by the queue scale rule and ACR image pull. Grant `Storage Queue Data Contributor` at the work-queue scope, `Storage Queue Data Message Sender` at the poison-queue scope, and `AcrPull` at the registry scope. |

The first version assumes the resources are deployed into an existing resource group, matching the repository's resource-group-scoped Bicep examples. Private networking, private endpoints, and production high-availability settings are outside this initial tutorial-aligned setup.

## Deployment sequence

The registry starts empty, so deployment is split into two Bicep entry points:

1. **Foundation** — create the storage account and queue, Log Analytics workspace, Container Apps environment, registry, managed identity, and role assignments. Output the resource IDs and registry login server needed by later steps.
2. **Image build and push** — build the worker image and push it to the new registry. The tutorial's sample uses a queue connection string, so adapt it to use managed identity before using it with this plan. The image location remains a parameter so a user's own worker can be substituted.
3. **Job** — deploy the event-triggered Container Apps Job with the pushed image, queue scale rule, managed identity, and worker environment variables.
4. **Smoke check** — enqueue a sample message, confirm that a job execution succeeds, inspect its logs, and verify that the message was removed after successful processing.

Creating or adapting the image is not a Bicep operation. The README will document the required image build/push step between the two deployments and the worker's identity-based environment-variable contract.

## Planned repository files

```text
event-driven-jobs/
├── PLAN.md
├── foundation.bicep
├── foundation.bicepparam
├── job.bicep
├── job.bicepparam
├── README.md
└── modules/
    ├── storage-queue.bicep
    ├── container-app-environment.bicep
    ├── container-registry.bicep
    ├── job-identity.bicep
    └── container-app-job.bicep
```

Use Azure Verified Modules for supported resource types and thin local modules for this example's composition and outputs. Keep the root templates resource-group scoped and follow the module-oriented style in `compute/container-apps/basics-architecture`.

## Parameters and outputs

Parameterize location, resource names/prefix, tags, queue name, registry name, worker image and tag, log retention, CPU/memory, polling interval, queue length target, execution timeout, and maximum executions. Storage and registry names must satisfy Azure naming constraints and be globally unique where required.

Foundation outputs should include the storage account and work/poison queue names and IDs, environment ID, registry login server and ID, and managed identity resource ID, principal ID, and client ID. The job deployment should output the job resource ID, poison queue name, and its effective scale configuration.

## Security and reliability decisions

- Use managed identity for both the Container Apps queue scale rule and the worker's Storage Queue SDK calls; do not place account keys or queue connection strings in Bicep parameters or job secrets.
- Use the same user-assigned identity for queue access and image pull in this small sample, with each role scoped to its required resource. Split identities if the deployment later needs separate trust boundaries.
- Keep job ingress disabled. The Storage account and registry use their public service endpoints in this baseline; private endpoints can be added in a later network-focused iteration.
- The worker deletes a message only after work succeeds and should be idempotent so retries or duplicate delivery do not repeat side effects.
- Work messages use a versioned JSON envelope with `messageId`, `messageType`, `schemaVersion`, `correlationId`, and `payload`. Malformed or unsupported messages are permanent failures.
- A worker renews the message visibility lease while processing. Transient failures use bounded exponential queue backoff; permanent failures and messages at the configured dequeue limit go to the poison queue. Delete the original only after the poison copy succeeds.
- Poison-copy and source-delete operations are not atomic. Poison messages can be duplicated if source deletion fails, so record source IDs and preserve idempotency during investigation and replay.
- Keep `minExecutions` at zero to allow the event-driven job to scale to zero when the queue is empty. The maximum execution count is a safety cap, not a throughput guarantee.

## Implementation and verification steps

After this plan is approved:

1. Implement the Bicep entry points, modules, sample parameter files, and deployment README in the planned folder.
2. Build both templates with `az bicep build` and inspect their resource graph with `az deployment group what-if`.
3. Deploy the foundation, build and push the worker image, then deploy the job.
4. Verify a queued test message starts a successful job execution, appears in logs, and is removed only on success.

No Azure resources will be deployed as part of writing the Bicep files.

## References

- [Microsoft tutorial: Deploy an event-driven job by using Azure Container Apps](https://github.com/MicrosoftDocs/azure-docs/blob/main/articles/container-apps/tutorial-event-driven-jobs.md)
- [Managed identities in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)
- [Scaling in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/scale-app)
- [Microsoft.App/jobs Bicep reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.app/jobs)
- [Azure Storage Queue Bicep reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.storage/storageaccounts/queueservices/queues)
