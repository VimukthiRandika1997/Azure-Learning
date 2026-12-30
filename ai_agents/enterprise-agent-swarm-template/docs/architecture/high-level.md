# High-Level Architecture

The main request path reads top to bottom, with model, registry, and telemetry services branching alongside it. Model calls try the Foundry project deployment first and use the Azure OpenAI deployment as fallback. This view reflects the current implementation in `orchestrator/` and `swarm-worker/`.

![High-level architecture with Azure service icons](high-level.svg)

The rendered diagram uses official Azure Architecture Icons V25. The Mermaid source remains available below for editing the logical flow.

<details>
<summary>Mermaid source</summary>

```mermaid
flowchart TB
    Client["User or client"] -->|1. Submit objective over HTTPS| Ingress["Container Apps external ingress<br/>target port 8000"]

    subgraph AppEnv["Azure Container Apps managed environment"]
        Ingress -->|1. Route to port 8000| API["Orchestrator Container App<br/>FastAPI REST and SSE"]
        API -->|1. Start workflow| Engine["Swarm workflow engine"]
        Engine -->|2. Plan objective| Planner["Planner agent"]
        Planner -->|2. Return task plan| Engine
        Engine -->|3. Dispatch parallel task wave| Manager["Sandbox manager"]
        Manager -->|3e. Send findings to engine| Engine
        Engine -->|4. Review aggregate findings| Reviewer["Reviewer agent"]
        Reviewer -->|4. Approve or return follow-up tasks| Engine
        Engine -->|5. Send approved findings| Synth["Synthesizer agent"]
        Synth -->|5. Return final report| API
    end

    subgraph SandboxGroup["Azure Container Apps Sandbox Group"]
        GroupControl["Sandbox group control plane"]
        Sandboxes["Ephemeral Linux microVMs<br/>one worker sandbox per subtask<br/>worker API on port 8080"]
        Egress["Per-sandbox egress policy<br/>default deny; selected host rules"]
        GroupControl -->|3b. Start one sandbox per task| Sandboxes
        Sandboxes -->|3. Optional worker model request| Egress
    end

    Manager -->|3a. Ensure image and create sandbox| GroupControl
    Manager -->|3c. POST task to /execute| Sandboxes
    Sandboxes -->|3d. Return WorkerFinding| Manager
    ACR["Azure Container Registry<br/>worker image"] -->|disk image source| GroupControl

    AIAccount["Azure AI Services account<br/>Foundry-enabled resource"]
    Deployment["Azure OpenAI model deployment<br/>account-scoped fallback"]
    Foundry["Azure AI Foundry project<br/>primary model deployment"]
    AIAccount --> Deployment
    AIAccount --> Foundry
    Planner -->|2. Foundry-first model call| Foundry
    Reviewer -->|4. Foundry-first review call| Foundry
    Synth -->|5. Foundry-first synthesis call| Foundry
    Planner -.->|AOAI fallback on availability errors| Deployment
    Reviewer -.->|AOAI fallback on availability errors| Deployment
    Synth -.->|AOAI fallback on availability errors| Deployment
    Egress -->|3. Foundry-first; inject Entra token| Foundry
    Egress -.->|AOAI fallback; inject Entra token| Deployment

    API -->|6. Return JSON result or SSE progress| Client
    API -.->|OpenTelemetry| Insights["Application Insights"]
    AppEnv -.->|container logs| Logs["Log Analytics"]
    Insights -.->|workspace linked| Logs

    classDef actor fill:#f3f4f6,stroke:#64748b,color:#0f172a
    classDef app fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef sandbox fill:#fff7ed,stroke:#ea580c,color:#7c2d12
    classDef azure fill:#ecfdf5,stroke:#059669,color:#064e3b
    classDef observability fill:#f5f3ff,stroke:#7c3aed,color:#4c1d95
    class Client actor
    class Ingress,API,Engine,Planner,Manager,Reviewer,Synth app
    class GroupControl,Sandboxes,Egress sandbox
    class ACR,AIAccount,Deployment,Foundry azure
    class Insights,Logs observability
```

</details>

## Numbered flow

1. The client submits an objective through the external ingress; the API starts the workflow.
2. The planner creates a task plan through the Foundry project endpoint, using the orchestrator identity. It falls back to Azure OpenAI if Foundry is unavailable.
3. The engine fans tasks out to ephemeral sandboxes. Each worker returns a finding; optional worker model calls use the sandbox egress policy and the same Foundry-first fallback order.
4. The reviewer checks the combined findings. If follow-up tasks are needed, the workflow loops back to step 3 within the configured review-wave limit.
5. The synthesizer combines the approved findings into the final report using Foundry first and Azure OpenAI as fallback.
6. The API returns the result as JSON or streams progress through SSE.

## Runtime flow

1. A client calls `POST /api/swarm/execute` or `POST /api/extract/document`; progress can also be streamed from `/api/swarm/stream`.
2. The planner produces subtasks. The workflow engine dispatches the wave concurrently, subject to the configured worker limit.
3. The sandbox manager creates an ephemeral sandbox for each subtask, sends its task payload to the worker's `/execute` endpoint, collects each finding, and deletes the sandbox.
4. The reviewer approves the findings or supplies bounded follow-up tasks. The engine repeats the sandbox wave when needed, then the synthesizer produces the final result.

## Security and scope

- The orchestrator uses its user-assigned managed identity for Foundry and Azure OpenAI calls. It requires `Foundry User` and `Cognitive Services OpenAI User` access.
- Worker model calls pass through the ACA sandbox egress policy. Unmatched outbound hosts are denied; the Foundry and Azure OpenAI endpoints receive provider-specific Entra bearer tokens from the sandbox group's managed identity.
- The template configures this behavior in ACA. It does not deploy a separate egress proxy service.
- Planner, reviewer, synthesizer, and worker calls use `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_MODEL_DEPLOYMENT` first. When Foundry is unavailable, they use the account-scoped Azure OpenAI deployment through `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`.

Azure service icons are from Microsoft's [Azure Architecture Icons](https://learn.microsoft.com/en-us/azure/architecture/icons/) set. The SVG is generated from the local icon assets with `node docs/architecture/render-diagrams.mjs`.
