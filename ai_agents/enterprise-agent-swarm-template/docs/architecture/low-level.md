# Low-Level Architecture

This deployment view names the Azure resources, identity assignments, ports, and runtime connections defined by `infra/main.bicep` and the application code. Solid arrows show resource relationships, runtime calls, or data flow; dotted arrows show provisioning, identity, or telemetry relationships.

```mermaid
flowchart LR
    Developer["Developer / azd"] -.->|provision Bicep and build/push orchestrator image| ACR
    Developer -.->|postprovision build and push worker image| ACR
    Client["User or client"] -->|HTTPS| Ingress

    subgraph ResourceGroup["Azure resource group"]
        subgraph ACAEnvironment["ACA managed environment"]
            Ingress["External Container Apps ingress<br/>HTTP target port 8000"] --> Orchestrator["Orchestrator Container App<br/>FastAPI, workflow engine<br/>min 1 / max 5 replicas"]
        end

        ACR["Azure Container Registry<br/>admin user disabled"]

        subgraph SandboxResources["ACA Sandbox Group and runtime"]
            Group["Microsoft.App / sandboxGroups"] --> DiskImage["Worker disk image<br/>cached in sandbox group"]
            DiskImage --> Sandbox["Ephemeral sandbox microVM<br/>worker FastAPI on port 8080<br/>anonymous port auth in current code"]
            Sandbox --> Worker["Worker agent<br/>code and document tools"]
            Worker --> Egress["Sandbox EgressPolicy<br/>Full inspection<br/>default action: Deny"]
        end

        subgraph AIResources["Azure AI resources"]
            AIAccount["Azure AI Services account"] --> Deployment["Azure OpenAI model deployment"]
            AIAccount --> Foundry["Azure AI Foundry project"]
        end

        AppInsights["Application Insights"] --> LogAnalytics["Log Analytics workspace"]
        ACAEnvironment -.->|container logs| LogAnalytics

        OrchestratorIdentity["User-assigned identity<br/>orchestrator"]
        GroupIdentity["User-assigned identity<br/>sandbox group"]
    end

    ACR -->|orchestrator image| Orchestrator
    ACR -->|worker image source; pulled by group identity| DiskImage
    Orchestrator -.->|identity attached| OrchestratorIdentity
    Group -.->|identity attached| GroupIdentity
    OrchestratorIdentity -.->|AcrPull| ACR
    OrchestratorIdentity -.->|Cognitive Services OpenAI User| AIAccount
    OrchestratorIdentity -.->|Sandbox Group Data Owner| Group
    GroupIdentity -.->|AcrPull| ACR
    GroupIdentity -.->|Cognitive Services OpenAI User| AIAccount
    GroupIdentity -.->|Foundry User| Foundry

    Orchestrator -->|Sandbox SDK: ensure image, create and delete| Group
    Orchestrator <-->|health check and POST /execute via returned sandbox URL| Worker
    Orchestrator -->|Azure OpenAI calls using Entra identity| Deployment
    Egress -->|matched model host: set Authorization bearer token| Deployment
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

## Execution sequence

1. `azd` provisions the Bicep resources, builds and pushes the orchestrator image, then runs the post-provision hook that builds the worker image into ACR.
2. The orchestrator uses its identity to authenticate to Azure OpenAI and to manage the sandbox group. The sandbox group identity pulls the worker image and is referenced by the sandbox egress policy.
3. For a task wave, the manager ensures a disk image is ready and asks the sandbox group to start one sandbox per task. It passes task fields, model endpoint settings, and trace context as sandbox environment values.
4. The manager polls the returned port URL, posts the task JSON to `/execute`, and receives a `WorkerFinding`. The worker may call Azure OpenAI; ACA's egress policy applies the host rules and identity token transformation. The manager deletes the sandbox in its cleanup path.
5. The reviewer can request another wave. After approval or the configured wave limit, the synthesizer returns a final result through the REST response or SSE stream.

## Deployment details and boundaries

- The Container App has external ingress enabled and targets port 8000. The worker sandbox exposes port 8080 with anonymous port authentication in the current SDK call; the manager invokes it through the sandbox URL returned by ACA.
- The orchestrator identity has `AcrPull`, `Cognitive Services OpenAI User`, and `Sandbox Group Data Owner` assignments. The sandbox group identity has `AcrPull`, `Cognitive Services OpenAI User`, and `Foundry User` assignments.
- The sandbox egress policy denies unmatched hosts, applies full traffic inspection, transforms Authorization headers for the configured Azure OpenAI and Foundry hosts, and allows the configured telemetry hosts. No standalone proxy resource is deployed.
- The Foundry role and egress rule are provisioned, but no current worker or orchestrator workflow invokes Foundry. Worker trace context is passed into the sandbox; the current worker code does not initialize an OpenTelemetry exporter.
- The Azure AI Services account is configured with public network access enabled. This template does not define a VNet, private endpoints, or private Container Apps ingress.
- The ACA managed environment sends platform container logs to Log Analytics. The orchestrator configures Azure Monitor OpenTelemetry with Application Insights, which is linked to the same workspace.

## Implementation references

- `infra/main.bicep` — Azure resources, ingress, managed identities, role assignments, logging, and environment settings.
- `orchestrator/main.py` and `orchestrator/workflow/engine.py` — API routes, streaming, fan-out, review loop, and synthesis.
- `orchestrator/sandbox_manager.py` — disk image, sandbox lifecycle, task dispatch, and egress policy.
- `swarm-worker/worker_service.py` and `swarm-worker/worker_agent.py` — sandbox API and worker execution.
