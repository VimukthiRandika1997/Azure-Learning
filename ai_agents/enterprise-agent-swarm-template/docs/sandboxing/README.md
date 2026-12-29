# Sandboxing Guide

This guide describes how the template creates and uses Azure Container Apps (ACA) Sandboxes for worker tasks. It covers the worker image, sandbox lifecycle, managed identities, outbound credential injection, and the current security boundaries in the code.

For the full system context, see the [Agentic System Guide](../README.md) and the [low-level architecture](../architecture/low-level.md).

## Isolation model

The orchestrator runs as a Container App. For each subtask, its sandbox manager starts a temporary worker sandbox from a cached disk image in the ACA Sandbox Group, sends the task to the worker service, collects a `WorkerFinding`, and deletes that sandbox. A wave can contain multiple subtasks, each with its own sandbox.

The worker image contains the Python service and its dependencies. The disk image is a reusable source for creating sandboxes; it is not the task's running sandbox. Task execution happens in the ephemeral sandbox created for that subtask.

## Identities and credentials

The deployment uses two user-assigned managed identities with separate responsibilities.

| Identity | Attached to or used by | Roles provisioned in Bicep | Purpose |
| --- | --- | --- | --- |
| Orchestrator UAMI | Orchestrator Container App; `DefaultAzureCredential` in the sandbox manager and model clients | `AcrPull`, `Cognitive Services OpenAI User`, `Foundry User`, `Sandbox Group Data Owner` | Pull the orchestrator image, call Foundry and Azure OpenAI from the orchestrator, and manage sandbox-group disk images and sandboxes. |
| Sandbox Group UAMI | ACA Sandbox Group; referenced by sandbox image registry credentials and the egress policy | `AcrPull`, `Cognitive Services OpenAI User`, `Foundry User` | Pull worker images from ACR and provide the identity ACA uses to create bearer tokens for matching sandbox egress requests. |

The worker process does not retrieve an Azure token for its model request. Instead, its OpenAI client uses the literal placeholder `injected-by-egress-proxy` as the API key. The sandbox egress policy replaces the outbound `Authorization` header with a bearer token obtained through the Sandbox Group UAMI. The placeholder is not an Azure API key or a stored secret.

### Outbound token injection

For each configured model endpoint, the orchestrator builds an ACA egress transform rule:

1. The rule matches the hostname parsed from `AZURE_OPENAI_ENDPOINT` or `FOUNDRY_PROJECT_ENDPOINT`.
2. The rule references the Sandbox Group's user-assigned identity and requests a token for the endpoint's audience.
3. ACA sets the outbound `Authorization` header to `Bearer <token>` before forwarding the request.
4. Azure OpenAI or Foundry validates the token using the identity's role assignment.

The configured audiences are `https://ai.azure.com` for Foundry and `https://cognitiveservices.azure.com` for Azure OpenAI. Foundry is the primary model provider. If a Foundry request is unavailable, the worker can fall back to Azure OpenAI using the other egress transform.

This is ACA sandbox egress behavior. The template does not deploy a separate proxy service. The orchestrator's own Foundry and Azure OpenAI calls use `DefaultAzureCredential` directly and do not use this sandbox egress transform.

## Sandbox egress policy

Every sandbox is created with the policy returned by `SandboxManager._build_egress_policy()`:

- `default_action` is `Deny`.
- `traffic_inspection` is `Full`.
- Exact host rules derived from the configured Foundry and Azure OpenAI endpoints transform the `Authorization` header with the managed identity token.
- The host allow-list permits `*.applicationinsights.azure.com` and `dc.services.visualstudio.com` for telemetry.
- Other outbound hosts have no allow rule and are denied by default.

The worker receives both model endpoints and deployment names as environment configuration. It tries the Foundry project endpoint first. If that request is unavailable, it calls the Azure OpenAI endpoint; both requests pass through the sandbox egress policy for token injection.

## Sandbox lifecycle

### 1. Prepare the worker disk image

