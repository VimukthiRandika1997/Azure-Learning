# Azure Container App with Parameterized Azure Cosmos DB (Bicep)

This repository contains modular Azure Bicep templates to deploy an **Azure Container App** (with a new **Container Apps Managed Environment** and **Log Analytics Workspace**) connected securely via **Managed Identity (RBAC)** to an **existing Azure Cosmos DB (NoSQL / SQL API) account** with parameterized databases and containers.

---

## Architecture

A full Draw.io architecture diagram is available in [`architecture.drawio`](./architecture.drawio) (open via [app.diagrams.net](https://app.diagrams.net/) or the VS Code Draw.io Integration extension).

```mermaid
flowchart LR
    Client["HTTPS Client"] -->|HTTPS :443| CA["Azure Container App<br/>(modules/container-app.bicep)"]

    subgraph AppRG["Application Resource Group"]
        subgraph CAE["Container Apps Environment (modules/container-app-environment.bicep)"]
            CA
            MI["Managed Identity<br/>(System / User-Assigned)"]
            CA --- MI
        end
        LAW["Log Analytics Workspace"]
        CAE -->|Logs| LAW
    end

    subgraph CosmosRG["Cosmos DB Resource Group (Same or Cross-RG)"]
        subgraph CosmosAccount["Existing Azure Cosmos DB Account"]
            RBAC["SQL Role Assignment<br/>(Built-in Data Contributor)"]
            subgraph SQLDB["Parameterized SQL Database (cosmosDatabaseName)"]
                C1["Container: users (/userId)"]
                C2["Container: orders (/customerId)"]
                CN["Container: ..."]
            end
        end
    end

    MI -.->|1. Entra ID Token Auth| RBAC
    CA -->|2. SDK Data Plane Queries<br/>COSMOS_ENDPOINT| SQLDB
```

---

## Repository Structure

| File                                                                                    | Description                                                                                                                                                                                           |
| :-------------------------------------------------------------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`main.bicep`](./main.bicep)                                                           | Entry-point template orchestrating all modules and cross-resource-group scoping.                                                                                                                      |
| [`main.bicepparam`](./main.bicepparam)                                                 | Sample Bicep parameters file configuring the existing Cosmos DB account, database, containers, and Container App settings.                                                                            |
| [`modules/cosmos-db.bicep`](./modules/cosmos-db.bicep)                                 | References the existing Cosmos DB account (`Microsoft.DocumentDB/databaseAccounts`), creates/updates the parameterized SQL database and containers, and exports the `cosmosContainerConfig` type. |
| [`modules/container-app-environment.bicep`](./modules/container-app-environment.bicep) | Deploys a Log Analytics Workspace and Container Apps Managed Environment (Consumption profile).                                                                                                       |
| [`modules/container-app.bicep`](./modules/container-app.bicep)                         | Deploys the Azure Container App with Managed Identity and injects Cosmos DB connection details as environment variables.                                                                              |
| [`modules/cosmos-role-assignment.bicep`](./modules/cosmos-role-assignment.bicep)       | Assigns the **Cosmos DB Built-in Data Contributor** role (`00000000-0000-0000-0000-000000000002`) to the Container App's Managed Identity.                                                    |
| [`architecture.drawio`](./architecture.drawio)                                         | Editable Draw.io architecture diagram with Azure icons.                                                                                                                                               |

---

## Environment Variables Injected into the Container App

The Container App automatically receives the following environment variables so your application can connect using `DefaultAzureCredential` without storing keys or connection strings:

| Environment Variable      | Description                                                                   | Example Value                                                   |
| :------------------------ | :---------------------------------------------------------------------------- | :-------------------------------------------------------------- |
| `COSMOS_ENDPOINT`       | Document endpoint URI of the existing Cosmos DB account                       | `https://my-existing-cosmos-account.documents.azure.com:443/` |
| `COSMOS_DATABASE_NAME`  | Parameterized Cosmos DB database name                                         | `app-db`                                                      |
| `COSMOS_CONTAINER_NAME` | Primary (first) container name in `cosmosContainers`                        | `users`                                                       |
| `COSMOS_CONTAINERS`     | Comma-separated list of all parameterized container names                     | `users,orders`                                                |
| `AZURE_CLIENT_ID`       | *(Optional)* Client ID injected when using a User-Assigned Managed Identity | `00000000-0000-0000-0000-000000000000`                        |

---

## How to Deploy

### Prerequisites

- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) with the Bicep CLI installed (`az bicep version`)
- An existing **Azure Cosmos DB for NoSQL** account
- Permissions to create resources and assign roles (`Owner` or `Contributor` + `User Access Administrator` / Cosmos DB account contributor)

### 1. Configure Parameters

Edit [`main.bicepparam`](./main.bicepparam) to match your environment:

```bicep
using './main.bicep'

param cosmosAccountName = 'my-existing-cosmos-account'
// Uncomment if the existing Cosmos DB account is in a different Resource Group:
// param cosmosAccountResourceGroupName = 'rg-shared-data'

param cosmosDatabaseName = 'app-db'

param cosmosContainers = [
  {
    name: 'users'
    partitionKeyPath: '/userId'
  }
  {
    name: 'orders'
    partitionKeyPath: '/customerId'
    defaultTtl: -1
  }
]
```

### 2. Validate & Preview Changes (What-If)

```powershell
az deployment group what-if `
  --resource-group <your-resource-group> `
  --template-file main.bicep `
  --parameters main.bicepparam
```

### 3. Deploy

```powershell
az deployment group create `
  --resource-group <your-resource-group> `
  --template-file main.bicep `
  --parameters main.bicepparam
```

---

## Approximated Monthly Cost

Estimated monthly costs in USD (East US / West Europe retail pay-as-you-go rates) based on the default configuration in [`main.bicepparam`](./main.bicepparam) (`0.5 vCPU`, `1.0 GiB RAM`, `minReplicas: 1`, `maxReplicas: 5`):

### 1. Summary by Environment Profile

| Workload Profile                                                                             | Container App                    | Cosmos DB (Incremental) | Log Analytics                 | **Estimated Total / Month** |
| :------------------------------------------------------------------------------------------- | :------------------------------- | :---------------------- | :---------------------------- | :-------------------------------- |
| **Dev / Test (Scale to Zero)** (`minReplicas: 0`, Serverless or Free Tier Cosmos DB) | $0 – $2 *(within free grant)* | $0 – $2                | $0 *(under 5 GB free tier)* | **~$0 – $4 / mo**          |
| **Default Config (Light/Moderate Traffic)** (`minReplicas: 1`, Serverless Cosmos DB) | ~$10 – $15                      | $1 – $5                | $0 – $3                      | **~$11 – $23 / mo**        |
| **Production (1–2 Active Replicas + Provisioned 400 RU/s Shared DB)**                 | ~$33 – $65                      | ~$24                    | ~$5 – $10                    | **~$62 – $100 / mo**       |

### 2. Component-by-Component Breakdown

#### A. Azure Container App ([`modules/container-app.bicep`](./modules/container-app.bicep))

- **Monthly Free Grant**: First **180,000 vCPU-seconds**, **360,000 GiB-seconds**, and **2 million HTTP requests** per subscription per month are **free**.
- **With `minReplicas = 1` (`0.5 vCPU`, `1.0 GiB RAM`)**:
  - **Idle state** (container running, waiting for requests): billed at reduced idle rates (`$0.000003/vCPU-sec` and `$0.000003/GiB-sec`) → **~$10.05 / month** after the free grant.
  - **Active state** (processing requests continuously 24/7): vCPU bills at active rate (`$0.000024/vCPU-sec`) → **~$33.50 / month** per replica.
- **With `minReplicas = 0`**: Scales to zero when idle; you only pay while requests are actively processed (**~$0 / month** for low traffic).

#### B. Azure Cosmos DB — Database & Containers ([`modules/cosmos-db.bicep`](./modules/cosmos-db.bicep))

Since you already have an existing Cosmos DB account, the incremental cost of provisioning `app-db` and the `users` / `orders` containers depends on your account's capacity mode:

- **Serverless Account** *(no throughput params set)*: **$0 base cost**. You pay **$0.25 per 1M Request Units (RUs)** consumed + **$0.25 / GB / month** storage.
- **Provisioned Throughput (Shared Database Level)**: Setting `cosmosDatabaseThroughput = 400` (minimum manual RU/s shared across both `users` and `orders`) costs **~$24 / month** (or **$0** if your existing account has the **Cosmos DB Free Tier** 1,000 RU/s available).
- **Provisioned Throughput (Dedicated per Container)**: Setting 400 RU/s on each of the 2 containers costs **~$48 / month** (`2 × $24`).

#### C. Log Analytics Workspace ([`modules/container-app-environment.bicep`](./modules/container-app-environment.bicep))

- **Ingestion (`PerGB2018` SKU)**: First **5 GB / month** per billing account is **free**; **~$2.30 – $2.76 / GB** afterward.
- **Retention**: Configured at **30 days**, which is **free**.

#### D. Managed Identity & Cosmos DB RBAC ([`modules/cosmos-role-assignment.bicep`](./modules/cosmos-role-assignment.bicep))

- **Free ($0/month)**.

### Cost Optimization Tip for Dev/Test

To enable scale-to-zero in development or test environments so the Container App incurs near-zero cost when idle, set `minReplicas = 0` in [`main.bicepparam`](./main.bicepparam):

```bicep
param minReplicas = 0
```
