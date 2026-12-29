# Agentic System Guide

This guide explains how the Enterprise Agent Swarm template processes a request, how its agents and sandboxes work together, and which technologies are used at runtime and in Azure. It describes the implementation in this repository.

## Architecture diagrams

- [High-level architecture](architecture/high-level.md) — request flow and service boundaries.
- [Low-level architecture](architecture/low-level.md) — Azure resources, ports, identities, and network paths.
- [Sandboxing guide](sandboxing/README.md) — sandbox lifecycle, managed identities, and egress credential injection.

## How the agentic system works

The system uses an orchestrator to plan and coordinate work. It sends independent subtasks to temporary worker sandboxes, reviews the returned findings, and combines the accepted findings into a result. Planning, review, and synthesis are separate agent roles; worker agents handle the assigned task in an isolated runtime.

| Step | Stage | What happens |
| --- | --- | --- |
| 1 | Receive a request | A client submits an objective to the FastAPI service. It can request a complete JSON response or receive progress events over Server-Sent Events (SSE). |
| 2 | Plan | The planner turns the objective into structured subtasks. In Azure, it calls the configured Azure OpenAI model deployment using the orchestrator's managed identity. |
| 3 | Dispatch a task wave | The workflow engine runs subtasks concurrently, within the configured worker limit. The sandbox manager prepares a worker image, creates one temporary sandbox per subtask, and sends each task to the worker's HTTP API. |
| 4 | Execute in workers | Each worker returns a structured finding. With an Azure OpenAI endpoint configured, the worker asks the model for a structured result. The current code also directly extracts PDF tables for a `document_extractor` task when a local file path is supplied. Python/shell helper functions are included in the image, but the current `WorkerAgent` does not dispatch tasks to them. The sandbox manager removes each sandbox after execution, including when a task fails. |
| 5 | Review and correct | The reviewer assesses the collected findings. It can approve them or propose follow-up tasks for another sandbox wave. The number of review waves is bounded by configuration. |
| 6 | Synthesize and respond | The synthesizer builds the final report from the findings and review rationale. The API returns the complete result or emits it as the final SSE event. |

### Request interfaces

| Endpoint | Purpose |
| --- | --- |
| `POST /api/swarm/execute` | Run a general objective and return a `SwarmResult`. |
| `POST /api/extract/document` | Run the document extraction workflow and return a `SwarmResult`. |
| `GET /api/swarm/stream?objective=...` | Stream workflow progress and the final result as SSE. |
| `GET /api/health` | Report service health and selected runtime settings. |

The orchestrator validates requests and uses Pydantic schemas for plans, subtasks, findings, review decisions, and final results. For local development, the workflow and sandbox manager support mock execution when the Azure sandbox SDK or sandbox group is unavailable.

The document endpoint currently passes the supplied document content or location into the workflow objective; it does not upload a file into the worker sandbox or fetch a remote URL. The direct PDF extraction path requires a file path that is already available inside the worker environment.

## Sequence diagram

This sequence shows one request from planning through sandbox execution, review, and synthesis. In a streaming request, the API also forwards workflow progress events to the client over SSE while these stages run.

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant Orchestrator as FastAPI API and workflow
    participant Agents as Planner, reviewer, synthesizer
    participant AOAI as Azure OpenAI deployment
    participant Manager as Sandbox manager
    participant Group as ACA Sandbox Group
    participant ACR as Azure Container Registry
    participant Worker as Worker service
    participant Egress as Sandbox egress policy

    Client->>Orchestrator: Submit objective
    Orchestrator->>Agents: Plan objective
    Agents->>AOAI: Generate task plan using orchestrator identity
    AOAI-->>Agents: Structured task plan
    Agents-->>Orchestrator: Subtasks

    loop Review waves, up to MAX_REVIEW_WAVES
        par One branch per subtask, limited by MAX_PARALLEL_WORKERS
            Orchestrator->>Manager: Execute subtask
            Manager->>Group: Ensure cached worker disk image
            opt Worker disk image needs to be created or refreshed
                Group->>ACR: Pull worker image using group identity
                ACR-->>Group: Worker image
            end
            Manager->>Group: Create ephemeral sandbox
            Group-->>Manager: Sandbox endpoint on port 8080
            Manager->>Worker: GET /health, then POST /execute
            opt Worker task calls Azure OpenAI
                Worker->>Egress: Send model request
                Egress->>AOAI: Add Entra bearer token and forward request
                AOAI-->>Egress: Model response
                Egress-->>Worker: Model response
            end
            Worker-->>Manager: WorkerFinding
            Manager->>Group: Delete ephemeral sandbox
            Manager-->>Orchestrator: WorkerFinding
        and Remaining subtasks in this wave
            Note over Manager,Worker: The same sandbox lifecycle runs concurrently for each remaining subtask.
        end

        Orchestrator->>Agents: Review collected findings
        Agents->>AOAI: Evaluate completeness and correctness
        AOAI-->>Agents: Review result
        alt Follow-up tasks requested and another wave remains
            Agents-->>Orchestrator: Follow-up subtasks
        else Approved, no follow-up tasks, or review limit reached
            Agents-->>Orchestrator: Review decision
        end
    end

    Orchestrator->>Agents: Synthesize final result
    Agents->>AOAI: Consolidate findings and review rationale
    AOAI-->>Agents: Final report
    Agents-->>Orchestrator: SwarmResult
    Orchestrator-->>Client: JSON result or final SSE event

    Note over Client,Orchestrator: POST /api/swarm/execute returns JSON. GET /api/swarm/stream sends progress and the final result over SSE.
