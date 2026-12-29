# High-Level Architecture

This view shows the runtime request path and the main service boundaries. It reflects the current implementation in `orchestrator/` and `swarm-worker/`.

```mermaid
flowchart LR
    Client["User or client"] -->|HTTPS request| Ingress["Container Apps external ingress<br/>target port 8000"]

    subgraph AppEnv["Azure Container Apps managed environment"]
        Ingress --> API["Orchestrator Container App<br/>FastAPI REST and SSE"]
        API --> Engine["Swarm workflow engine"]
        Engine -->|plan objective| Planner["Planner agent"]
        Planner -->|task plan| Engine
        Engine -->|parallel task wave| Manager["Sandbox manager"]
        Manager -->|worker findings| Engine
        Engine -->|aggregate findings| Reviewer["Reviewer agent"]
        Reviewer -->|approval or follow-up tasks| Engine
        Engine -->|approved findings| Synth["Synthesizer agent"]
        Synth -->|final report| API
    end

    subgraph SandboxGroup["Azure Container Apps Sandbox Group"]
        GroupControl["Sandbox group control plane"]
        Sandboxes["Ephemeral Linux microVMs<br/>one worker sandbox per subtask<br/>worker API on port 8080"]
        Egress["Per-sandbox egress policy<br/>default deny; selected host rules"]
        GroupControl -->|start one per task| Sandboxes
        Sandboxes --> Egress
    end

    Manager -->|ensure image and create sandbox| GroupControl
    Manager -->|POST /execute| Sandboxes
    ACR["Azure Container Registry<br/>worker image"] -->|disk image source| GroupControl

    Model["Azure AI Services<br/>Azure OpenAI deployment"]
    Planner -->|model call with orchestrator identity| Model
    Reviewer -->|review call with orchestrator identity| Model
    Synth -->|synthesis call with orchestrator identity| Model
    Egress -->|matched endpoint: inject Entra bearer token| Model

    API -->|JSON result or SSE progress| Client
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
    class Sandboxes,Egress sandbox
    class ACR,Model azure
    class Insights,Logs observability
```

## Runtime flow

1. A client calls `POST /api/swarm/execute` or `POST /api/extract/document`; progress can also be streamed from `/api/swarm/stream`.
2. The planner produces subtasks. The workflow engine dispatches the wave concurrently, subject to the configured worker limit.
3. The sandbox manager creates an ephemeral sandbox for each subtask, sends its task payload to the worker's `/execute` endpoint, collects each finding, and deletes the sandbox.
4. The reviewer approves the findings or supplies bounded follow-up tasks. The engine repeats the sandbox wave when needed, then the synthesizer produces the final result.

## Security and scope

- The orchestrator uses its user-assigned managed identity for Azure OpenAI calls.
- Worker model calls pass through the ACA sandbox egress policy. Unmatched outbound hosts are denied; configured model hosts receive an Authorization bearer token derived from the sandbox group's managed identity.
- The template configures this behavior in ACA. It does not deploy a separate egress proxy service.
- The Foundry project is provisioned and its endpoint is included in sandbox configuration, but the current workflow code does not call that endpoint.
