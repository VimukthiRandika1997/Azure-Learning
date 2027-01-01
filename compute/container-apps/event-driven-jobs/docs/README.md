# Event-Driven Jobs Architecture

## Simple summary

Think of the work queue as a mailbox and the Container Apps Job as a worker that wakes up when there is work to do. The worker deletes a message only after successful processing. Temporary failures make the message wait before another attempt; messages that are invalid or fail too many times are copied to a poison queue for investigation. A managed identity gives the worker access to both queues and to the private image, while Log Analytics stores its logs.

The Bicep templates create the Azure resources and job configuration. The Python worker source is in [worker/](../worker); its container image is built and pushed separately.

This guide explains how the Azure Storage Queue and Azure Container Apps Job work together to process asynchronous work, using Entra ID and managed identity for queue access and image pulls.

For an editable version with Azure service icons, open [architecture.drawio](../diagrams/architecture.drawio) in diagrams.net or a Draw.io editor. The file has separate high-level and low-level pages.

## High-level architecture

![Animated high-level event-driven architecture](../diagrams/high-level-architecture-flow.gif)

[Static high-level PNG](../diagrams/high-level-architecture.png) · [Interactive offline walkthrough](../diagrams/architecture-animated.html)

The producer sends work to an Azure Storage Queue. An event scale rule observes the queue backlog and starts one or more Container Apps Job executions. Each execution runs the worker image from ACR, accesses the queue using a user-assigned managed identity, and sends its logs to Log Analytics.

```mermaid
flowchart LR
    Producer[Work producer] -->|enqueue message| Queue

    subgraph Azure[Azure resource group]
        subgraph Storage[Azure Storage account]
            Queue[(Work queue)]
            Poison[(Poison queue)]
        end
        subgraph Environment[Container Apps managed environment]
            Job[Event-driven Container Apps Job]
        end
        Registry[Azure Container Registry]
        Identity[User-assigned managed identity]
        Logs[Log Analytics workspace]
    end

    Queue -.->|backlog polling| Job
    Job -->|read and delete after success| Queue
    Job -->|invalid or exhausted messages| Poison
    Registry -->|image pull| Job
    Identity -.->|queue data access| Queue
    Identity -.->|AcrPull| Registry
    Job -->|execution logs| Logs
```

The job has no ingress. When the work queue is empty, the job can scale to zero. The same user-assigned identity is configured for queue access and ACR image pulls. It can process and delete work messages, but can only send messages to the poison queue.

## Low-level runtime architecture

![Animated low-level event processing, identity, and retry flow](../diagrams/low-level-runtime-flow.gif)

[Static low-level PNG](../diagrams/low-level-runtime-architecture.png) · [Interactive offline walkthrough](../diagrams/architecture-animated.html)

The runtime combines queue polling, job execution, worker authentication, and message acknowledgement. The queue scale rule uses the identity to inspect queue depth. The worker uses the same identity to receive and delete messages through the Storage SDK.

```mermaid
flowchart LR
    Producer[Producer using Entra ID] -->|enqueue| Queue[(Work queue)]

    subgraph Azure[Azure resource group]
        subgraph Storage[Storage account]
            Queue
            Poison[(Poison queue)]
        end

        subgraph Environment[Container Apps managed environment]
            ScaleRule[Azure Queue scale rule<br/>poll every 60 seconds<br/>target 1 message<br/>min 0, max 10 executions]
            Job[Event-driven Container Apps Job<br/>no ingress; 0.5 vCPU / 1 GiB<br/>timeout 1800 seconds; replica retries disabled]
            Worker[Worker container<br/>AZURE_STORAGE_ACCOUNT_NAME<br/>AZURE_STORAGE_QUEUE_NAME<br/>AZURE_CLIENT_ID]
            ScaleRule --> Job --> Worker
        end

        Registry[Azure Container Registry]
        Identity[User-assigned managed identity]
        Logs[Log Analytics workspace]
    end

    Queue -.->|queue depth| ScaleRule
    Worker -->|receive and process| Queue
    Worker -->|delete only on success| Queue
    Worker -->|invalid or exhausted message| Poison
    Identity -.->|Storage Queue Data Contributor<br/>work queue scope| Queue
    Identity -.->|Storage Queue Data Message Sender<br/>poison queue scope| Poison
    Identity -.->|scale rule and worker token| ScaleRule
    Identity -.->|AcrPull| Registry
    Registry -->|image pull with identity| Job
    Job -->|console and system logs| Logs
```

### Message lifecycle

