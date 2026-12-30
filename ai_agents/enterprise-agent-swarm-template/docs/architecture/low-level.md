# Low-Level Architecture

This deployment view names the Azure resources, identity assignments, ports, and runtime connections defined by `infra/main.bicep` and the application code. The main dependency path reads top to bottom; peer services and identities sit side by side where practical. Solid arrows show resource relationships, runtime calls, or data flow; dotted arrows show provisioning, identity, or telemetry relationships.

![Low-level deployment architecture with Azure service icons](low-level.svg)

The rendered diagram uses official Azure Architecture Icons V25. The Mermaid source remains available below for editing the logical flow.

<details>
<summary>Mermaid source</summary>

```mermaid
flowchart TB
    Developer["Developer / azd"] -.->|provision Bicep and build/push orchestrator image| ACR
    Developer -.->|postprovision build and push worker image| ACR
    Client["User or client"] -->|1. HTTPS request| Ingress

    subgraph ResourceGroup["Azure resource group"]
        subgraph ACAEnvironment["ACA managed environment"]
            Ingress["External Container Apps ingress<br/>HTTP target port 8000"] -->|1. Route request| Orchestrator["Orchestrator Container App<br/>FastAPI, planner, workflow engine,<br/>reviewer, synthesizer<br/>min 1 / max 5 replicas"]
        end

        ACR["Azure Container Registry<br/>admin user disabled"]

        subgraph SandboxResources["ACA Sandbox Group and runtime"]
            Group["Microsoft.App / sandboxGroups"] -->|3. Use cached image| DiskImage["Worker disk image<br/>cached in sandbox group"]
            DiskImage -->|3. Start isolated worker| Sandbox["Ephemeral sandbox microVM<br/>worker FastAPI on port 8080<br/>anonymous port auth in current code"]
            Sandbox -->|3. Run worker agent| Worker["Worker agent<br/>code and document tools"]
            Worker -->|3. Optional model request| Egress["Sandbox EgressPolicy<br/>Full inspection<br/>default action: Deny"]
        end

        subgraph AIResources["Shared Azure AI Services / Foundry resource"]
            AIAccount["Azure AI Services account"] --> Deployment["Azure OpenAI model deployment<br/>account scope; fallback"]
            AIAccount --> Foundry["Azure AI Foundry project<br/>primary model deployment"]
        end

        AppInsights["Application Insights"] --> LogAnalytics["Log Analytics workspace"]
        ACAEnvironment -.->|container logs| LogAnalytics

        OrchestratorIdentity["User-assigned identity<br/>orchestrator"]
        GroupIdentity["User-assigned identity<br/>sandbox group"]
    end

    Orchestrator -->|6. Return JSON result or SSE progress| Client

    ACR -->|orchestrator image| Orchestrator
    ACR -->|worker image source; pulled by group identity| DiskImage
    Orchestrator -.->|identity attached| OrchestratorIdentity
    Group -.->|identity attached| GroupIdentity
    OrchestratorIdentity -.->|AcrPull| ACR
    OrchestratorIdentity -.->|Cognitive Services OpenAI User| AIAccount
    OrchestratorIdentity -.->|Foundry User| Foundry
    OrchestratorIdentity -.->|Sandbox Group Data Owner| Group
    GroupIdentity -.->|AcrPull| ACR
    GroupIdentity -.->|Cognitive Services OpenAI User| AIAccount
    GroupIdentity -.->|Foundry User| Foundry

    Orchestrator -->|3. Sandbox SDK: ensure image, create and delete| Group
    Orchestrator -->|3c. Health check and POST /execute| Worker
    Worker -->|3d. Return WorkerFinding| Orchestrator
    Orchestrator -->|2, 4, 5. Foundry-first agent calls| Foundry
    Orchestrator -.->|Azure OpenAI fallback when Foundry is unavailable| Deployment
    Egress -->|3. Foundry-first worker call; inject project token| Foundry
    Egress -.->|Azure OpenAI fallback; inject AOAI token| Deployment
    Egress -.->|telemetry host allow-list| AppInsights
    Orchestrator -.->|Azure Monitor OpenTelemetry| AppInsights
    Egress -.->|Foundry host rule configured| Foundry

    classDef actor fill:#f3f4f6,stroke:#64748b,color:#0f172a
    classDef app fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef sandbox fill:#fff7ed,stroke:#ea580c,color:#7c2d12
    classDef azure fill:#ecfdf5,stroke:#059669,color:#064e3b
    classDef identity fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef observability fill:#f5f3ff,stroke:#7c3aed,color:#4c1d95
    class Developer,Client actor
    class Ingress,Orchestrator app
    class Group,DiskImage,Sandbox,Worker,Egress sandbox
    class ACR,AIAccount,Deployment,Foundry azure
    class OrchestratorIdentity,GroupIdentity identity
    class AppInsights,LogAnalytics observability
```

