targetScope = 'resourceGroup'

import { cosmosContainerConfig } from './modules/cosmos-db.bicep'

// ============================================================================
// General Parameters
// ============================================================================

@description('Location for deployed resources')
param location string = resourceGroup().location

@description('Tags to apply to all created resources')
param tags object = {
  environment: 'dev'
  managedBy: 'bicep'
}

// ============================================================================
// Existing Cosmos DB & Parameterized Database / Containers
// ============================================================================

@description('Name of the existing Azure Cosmos DB account')
param cosmosAccountName string

@description('Resource Group name where the existing Cosmos DB account resides (defaults to current resource group)')
param cosmosAccountResourceGroupName string = resourceGroup().name

@description('Name of the Cosmos DB SQL database to create/update and connect to')
param cosmosDatabaseName string

@description('List of Cosmos DB SQL containers to create/update and expose to the Container App')
param cosmosContainers cosmosContainerConfig[] = [
  {
    name: 'items'
    partitionKeyPath: '/id'
  }
]

@description('Optional manual throughput (RU/s) at the database level. Leave null for serverless or container-level throughput.')
param cosmosDatabaseThroughput int?

@description('Optional autoscale max throughput (RU/s) at the database level. Leave null for serverless or manual throughput.')
param cosmosDatabaseAutoscaleMaxThroughput int?

@description('Cosmos DB Built-in Data Role ID: 00000000-0000-0000-0000-000000000002 (Data Contributor) or 00000000-0000-0000-0000-000000000001 (Data Reader)')
@allowed([
  '00000000-0000-0000-0000-000000000001'
  '00000000-0000-0000-0000-000000000002'
])
param cosmosRoleDefinitionIdGuid string = '00000000-0000-0000-0000-000000000002'

@description('If true, scopes the Cosmos DB RBAC role assignment only to the specified database rather than the whole Cosmos DB account')
param scopeRoleToDatabaseOnly bool = false

// ============================================================================
// Container Apps Environment & Log Analytics Parameters
// ============================================================================

@description('Name of the Container Apps Managed Environment')
param containerAppEnvironmentName string = 'cae-${uniqueString(resourceGroup().id)}'

@description('Name of the Log Analytics Workspace')
param logAnalyticsWorkspaceName string = 'law-${uniqueString(resourceGroup().id)}'

// ============================================================================
// Container App Parameters
// ============================================================================

@description('Name of the Azure Container App')
param containerAppName string = 'ca-${uniqueString(resourceGroup().id)}'

@description('Container image to deploy')
param containerImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

@description('CPU cores allocated to the container (e.g., 0.5, 1.0)')
param cpu string = '0.5'

@description('Memory allocated to the container (e.g., 1.0Gi, 2.0Gi)')
param memory string = '1.0Gi'

@description('Enable HTTP ingress for the Container App')
param enableIngress bool = true

@description('Allow external HTTP traffic to the Container App')
param externalIngress bool = true

@description('Target port exposed by the container')
param targetPort int = 8080

@description('Minimum number of replicas')
param minReplicas int = 1

@description('Maximum number of replicas')
param maxReplicas int = 5

@description('Optional resource ID of an existing User-Assigned Managed Identity. Leave empty to use System-Assigned Managed Identity.')
param userAssignedIdentityId string = ''

@description('Optional Principal ID of the User-Assigned Managed Identity (used for role assignment when userAssignedIdentityId is specified)')
param userAssignedIdentityPrincipalId string = ''

@description('Optional Client ID of the User-Assigned Managed Identity (injected as AZURE_CLIENT_ID when provided)')
param userAssignedIdentityClientId string = ''

@description('Optional Azure Container Registry login server (e.g., myregistry.azurecr.io)')
param containerRegistryServer string = ''

@description('Additional environment variables to pass to the Container App')
param additionalEnvVars array = []

// ============================================================================
// Modules
// ============================================================================

// 1. Provision/Update Cosmos DB SQL Database and Containers in the existing account
module cosmosDb './modules/cosmos-db.bicep' = {
  name: 'deploy-cosmos-db-resources'
  scope: resourceGroup(cosmosAccountResourceGroupName)
  params: {
    cosmosAccountName: cosmosAccountName
    cosmosDatabaseName: cosmosDatabaseName
    cosmosContainers: cosmosContainers
    databaseThroughput: cosmosDatabaseThroughput
    databaseAutoscaleMaxThroughput: cosmosDatabaseAutoscaleMaxThroughput
  }
}

// 2. Provision Log Analytics Workspace and Container Apps Environment
module containerAppEnvironment './modules/container-app-environment.bicep' = {
  name: 'deploy-container-app-env'
  params: {
    location: location
    tags: tags
    logAnalyticsWorkspaceName: logAnalyticsWorkspaceName
    containerAppEnvironmentName: containerAppEnvironmentName
  }
}

// 3. Provision the Container App with Cosmos DB environment variables and Managed Identity
module containerApp './modules/container-app.bicep' = {
  name: 'deploy-container-app'
  params: {
    location: location
    tags: tags
    containerAppName: containerAppName
    containerAppEnvironmentId: containerAppEnvironment.outputs.environmentId
    containerImage: containerImage
    cpu: cpu
    memory: memory
    enableIngress: enableIngress
    externalIngress: externalIngress
    targetPort: targetPort
    minReplicas: minReplicas
    maxReplicas: maxReplicas
    cosmosEndpoint: cosmosDb.outputs.cosmosEndpoint
    cosmosDatabaseName: cosmosDb.outputs.databaseName
    cosmosContainerNames: cosmosDb.outputs.containerNames
    userAssignedIdentityId: userAssignedIdentityId
    userAssignedIdentityClientId: userAssignedIdentityClientId
    containerRegistryServer: containerRegistryServer
    additionalEnvVars: additionalEnvVars
  }
}

// 4. Grant the Container App Managed Identity access to Cosmos DB Data Plane via RBAC
module cosmosRoleAssignment './modules/cosmos-role-assignment.bicep' = {
  name: 'deploy-cosmos-role-assignment'
  scope: resourceGroup(cosmosAccountResourceGroupName)
  params: {
    cosmosAccountName: cosmosAccountName
    cosmosDatabaseName: cosmosDatabaseName
    principalId: !empty(userAssignedIdentityPrincipalId)
      ? userAssignedIdentityPrincipalId
      : containerApp.outputs.systemAssignedPrincipalId
    roleDefinitionIdGuid: cosmosRoleDefinitionIdGuid
    scopeRoleToDatabaseOnly: scopeRoleToDatabaseOnly
  }
}

// ============================================================================
// Outputs
// ============================================================================

@description('Resource ID of the deployed Container App')
output containerAppId string = containerApp.outputs.containerAppId

@description('FQDN of the deployed Container App')
output containerAppFqdn string = containerApp.outputs.fqdn

@description('Principal ID of the Container App System-Assigned Managed Identity')
output containerAppPrincipalId string = containerApp.outputs.systemAssignedPrincipalId

@description('Cosmos DB endpoint connected to the Container App')
output cosmosEndpoint string = cosmosDb.outputs.cosmosEndpoint

@description('Cosmos DB database name')
output cosmosDatabaseName string = cosmosDb.outputs.databaseName

@description('Cosmos DB container names')
output cosmosContainerNames string[] = cosmosDb.outputs.containerNames
