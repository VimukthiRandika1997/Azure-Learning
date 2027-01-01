# Python queue worker

This worker runs as a one-shot Azure Container Apps Job execution. It checks for one visible Azure Storage Queue message, validates it, runs the business handler, and deletes the message only after successful processing. It uses Entra ID through a managed identity; it does not use a Storage account key or connection string.

## Message format

The work queue message body must be a JSON object with these fields:

```json
{
  "messageId": "sample-001",
  "messageType": "example.work",
  "schemaVersion": 1,
  "correlationId": "sample-001",
  "payload": {
    "text": "hello"
  }
}
```

The worker requires non-empty string values for `messageId`, `messageType`, and `correlationId`; `schemaVersion` must be the integer `1`, and `payload` must be present. The current worker does not route or validate payloads by `messageType`; add that behavior in the business handler if needed. Messages larger than 40 KiB are treated as permanent failures. Put larger payloads in Blob Storage and send a reference in the queue message.

## Processing flow

1. The worker reads its settings from environment variables and creates Azure Queue clients with `DefaultAzureCredential`.
2. It receives at most one visible work message per execution. If there is no message, it logs `no_visible_message` and exits successfully.
3. It starts a visibility lease renewal thread while validating and processing the message. With the default 120-second lease, it renews about every 40 seconds and keeps the latest receipt token returned by Azure.
4. It calls `process_business_message`. The current starter implementation logs message metadata and the payload type; it does not perform business work.
5. On success, it stops renewing the lease and deletes the work message with the latest receipt token.
6. On failure, it either schedules another delivery or copies the message to the poison queue, depending on the error and dequeue count.

## Retry and poison handling

| Outcome | Worker behavior |
| --- | --- |
| Invalid JSON, oversized message, or missing/unsupported required fields | Treats the message as permanent and sends it to the poison queue immediately. |
| `PermanentMessageError` from business code | Sends the message to the poison queue immediately. |
| Other processing exception below the dequeue limit | Sets the message visibility to an exponential backoff delay with jitter, logs the failure, and exits with a failed execution status. The queue controls when it can be received again. |
| Other processing exception at the dequeue limit | Copies the message to the poison queue, then deletes the original work message. |
| Poison queue write fails | Leaves the original message in the work queue and exits with failure. |
| Poison copy succeeds but deleting the original fails | Leaves the source message for redelivery; a duplicate poison copy is possible because the two queue operations are not atomic. |
| Lease renewal fails | Does not acknowledge the message. It lets the last successful visibility lease expire so Azure can deliver the message again. |

The retry delay starts at 30 seconds by default, doubles after each receive, varies by up to 20% to spread retries, and is capped at 900 seconds. The default dequeue limit is five. Permanent validation failures go to the poison queue without waiting for that limit.

Poison messages are normally JSON envelopes containing the source message ID, dequeue count, failure information, and the original body as Base64 in `originalContentBase64`. If the envelope would exceed 60 KiB, the worker copies the original body unchanged and writes the diagnostic details to structured logs, correlated by the poison queue message ID. Copying and deleting are separate operations, so inspect for duplicates during investigation.

## Visibility lease renewal

Receiving a message hides it from other queue readers for the configured visibility period; it does not delete it. The worker renews that period while the handler is running so long-running work does not become visible to another execution. Azure returns a new pop receipt after each successful renewal, and the worker uses the latest receipt for retry updates, poison handling, or deletion.

Lease renewal reduces concurrent duplicate processing, but it does not guarantee exactly-once delivery. A crash or failed delete can cause the message to run again. Replace the starter handler with idempotent business logic that uses `messageId` as its idempotency key. Do not log payload contents because they may contain sensitive data.

## Identity and permissions

The worker uses `DefaultAzureCredential` and `AZURE_CLIENT_ID` to select the configured user-assigned managed identity in Azure Container Apps. That identity needs:

- `Storage Queue Data Contributor` on the work queue to receive, update, and delete work messages.
- `Storage Queue Data Message Sender` on the poison queue to quarantine failed messages.

The Storage account name is used to form the Queue service endpoint. No account key, connection string, or secret is passed to the worker.

## Configuration

| Environment variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `AZURE_STORAGE_ACCOUNT_NAME` | Yes | — | Storage account hosting both queues. |
| `AZURE_STORAGE_QUEUE_NAME` | Yes | — | Work queue to receive messages from. |
| `AZURE_STORAGE_POISON_QUEUE_NAME` | Yes | — | Queue for permanent or exhausted failures; must differ from the work queue. |
| `AZURE_CLIENT_ID` | No | — | Client ID of the user-assigned managed identity. |
| `QUEUE_VISIBILITY_TIMEOUT_SECONDS` | No | `120` | Initial and renewed visibility lease, from 15 through 604800 seconds. |
| `MESSAGE_MAX_DEQUEUE_COUNT` | No | `5` | Maximum receives before a transiently failing message is quarantined; valid range 1–100. |
| `MESSAGE_RETRY_BASE_DELAY_SECONDS` | No | `30` | Initial retry delay; valid range 1–604800 seconds. |
| `MESSAGE_RETRY_MAX_DELAY_SECONDS` | No | `900` | Retry delay cap; valid range 1–604800 seconds and must be at least the base delay. |
| `LOG_LEVEL` | No | `INFO` | Python logging level. |

Configuration values outside their allowed ranges, missing required settings, or identical work and poison queue names cause startup to fail.

## Build and push the image

From the event-driven jobs project directory, build locally with Docker:

```powershell
docker build --tag queue-reader-job:1.0 ./worker
```

To build and push directly to Azure Container Registry, use Azure CLI:

```powershell
az acr build `
  --registry <container-registry-name> `
  --image queue-reader-job:1.0 `
  ./worker
```

Set the job's `containerImage` parameter to the full image reference, such as `<container-registry-login-server>/queue-reader-job:1.0`, then deploy the job. The Dockerfile uses Python 3.12 slim, installs the packages in [requirements.txt](./requirements.txt), runs as non-root user ID 10001, and starts [app.py](./app.py). The [`.dockerignore`](./.dockerignore) excludes local environments, caches, and `.env` files from the build context.

## Related project documentation

- [Project deployment guide](../README.md) — infrastructure deployment, image publishing, and queue verification.
- [System architecture and message lifecycle](../docs/README.md) — end-to-end flow, permissions, retry defaults, and poison message replay.