</details>

## Numbered runtime flow

1. The client sends a request through external ingress to the orchestrator API.
2. The planner decomposes the objective and calls the Foundry project deployment with the orchestrator identity. Azure OpenAI is used if Foundry is unavailable.
3. The manager ensures the worker disk image is ready, creates one sandbox per subtask, posts each task to `/execute` (3c), collects the `WorkerFinding` response (3d), and deletes the sandboxes. Worker model calls pass through ACA egress policy.
4. The reviewer evaluates the combined findings. If it requests more work, the engine starts another step 3 wave within the configured limit.
5. The synthesizer calls Foundry first, falls back to Azure OpenAI if needed, and assembles the approved findings into the final report.
6. The API returns the result as JSON or streams progress through SSE.

The numbers mark runtime flow. Deployment, RBAC, and telemetry arrows are cross-cutting relationships and remain unnumbered.


## Deployment details and boundaries

- The Container App has external ingress enabled and targets port 8000. The worker sandbox exposes port 8080 with anonymous port authentication in the current SDK call; the manager invokes it through the sandbox URL returned by ACA.
- The orchestrator identity has `AcrPull`, `Cognitive Services OpenAI User`, `Foundry User`, and `Sandbox Group Data Owner` assignments. The sandbox group identity has `AcrPull`, `Cognitive Services OpenAI User`, and `Foundry User` assignments.
- The sandbox egress policy denies unmatched hosts, applies full traffic inspection, transforms Authorization headers for the configured Azure OpenAI and Foundry hosts, and allows the configured telemetry hosts. No standalone proxy resource is deployed.
- The Foundry project model deployment is the primary provider, selected through `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_MODEL_DEPLOYMENT`. The account-scoped Azure OpenAI deployment remains as fallback through `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`. Worker trace context is passed into the sandbox; the current worker code does not initialize an OpenTelemetry exporter.
- The Azure AI Services account is configured with public network access enabled. This template does not define a VNet, private endpoints, or private Container Apps ingress.
- The ACA managed environment sends platform container logs to Log Analytics. The orchestrator configures Azure Monitor OpenTelemetry with Application Insights, which is linked to the same workspace.

Azure service icons are from Microsoft's [Azure Architecture Icons](https://learn.microsoft.com/en-us/azure/architecture/icons/) set. The SVG is generated from the local icon assets with `node docs/architecture/render-diagrams.mjs`.

## Implementation references

- `infra/main.bicep` — Azure resources, ingress, managed identities, role assignments, logging, and environment settings.
- `orchestrator/main.py` and `orchestrator/workflow/engine.py` — API routes, streaming, fan-out, review loop, and synthesis.
- `orchestrator/sandbox_manager.py` — disk image, sandbox lifecycle, task dispatch, and egress policy.
- `swarm-worker/worker_service.py` and `swarm-worker/worker_agent.py` — sandbox API and worker execution.
