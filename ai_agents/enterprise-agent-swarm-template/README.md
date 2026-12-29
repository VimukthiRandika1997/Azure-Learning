# Enterprise Multi-Agent Swarm Template

A production-ready reference architecture and template for orchestrating secure, parallel AI agent swarms on **Azure Container Apps (ACA) Sandboxes**, with **Keyless Auth (Managed Identity)**, **Layer-7 Default-Deny Egress Control**, and a **Self-Correcting Reviewer Loop**.

---

## 1. Architectural Overview

Traditional agent architectures either execute tools in shared containers (risking prompt injection, host breakout, or cross-tenant data contamination) or process tasks sequentially (creating severe latency bottlenecks).

This template provides an **orchestrated multi-agent fan-out architecture**:

1. **Planner Agent:** Dynamically decomposes a complex objective or large document into 2–6 independent subtasks.
2. **Parallel Ephemeral Sandboxes (ACA Sandboxes):** Each subtask runs concurrently in its own dedicated, hardware-isolated Linux microVM provisioned in sub-seconds.
3. **Keyless L7 Network Security:** Sandboxes have a default-deny egress policy. Model endpoints are accessed via an egress proxy that transparently injects Azure Entra ID tokens—**no API keys or credentials ever enter the sandbox**.
4. **Autonomous Worker Execution:** Workers execute Python scripts, bash commands, OCR tools, or table parsers in true isolation.
5. **Reviewer & Reflection Loop:** A Reviewer agent audits collected findings against mathematical constraints and completeness criteria. If gaps or discrepancies exist, it triggers a bounded follow-up wave.
6. **Synthesizer / Deliverable Generator:** Combines verified findings into an executive report, structured JSON dossier, or reconciled ledger.

```
                         [User / Business Request]
                                    │
                                    ▼
                         [Planner / Decomposer]
                                    │
        ┌───────────────────────────┼───────────────────────────┐
        ▼ (Fan-Out)                 ▼ (Fan-Out)                 ▼ (Fan-Out)
  [Sandbox Agent 1]           [Sandbox Agent 2]           [Sandbox Agent N]
 ┌─────────────────┐         ┌─────────────────┐         ┌─────────────────┐
 │ Hardware MicroVM│         │ Hardware MicroVM│         │ Hardware MicroVM│
 │ Default-Deny Net│         │ Default-Deny Net│         │ Default-Deny Net│
 │ Keyless Auth    │         │ Keyless Auth    │         │ Keyless Auth    │
 │ Code / Bash Tool│         │ Code / Bash Tool│         │ Code / Bash Tool│
 └────────┬────────┘         └────────┬────────┘         └────────┬────────┘
          │                           │                           │
          └───────────────────────────┼───────────────────────────┘
                                      ▼ (Fan-In / Collector)
                           [Reviewer / Auditor Agent]
                                      │
                         ┌────────────┴────────────┐
                         ▼ (Gaps / Inconsistencies)▼ (Approved)
                [Loop to Planner]           [Synthesizer / Output]
```

---

## 2. Repository Layout

```
enterprise-agent-swarm-template/
├── azure.yaml                         # Azure Developer CLI (azd) configuration & build hooks
├── .gitignore
├── infra/                             # Infrastructure-as-Code (Bicep)
│   ├── main.bicep                     # Full deployment: ACA, ACR, Sandboxes, OpenAI, UAMI, RBAC
│   ├── main.bicepparam                # Parameter configuration (model, SKU, capacities)
│   └── bicepconfig.json               # Bicep linter rules
├── orchestrator/                      # Orchestrator FastAPI service & Agent Swarm core
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── config.py                      # Strongly-typed environment settings
│   ├── observability.py               # OpenTelemetry & App Insights distributed tracing
│   ├── sandbox_manager.py             # Async ACA Sandboxes lifecycle manager (create, exec, egress, clean)
│   ├── main.py                        # FastAPI entrypoint, REST API & real-time SSE streaming
│   ├── workflow/                      # Orchestrator multi-agent workflow
│   │   ├── __init__.py
│   │   ├── planner.py                 # Planner agent (task/document sharding)
│   │   ├── reviewer.py                # Reviewer/Auditor agent (reflection loop)
│   │   ├── synthesizer.py             # Synthesizer agent (final compilation)
│   │   └── engine.py                  # Swarm graph engine coordinating the loop
│   └── schemas/                       # Pydantic structured output models
│       ├── __init__.py
│       ├── task_schemas.py            # Generic task & execution models
│       └── document_schemas.py        # Specialized document extraction models
├── swarm-worker/                      # Reusable Sandbox Worker Agent Container
│   ├── Dockerfile                     # Base Linux with Python, bash, OCR, and PDF tools
│   ├── requirements.txt
│   ├── build.sh                       # POSIX remote container build to ACR
│   ├── build.ps1                      # Windows PowerShell remote container build to ACR
│   ├── worker_service.py              # Worker HTTP service listening on port 8080
│   ├── worker_agent.py                # Autonomous agent runtime with tool execution
│   └── tools/                         # Pluggable tools inside sandbox
│       ├── __init__.py
│       ├── code_tool.py               # Sandboxed shell & Python script execution
│       └── doc_extractor_tool.py      # PDF parsing, table extraction & math reconciliation
└── examples/                          # Ready-to-run examples & client scripts
    ├── document_extraction_demo.py    # Enterprise multi-page document extraction client
    └── test_local_workflow.py         # Local / mock smoke test script
```