1. A producer authenticates with Entra ID and enqueues a versioned JSON message with a stable `messageId` and `correlationId`. Keep messages under 40 KiB; use a Blob reference for larger payloads.
2. The Container Apps event scale rule checks queue length every 60 seconds by default. A target length of one message can start an execution; the job scales from zero and is capped at ten executions by default.
3. Container Apps pulls the worker image from ACR using the user-assigned identity.
4. The worker gets the configured Storage account name, work and poison queue names, and identity client ID from its environment. It uses `DefaultAzureCredential` with the user-assigned identity.
5. The worker validates the message, renews its visibility lease while processing, and deletes it only after the business work succeeds. The business operation must use `messageId` as its idempotency key.
6. A transient failure schedules another queue delivery with bounded exponential backoff. The job execution exits as failed for monitoring; Container Apps replica retries are disabled so they do not race the queue visibility timer.
7. An invalid message or a message at its fifth receive is copied to the poison queue, then removed from the work queue. If copying fails, the original remains in the work queue. Copy and delete are separate operations, so duplicate poison copies are possible if deleting the original fails.
8. If a worker crashes, the message becomes visible again when its lease expires. The worker renews the lease during work; if a renewal fails, it does not acknowledge the message.
9. Container and system logs record message IDs, correlation IDs, attempt counts, and failure categories without logging payload contents.

### Message contract and failure behavior

Work messages must follow this envelope:

```json
{
  "messageId": "sample-001",
  "messageType": "example.work",
  "schemaVersion": 1,
  "correlationId": "sample-001",
  "payload": {
    "text": "example"
  }
}
```

The worker treats malformed JSON, unsupported schema versions, missing required fields, and oversized messages as permanent failures and sends them to the poison queue immediately. Business code can raise `PermanentMessageError` for other non-retryable failures. Other processing exceptions are treated as transient by default. After five receives, a message is quarantined instead of retried again.

Transient retry delay starts at 30 seconds, doubles per receive, adds a small random spread to avoid synchronized retries, and is capped at 15 minutes. The work message visibility lease starts at 120 seconds and is renewed while the handler is running. These values are job parameters and can be tuned for the workload.

### How message visibility renewal works

When the worker receives a Storage Queue message, Azure hides it from other readers for the visibility timeout. The message is not deleted yet. At the default 120-second timeout, the worker renews visibility every 40 seconds, extending the hidden period by another 120 seconds each time:

| Time | Worker action | Message hidden until |
| --- | --- | --- |
| 0 seconds | Receives the message | About 120 seconds |
| 40 seconds | Renews visibility | About 160 seconds |
| 80 seconds | Renews visibility again | About 200 seconds |
| 130 seconds | Work succeeds; stops renewing and deletes the message | Deleted |

This lets processing continue beyond two minutes without the message becoming visible to another worker. Each renewal also returns a new receipt token. The worker keeps the latest token because Azure requires it to update or delete the received message.

- **Success:** stop the renewal thread and delete the message with the latest receipt token.
- **Temporary processing failure:** stop renewing and set visibility to the next retry delay. The job execution reports failure, while the queue controls when the message can be received again.
- **Worker crash or timeout:** renewals stop. The message becomes visible again after the last successful visibility period expires.
- **Renewal failure:** do not delete or change the message; allow its last successful visibility period to expire so it can be delivered again.

Renewal reduces simultaneous processing but does not provide exactly-once delivery. A crash or failed delete can still cause another attempt, so the business operation must be safe to repeat using `messageId` as its idempotency key. The worker implementation is in [worker/app.py](../worker/app.py); the job also has a separate 1800-second execution timeout by default.

Most poison queue messages are JSON envelopes with `poisonVersion`, `sourceQueueMessageId`, `dequeueCount`, failure details, and `originalContentBase64`. If the diagnostic envelope would exceed the Storage Queue message limit, the worker copies the original body unchanged and logs the diagnostic details with the returned poison message ID. Copying to a different queue and deleting the original are not atomic; duplicates can occur and must be handled during investigation.

For safe replay, first fix the cause and save the poison message body from Storage Browser to `poison-message.json`. Decode the original body, then enqueue it back to the work queue:

```powershell
$poison = Get-Content -Raw .\poison-message.json | ConvertFrom-Json
if ($poison.poisonVersion -ne 1) { throw 'Expected a poison envelope; inspect this message manually.' }
$originalContent = [Text.Encoding]::UTF8.GetString(
  [Convert]::FromBase64String($poison.originalContentBase64)
)

az storage message put `
  --account-name <storage-account-name> `
  --queue-name <work-queue-name> `
  --content $originalContent `
  --auth-mode login
```

For an unchanged large poison message, use its saved body as `$originalContent` instead. Keep the poison copy until the replay succeeds, preserve the original `messageId`, and remove the poison copy only after confirming success. The operator needs queue data permissions on both queues. Replay may repeat business effects, so idempotency remains required.

## Identity and access

| Caller | Permission or identity use | Scope |
| --- | --- | --- |
| Producer or operator | Entra ID authentication and queue data-plane access to enqueue work messages | Work queue |
| Queue scale rule | User-assigned identity authenticates to inspect queue length | Work queue |
| Worker container | User-assigned identity receives/deletes work and writes poison copies | `Storage Queue Data Contributor` on work queue; `Storage Queue Data Message Sender` on poison queue |
| Container Apps image pull | User-assigned identity authenticates to pull the private image | ACR, with `AcrPull` |

