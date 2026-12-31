# Event-Driven Jobs Architecture

## Simple summary

Think of the Azure Storage Queue as a mailbox and the Container Apps Job as a worker that wakes up when there is work to do. A producer puts a message in the queue; Azure starts the worker, which processes the message and deletes it only when the work succeeds. If processing fails, the message can be tried again. A managed identity gives the worker permission to use the queue and pull its image, while Log Analytics stores its logs.

The Bicep templates create the Azure resources and job configuration. The Python worker source is in [worker/](../worker); its container image is built and pushed separately.

This guide explains how the Azure Storage Queue and Azure Container Apps Job work together to process asynchronous work. It follows the resource and runtime flow in Microsoft's [event-driven jobs tutorial](https://github.com/MicrosoftDocs/azure-docs/blob/main/articles/container-apps/tutorial-event-driven-jobs.md), with Entra ID and managed identity used for queue access and image pulls.

For an editable version with Azure service icons, open [architecture.drawio](../diagrams/architecture.drawio) in diagrams.net or a Draw.io editor. The file has separate high-level and low-level pages.

## High-level architecture

The producer sends work to an Azure Storage Queue. An event scale rule observes the queue backlog and starts one or more Container Apps Job executions. Each execution runs the worker image from ACR, accesses the queue using a user-assigned managed identity, and sends its logs to Log Analytics.

```mermaid
flowchart LR
    Producer[Work producer] -->|enqueue message| Queue

    subgraph Azure[Azure resource group]
        subgraph Storage[Azure Storage account]
            Queue[(Azure Storage Queue)]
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
    Registry -->|image pull| Job
    Identity -.->|queue data access| Queue
    Identity -.->|AcrPull| Registry
    Job -->|execution logs| Logs
```

The job has no ingress. When the queue is empty, the job can scale to zero. The same user-assigned identity is configured for queue access and ACR image pulls, with each role assignment scoped to the resource it protects.

## Low-level runtime architecture

The runtime combines queue polling, job execution, worker authentication, and message acknowledgement. The queue scale rule uses the identity to inspect queue depth. The worker uses the same identity to receive and delete messages through the Storage SDK.

```mermaid
flowchart LR
    Producer[Producer using Entra ID] -->|enqueue| Queue[(Storage Queue)]

    subgraph Azure[Azure resource group]
        subgraph Storage[Storage account]
            Queue
        end

        subgraph Environment[Container Apps managed environment]
            ScaleRule[Azure Queue scale rule<br/>poll every 60 seconds<br/>target 1 message<br/>min 0, max 10 executions]
            Job[Event-driven Container Apps Job<br/>no ingress; 0.5 vCPU / 1 GiB<br/>timeout 1800 seconds; retry limit 3]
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
    Identity -.->|Storage Queue Data Contributor<br/>queue scope| Queue
    Identity -.->|scale rule and worker token| ScaleRule
    Identity -.->|AcrPull| Registry
    Registry -->|image pull with identity| Job
    Job -->|console and system logs| Logs
```

### Message lifecycle

1. A producer authenticates with Entra ID and enqueues a message.
2. The Container Apps event scale rule checks queue length every 60 seconds by default. A target length of one message can start an execution; the job scales from zero and is capped at ten executions by default.
3. Container Apps pulls the worker image from ACR using the user-assigned identity.
4. The worker gets the configured Storage account name, queue name, and identity client ID from its environment. It should use `DefaultAzureCredential` or an equivalent identity-aware credential chain.
5. The worker receives and processes a message. It deletes the message only after the work succeeds.
6. If the worker fails before deletion, the message becomes visible again after the queue visibility timeout. The job can retry failed replicas, so processing must be idempotent and safe to repeat.
7. Container and system logs are sent to the Log Analytics workspace.

## Identity and access

| Caller | Permission or identity use | Scope |
| --- | --- | --- |
| Producer or operator | Entra ID authentication and queue data-plane access to enqueue verification messages | Storage Queue |
| Queue scale rule | User-assigned identity authenticates to inspect queue length | Storage Queue |
| Worker container | User-assigned identity authenticates Storage SDK operations | Storage Queue, with `Storage Queue Data Contributor` |
| Container Apps image pull | User-assigned identity authenticates to pull the private image | ACR, with `AcrPull` |

The account disables Shared Key authorization, so the worker must not use a Storage connection string or account key. The tutorial's sample worker uses a connection string and needs to be adapted before deployment. This baseline uses public service endpoints; network access is controlled by Entra ID and resource-scoped RBAC.

### Grant queue access to your CLI user

The foundation deployment grants the worker's managed identity access to the queue. It does not grant access to the person or service principal running Azure CLI. To enqueue a test message with `--auth-mode login`, grant the signed-in user `Storage Queue Data Contributor` at the queue scope. Replace the placeholders with the values from your deployment:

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

Creating a role assignment requires permission such as **Owner** or **User Access Administrator** at the queue scope or its parent. If you do not have that permission, ask an administrator to assign the role. Allow time for the assignment to propagate, then enqueue a message:

```powershell
az storage message put `
  --account-name <storage-account-name> `
  --queue-name <queue-name> `
  --content "hello from the event-driven job" `
  --auth-mode login
```

## Deployment and configuration

Deployment is split into infrastructure and job phases because the registry has no worker image when the foundation is first created:

1. [foundation.bicep](../foundation.bicep) creates the Storage account and queue, Log Analytics workspace, Container Apps environment, ACR, user-assigned identity, and scoped role assignments.
2. Build the Python worker image from [worker/](../worker) and push it to the new ACR. Its Dockerfile packages the code and Azure SDK dependencies.
3. [job.bicep](../job.bicep) deploys the event-triggered job with the image, scale rule, identity, and worker environment variables.
4. Enqueue a test message, confirm a successful execution, inspect the logs, and verify that the message is removed only after successful processing.

The current tutorial-sized defaults are:

| Setting | Default |
| --- | --- |
| Scale polling interval | 60 seconds |
| Queue length target | 1 message per execution |
| Minimum / maximum executions | 0 / 10 |
| Replica timeout | 1800 seconds |
| Replica retry limit | 3 |
| Container resources | 0.5 vCPU and 1 GiB memory |
| Log retention | 30 days |

The deployment is resource-group scoped and assumes the resource group already exists. Private networking, private endpoints, and production high-availability settings are outside this baseline.

The worker is a starter: its `process_message` function logs the message size. Replace that function with the real application operation. The worker processes one message per job execution, acknowledges it only after success, and exits so the event scale rule can start another execution when messages remain.

## Related files

- [Project deployment README](../README.md) — prerequisites, deployment commands, and verification steps.
- [Approved infrastructure plan](../PLAN.md) — design choices and planned resources.
- [Editable Azure-icon diagrams](../diagrams/architecture.drawio) — two-page Draw.io source.
- [Container Apps job module](../modules/container-app-job.bicep) — event scale rule, identity, registry, and worker configuration.
- [Storage module](../modules/storage-queue.bicep) — storage account, queue, and queue-scoped access.
- [Python worker](../worker/app.py) and [Dockerfile](../worker/Dockerfile) — identity-based queue receive and image build context.

## Reference

- [Microsoft tutorial: Deploy an event-driven job by using Azure Container Apps](https://github.com/MicrosoftDocs/azure-docs/blob/main/articles/container-apps/tutorial-event-driven-jobs.md)
- [Managed identities in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)
- [Scaling in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/scale-app)