---

## 3. Enterprise Use-Cases & Document Data Extraction

### Document Data Extraction (IDP / Financial & Legal Dossiers)

* **Sharded Processing:** 500-page loan, mortgage, or clinical study dossiers are sharded by section across parallel sandboxes.
* **Ad-Hoc Code Generation:** If a table has complex nested headers or non-standard formatting, the worker agent inside the sandbox writes and runs custom Python scripts (`pandas`, `pdfplumber`, `regex`) to extract and clean the data.
* **Math Reconciliation & Self-Correction:** The Reviewer verifies mathematical invariants (e.g. `Sum(line_items) == Subtotal`, `Revenue - Expenses == NOI`). If numbers do not match, the Reviewer dispatches a targeted re-extraction sandbox to re-examine specific pages.
* **Zero Host Vulnerability:** Malicious documents with embedded prompt injections or parser exploits are quarantined inside disposable microVMs.

### Additional Enterprise Scenarios

* **Financial M&A Due Diligence:** Fanning out across multiple companies, SEC filings, debt covenants, and market databases.
* **Security & Vulnerability Triage:** Executing and analyzing untrusted code snippets in quarantined microVMs with strict egress logging.
* **Claims Processing:** Concurrently verifying repair invoices, policy clauses, and police reports.

---

## 4. Prerequisites

1. [Python 3.12+](https://www.python.org/downloads/)
2. [Azure Developer CLI (`azd`)](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd)
3. [Azure CLI (`az`)](https://learn.microsoft.com/cli/azure/install-azure-cli)
4. An active Azure subscription with permission to create resource groups and role assignments (e.g. Owner or Contributor + User Access Administrator).
5. Quota for your target OpenAI model (e.g. `gpt-4o` or `gpt-5.6-luna`).

---

## 5. Deployment Guide (`azd`)

### Step 1: Authenticate

```shell
azd auth login
az login
```

### Step 2: Initialize Environment

```shell
cd enterprise-agent-swarm-template
azd env new
```

Choose an environment name (e.g. `swarm-prod`), subscription, and location supporting ACA Sandboxes (e.g. `eastus`, `westus3`, `swedencentral`).

### Step 3: Deploy All Infrastructure & Code

```shell
azd up
```

`azd up` will:

1. Provision all Azure resources via `infra/main.bicep` (ACR, Azure OpenAI, Foundry, ACA Environment, Sandbox Group, Managed Identities, RBAC).
2. Execute the post-provision hook to build the `swarm-worker:latest` container remotely in ACR.
3. Build and deploy the Orchestrator container app.

### Step 4: Verify Deployment

To retrieve the live orchestrator URL:

```shell
azd env get-value orchestratorUrl
```

### Step 5: Teardown

```shell
azd down
```

---

## 6. Running Locally / Testing

### Quick Smoke Test (No Cloud Deployment Required)

You can test the entire workflow engine, state transitions, and event emission locally with mock sandboxes:

```shell
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
# source .venv/bin/activate

pip install -r orchestrator/requirements.txt
python examples/test_local_workflow.py
```

### Running the Orchestrator Locally

Set your local environment variables in `.env` (referencing your Azure OpenAI / ACA deployment) and run:

```shell
cd orchestrator
uvicorn main:app --reload --port 8000
```

### Testing Document Extraction Demo

In a separate terminal:

```shell
python examples/document_extraction_demo.py
```

---

## 7. Customization Guide

### How to Add Custom Tools to Worker Sandboxes

1. Add new Python packages to `swarm-worker/requirements.txt`.
2. Add tool functions under `swarm-worker/tools/` (e.g., database connectors, specialized OCR models).
3. Expose the tool to `swarm-worker/worker_agent.py`.
4. Rebuild the worker container using `az acr build`:
   ```shell
   # Windows PowerShell:
   pwsh -File swarm-worker/build.ps1
   # POSIX:
   bash swarm-worker/build.sh
   ```

### How to Adjust Network Egress Policies

In `orchestrator/sandbox_manager.py`, the `_build_egress_policy()` method controls all outbound traffic:

* `default_action="Deny"` ensures zero external traffic by default.
* `EgressRule(type="Transform")` injects Entra ID tokens to specific Azure APIs.
* To allow an internal enterprise API, add an `EgressHostRule(pattern="api.mycompany.internal", action="Allow")`.