The account disables Shared Key authorization, so the worker uses a managed identity instead of a Storage connection string or account key. This baseline uses public service endpoints; network access is controlled by Entra ID and resource-scoped RBAC.

### Grant queue access to your CLI user

The foundation deployment grants the worker identity access to the work and poison queues. It does not grant access to the person or service principal running Azure CLI. To enqueue a test message with `--auth-mode login`, grant the signed-in user `Storage Queue Data Contributor` at the work-queue scope. To inspect and replay poison messages, grant the same role on the poison queue as well. Replace the placeholders with the values from your deployment:

```powershell
$principalId = az ad signed-in-user show --query id --output tsv
$storageAccountId = az storage account show `
  --resource-group <resource-group> `
  --name <storage-account-name> `
  --query id --output tsv
$queueName = '<queue-name>'
$queueScope = "$storageAccountId/queueServices/default/queues/$queueName"

az role assignment create `
  --assignee-object-id $principalId `
  --assignee-principal-type User `
  --role "Storage Queue Data Contributor" `
  --scope $queueScope
```

For poison inspection and replay, assign the role at the poison queue scope too:

```powershell
$poisonQueueName = '<poison-queue-name>'
$poisonQueueScope = "$storageAccountId/queueServices/default/queues/$poisonQueueName"

az role assignment create `
  --assignee-object-id $principalId `
  --assignee-principal-type User `
  --role "Storage Queue Data Contributor" `
  --scope $poisonQueueScope
```

Creating a role assignment requires permission such as **Owner** or **User Access Administrator** at the queue scope or its parent. If you do not have that permission, ask an administrator to assign the role. Allow time for the assignment to propagate, then enqueue a message:

```powershell
az storage message put `
  --account-name <storage-account-name> `
  --queue-name <queue-name> `
  --content '{"messageId":"sample-001","messageType":"example.work","schemaVersion":1,"correlationId":"sample-001","payload":{"text":"hello from the event-driven job"}}' `
  --auth-mode login
```

## Deployment and configuration

Deployment is split into infrastructure and job phases because the registry has no worker image when the foundation is first created:

1. [foundation.bicep](../foundation.bicep) creates the Storage account and both queues, Log Analytics workspace, Container Apps environment, ACR, user-assigned identity, and queue-scoped role assignments.
2. Build the Python worker image from [worker/](../worker) and push it to the new ACR. Its Dockerfile packages the code and Azure SDK dependencies.
3. [job.bicep](../job.bicep) deploys the event-triggered job with the image, scale rule, identity, and worker environment variables.
4. Enqueue a valid test message, confirm a successful execution, inspect the logs, and verify that the message is removed only after successful processing. Exercise a transient failure and a permanent failure to confirm retry and poison handling before using real workloads.

The current default configuration values are:

| Setting | Default |
| --- | --- |
| Scale polling interval | 60 seconds |
| Queue length target | 1 message per execution |
| Minimum / maximum executions | 0 / 10 |
| Replica timeout | 1800 seconds |
| Container Apps replica retry limit | 0; queue owns message retries |
| Initial queue visibility lease | 120 seconds, renewed while processing |
| Maximum dequeue count | 5 |
| Retry delay | 30 seconds base, 900 seconds maximum, exponential with jitter |
| Container resources | 0.5 vCPU and 1 GiB memory |
| Log retention | 30 days |

The deployment is resource-group scoped and assumes the resource group already exists. Private networking, private endpoints, and production high-availability settings are outside this baseline.

The worker is a starter: its `process_business_message` function logs message metadata but does not perform business work or enforce idempotency. Replace it with the real operation before production. The worker processes one message per job execution, acknowledges it only after success, and exits so the event scale rule can start another execution when messages remain.

## Related files

- [Project deployment README](../README.md) — prerequisites, deployment commands, and verification steps.
- [Approved infrastructure plan](../PLAN.md) — design choices and planned resources.
- [Editable Azure-icon diagrams](../diagrams/architecture.drawio) — two-page Draw.io source.
- [Interactive architecture walkthrough](../diagrams/architecture-animated.html) — self-contained offline player with play, pause, step, and speed controls.
- [High-level flow GIF](../diagrams/high-level-architecture-flow.gif) and [low-level runtime flow GIF](../diagrams/low-level-runtime-flow.gif) — animated numbered steps.
- [High-level architecture PNG](../diagrams/high-level-architecture.png) and [low-level runtime PNG](../diagrams/low-level-runtime-architecture.png) — exported views of the Draw.io pages.
- [Container Apps job module](../modules/container-app-job.bicep) — event scale rule, identity, registry, and worker configuration.
- [Storage module](../modules/storage-queue.bicep) — storage account, work and poison queues, and queue-scoped access.
- [Worker README](../worker/README.md) — message contract, processing behavior, visibility renewal, retries, and image build instructions.
- [Python worker](../worker/app.py) and [Dockerfile](../worker/Dockerfile) — identity-based queue processing, retries, quarantine, and image build context.

## Reference

- [Managed identities in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)
- [Scaling in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/scale-app)