```

## High-level view: agents and runtime technologies

| Component | Responsibility | Main technologies |
| --- | --- | --- |
| Client and API | Accept objectives, expose health and execution routes, and stream progress. | HTTP, FastAPI, Uvicorn, Server-Sent Events |
| Workflow engine | Coordinate planning, concurrent task waves, review, follow-up, and synthesis. | Python `asyncio`, Pydantic |
| Planner agent | Break the objective into independently executable tasks. | Azure OpenAI, OpenAI Python client, Azure Identity |
| Sandbox manager | Prepare worker disk images, create and call sandboxes, limit concurrency, propagate trace context, and clean up. | Azure Container Apps Sandbox SDK, `httpx`, Azure Identity |
| Worker service and agent | Accept tasks over HTTP and return structured findings using the configured model or local mock mode. | FastAPI, Uvicorn, OpenAI Python client |
| Worker tools | Provide PDF structure and table extraction. Python/shell helpers and a reconciliation helper are included but are not dispatched by the current `WorkerAgent`. | `pdfplumber`, `pypdf`, `pandas`, `openpyxl`, Python subprocess helpers |
| Reviewer and synthesizer | Evaluate the findings, request bounded follow-up work, and produce a consolidated report. | Azure OpenAI, OpenAI Python client, Azure Identity |
| Telemetry | Record application traces and connect orchestrator and worker operations. | OpenTelemetry API, Azure Monitor OpenTelemetry, Application Insights |

At runtime, the planner, reviewer, synthesizer, and worker agent use the configured Azure OpenAI model deployment when an endpoint is available. The worker's current direct tool path is PDF inspection and table extraction when a `document_extractor` task includes an accessible local file path. Other tasks use the model or local mock mode; helper functions for Python/shell execution are present but are not yet wired into agent tool selection.

## Low-level view: Azure resources and connections

The deployment is defined in `infra/main.bicep` and configured through Azure Developer CLI (`azd`) in `azure.yaml`.

| Azure component | Role in the deployment |
| --- | --- |
| Azure Container Apps managed environment | Hosts the orchestrator Container App and routes its container logs to Log Analytics. |
| Orchestrator Container App | Runs the FastAPI workflow service. Its external HTTP ingress targets port `8000`; the configured scale range is 1–5 replicas. |
| Azure Container Apps Sandbox Group | Supplies the control plane for worker disk images and temporary sandbox microVMs. |
| Worker sandbox | Runs the worker HTTP service on port `8080`. The current code exposes this port with anonymous port authentication, calls `/health` and `/execute`, then deletes the sandbox. |
| Azure Container Registry (ACR) | Stores the orchestrator and worker container images. The sandbox group identity pulls the worker image to create or refresh a cached disk image. |
| Azure AI Services account (`AIServices`) | Hosts the account-level Azure OpenAI model deployment and the Azure AI Foundry project as sibling resources. |
| Azure OpenAI deployment | Model endpoint called by the planner, reviewer, synthesizer, and configured worker agent. Calls use the account's Azure OpenAI endpoint. |
| Azure AI Foundry project | Provisioned under the same Azure AI Services account. Its endpoint, role assignment, and sandbox egress rule are configured, but the current workflow does not call the project API. |
| User-assigned managed identities | The orchestrator identity pulls its image, calls Azure OpenAI, and manages sandbox resources. The sandbox group identity pulls worker images and supplies the identity used for model-token injection on sandbox egress. |
| Application Insights and Log Analytics | Application Insights receives orchestrator telemetry and is linked to the Log Analytics workspace. The managed environment sends container platform logs to Log Analytics. |

### Identity and network flow

- The orchestrator uses `DefaultAzureCredential` with its user-assigned managed identity for Azure resource operations and Azure OpenAI calls. The worker client supplies a placeholder authorization value for the sandbox egress policy to replace with an Entra bearer token; no model API key is stored.
- The sandbox group's user-assigned identity is used for ACR image pulls and is the identity referenced by the sandbox egress policy for Entra token injection.
- Sandbox egress uses full traffic inspection and defaults to `Deny`. The policy adds an `Authorization` bearer token for configured Azure OpenAI and Foundry hosts and allows the configured Application Insights telemetry hosts. This is ACA sandbox egress behavior; the template does not deploy a separate proxy service.
- The worker port is exposed for the orchestrator to reach the sandbox worker API. The current worker port configuration uses anonymous port authentication; this is distinct from outbound egress controls.
- Trace context is propagated from the orchestrator into sandboxes when Application Insights is configured.

## Azure OpenAI and Foundry relationship

The Bicep template creates an Azure AI Services account of kind `AIServices`. It creates two sibling resources beneath that account:

1. An account-scoped Azure OpenAI model deployment.
2. An Azure AI Foundry project.

The current agents call the model deployment through `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`. The Foundry project endpoint is supplied as configuration and the related permissions and egress rule are provisioned, but no current planner, reviewer, synthesizer, or worker code calls the Foundry project API. Adding a project API workflow would be a separate application change.

## Configuration and operating limits

The orchestrator reads settings from environment variables. The main workflow controls are:

| Setting | Default | Effect |
| --- | --- | --- |
| `MAX_PARALLEL_WORKERS` | `6` | Maximum number of concurrent sandbox executions per orchestrator process. |
| `MAX_REVIEW_WAVES` | `2` | Maximum review-wave count used to bound follow-up execution. |
| `SANDBOX_TIMEOUT_SECONDS` | `180` | Timeout for the worker `/execute` request. |
| `AZURE_OPENAI_ENDPOINT` | empty | Azure OpenAI account endpoint used by agents. |
| `AZURE_OPENAI_DEPLOYMENT` | `gpt-4o` | Model deployment name used by agents. |
| `FOUNDRY_PROJECT_ENDPOINT` | empty | Configured Foundry project endpoint; not called by the current workflow. |

Infrastructure outputs and additional settings are defined in `infra/main.bicep`, `infra/main.bicepparam`, and `orchestrator/config.py`.

## Deployment technology

- **Bicep** provisions Azure resources and role assignments.
- **Azure Developer CLI (`azd`)** connects the infrastructure deployment to the application build and deployment workflow.
- **Docker** packages the orchestrator and worker services. The `azd` post-provision hook builds and pushes the worker image to ACR; the orchestrator image is deployed as the Container App service.
- **Python 3.12+** is the application runtime specified by the project documentation.

For sign-in, deployment, local operation, and teardown commands, see the [project README](../README.md).

## Code map

| Path | Contains |
| --- | --- |
| `orchestrator/main.py` | FastAPI routes and SSE progress stream. |
| `orchestrator/workflow/engine.py` | Planning, parallel task execution, review loop, and synthesis coordination. |
| `orchestrator/workflow/` | Planner, reviewer, and synthesizer agents. |
| `orchestrator/sandbox_manager.py` | Sandbox lifecycle, worker dispatch, egress policy, and cleanup. |
| `orchestrator/schemas/` | Structured task, finding, review, and result models. |
| `swarm-worker/worker_service.py` | Worker health and execution HTTP endpoints. |
| `swarm-worker/worker_agent.py` and `swarm-worker/tools/` | Worker reasoning and task tools. |
| `infra/main.bicep` | Azure resource definitions, identities, and role assignments. |