At orchestrator startup, FastAPI starts `prewarm_disk_image()` in the background. Before a task is run, `ensure_disk_image()` checks the Sandbox Group for a ready disk image and reuses one if available. Otherwise, it creates a disk image from `WORKER_AGENT_IMAGE`, authenticating to ACR with the Sandbox Group UAMI, and polls until the image reaches `Ready`.

The manager caches the ready image ID in process memory and uses an async lock to avoid duplicate creation within that process. The implementation currently reuses the first ready disk image returned by the group; it does not compare its source-image label with the current `WORKER_AGENT_IMAGE` before reuse. The `/api/debug/create-disk-image?force=true` endpoint can request a rebuild and deletes the listed disk images before creating a new one.

### 2. Limit concurrent executions

`execute_subtask()` enters an `asyncio.Semaphore` before provisioning. `MAX_PARALLEL_WORKERS` sets the limit and defaults to `6` per orchestrator process. Since each Container App replica has its own process and semaphore, the aggregate number of sandboxes can exceed six when the app runs multiple replicas.

### 3. Create the ephemeral sandbox

For each task, the manager generates a sandbox name and calls the ACA Sandbox SDK with:

- The ready worker disk image ID.
- `1.0` CPU and `2Gi` memory.
- Worker task metadata and configured model/telemetry endpoints as environment values.
- Port `8080`, configured with `PortAuthConfig(anonymous=True)` in the current code.
- The default-deny egress policy described above.
- Labels containing the task ID and generated sandbox name.

After creation, the manager retrieves the port URL returned by ACA. The worker service exposes `/health` and `/execute` on port `8080`.

### 4. Wait for the worker and send the task

The manager polls `/health` for up to 45 attempts, then posts the subtask payload to `/execute`. The worker returns a structured result that the manager parses as a `WorkerFinding`. The execution request timeout is controlled by `SANDBOX_TIMEOUT_SECONDS` and defaults to `180` seconds.

In the current worker code, a `document_extractor` task can read a PDF when a local file path is already available in the worker environment. The sandbox manager currently sends the task input but does not upload a file or fetch a URL into the sandbox.

### 5. Delete the sandbox

Sandbox deletion runs in a `finally` block after the request succeeds or fails. If creation returned a sandbox client, the manager attempts to delete the sandbox. A deletion failure is logged; the current implementation does not retry it. Failures during provisioning or execution are returned to the workflow as a failure `WorkerFinding` with zero confidence.

### Local and mock execution

When the sandbox SDK is not installed or `SANDBOX_GROUP` is empty, `execute_subtask()` returns a mock finding without creating an ACA sandbox. This mode supports local workflow development but does not exercise ACA isolation, ACR image pulls, egress rules, or managed identity injection.

## Inbound access and TLS behavior

The sandbox's worker port is configured for anonymous port authentication. The orchestrator calls the port URL returned by ACA; the worker API itself does not require a bearer token. This inbound port setting is separate from the default-deny policy that controls outbound traffic.

`worker_agent.py` also sets `CURL_CA_BUNDLE`, `REQUESTS_CA_BUNDLE`, and `SSL_CERT_FILE` to empty values by default and sets `SSL_VERIFY` to `0` as part of its egress-interception handling. Review these settings against the TLS trust behavior required by your HTTP clients and organization before using the template in a production environment.

## Related implementation files

| Path | Sandbox-related behavior |
| --- | --- |
| `orchestrator/sandbox_manager.py` | Disk-image reuse and creation, concurrency limit, sandbox provisioning, egress policy, worker dispatch, and cleanup. |
| `orchestrator/config.py` | Sandbox group, identity, image, endpoint, and timeout settings. |
| `swarm-worker/worker_agent.py` | Placeholder auth value, model request, and direct PDF extraction path. |
| `swarm-worker/worker_service.py` | Worker `/health` and `/execute` endpoints. |
| `infra/main.bicep` | Sandbox Group, user-assigned identities, ACR access, and Azure role assignments. |
