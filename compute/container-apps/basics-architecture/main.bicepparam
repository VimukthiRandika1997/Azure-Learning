using './main.bicep'

// ============================================================================
// Existing Cosmos DB & Parameterized Database / Containers
// ============================================================================
param cosmosAccountName = 'dev-cosmos-db'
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

// ============================================================================
// Container App & Environment Configuration
// ============================================================================
param containerAppEnvironmentName = 'cae-myapp-dev'
param logAnalyticsWorkspaceName = 'law-myapp-dev'
param containerAppName = 'ca-myapp-api'
param containerImage = 'mcr.microsoft.com/k8se/quickstart:latest'
param cpu = '0.5'
param memory = '1.0Gi'
param targetPort = 80
param minReplicas = 0
param maxReplicas = 5
