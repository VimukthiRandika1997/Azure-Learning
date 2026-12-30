// ============================================================================
// Enterprise Multi-Agent Swarm on Azure Container Apps Sandboxes
// ============================================================================
// Infrastructure-as-Code template deploying:
//  - Azure OpenAI / AIServices account with configurable model deployment
//  - Azure AI Foundry project (primary model inference endpoint; model deployment configured separately)
//  - Azure Container Registry (ACR) for container & sandbox disk images
//  - Azure Container Apps Managed Environment & Log Analytics / Application Insights
//  - Microsoft.App/sandboxGroups resource with User-Assigned Managed Identity
//  - Orchestrator Container App with autoscaling, ingress, and keyless access
//  - Role Assignments:
//      * Orchestrator UAMI -> AcrPull, OpenAI User, Foundry User, SandboxGroup Data Owner
//      * SandboxGroup UAMI -> AcrPull, OpenAI User, Foundry User
//      * Developer Principal (optional local dev access)
// ============================================================================

targetScope = 'resourceGroup'

// ── Parameters ──────────────────────────────────────────────────────────────

@description('Base name prefix for all resources')
param prefix string = 'swarm-template'

@description('Azure region for core resources (ACA, ACR, Sandboxes)')
param location string = resourceGroup().location

@description('Azure region for Azure OpenAI/AIServices (defaults to location)')
param openAiLocation string = location

@description('Azure OpenAI model name (e.g. gpt-4o, gpt-4o-mini, gpt-5.6-luna)')
param openAiModelName string = 'gpt-4o'

@description('Azure OpenAI model version')
param openAiModelVersion string = '2024-11-20'

@description('Deployment capacity (Tokens Per Minute in thousands). Fit to available quota.')
@minValue(1)
param openAiModelCapacity int = 150

@description('Name of an existing model deployment in the Foundry project. Defaults to the Azure OpenAI deployment name for model routing.')
param foundryModelDeploymentName string = ''

@description('Container image for the orchestrator. Updated by azd on deploy.')
param orchestratorImage string = ''

@description('Container image for the sandbox worker agent. Built and pushed to ACR.')
param workerAgentImage string = ''

@description('Tag value used by azd to associate with the orchestrator service.')
param azdServiceName string = 'orchestrator'

@description('Tag value used by azd to identify the environment.')
param azdEnvName string = ''

@description('Microsoft Entra object ID of developer for local CLI/testing access.')
param principalId string = ''

@description('Azure Container Registry SKU')
@allowed(['Basic', 'Standard', 'Premium'])
param acrSku string = 'Standard'

// ── Variables ───────────────────────────────────────────────────────────────

var uniqueSuffix         = uniqueString(resourceGroup().id)
var acrName              = replace('${prefix}acr${uniqueSuffix}', '-', '')
var openAiName           = '${prefix}-openai-${uniqueSuffix}'
var aiProjectName        = '${prefix}-proj'
var logAnalyticsName     = '${prefix}-logs-${uniqueSuffix}'
var appInsightsName      = '${prefix}-appi-${uniqueSuffix}'
var acaEnvName           = '${prefix}-env'
var orchestratorAppName  = '${prefix}-orch'
var sandboxGroupName     = '${prefix}-sg-${location}'
var orchestratorUamiName = '${prefix}-orch-uami'
var sandboxGroupUamiName = '${prefix}-sg-uami'

// Well-known RBAC Role Definition IDs
var acrPullRoleId                 = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var cognitiveServicesOpenAIUserId = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
var foundryUserRoleId             = '53ca6127-db72-4b80-b1b0-d745d6d5456d'
var sandboxGroupDataOwnerRoleId   = 'c24cf47c-5077-412d-a19c-45202126392c'

var sandboxGroupResourceId = resourceId('Microsoft.App/sandboxGroups', sandboxGroupName)
var quickstartImage        = 'mcr.microsoft.com/k8se/quickstart:latest'

// ── User-Assigned Managed Identities ────────────────────────────────────────

resource orchestratorUami 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: orchestratorUamiName
  location: location
}

resource sandboxGroupUami 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: sandboxGroupUamiName
  location: location
}

// ── Observability: Log Analytics & Application Insights ─────────────────────

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logAnalyticsName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: appInsightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
    IngestionMode: 'LogAnalytics'
  }
}

// ── Azure Container Registry ────────────────────────────────────────────────

resource acr 'Microsoft.ContainerRegistry/registries@2023-11-01-preview' = {
  name: acrName
  location: location
  sku: { name: acrSku }
  properties: {
    adminUserEnabled: false
    policies: {
      azureADAuthenticationAsArmPolicy: {
        status: 'enabled'
      }
    }
  }
}

// ── Azure AI Services (OpenAI & Foundry) ────────────────────────────────────

resource openAi 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: openAiName
  location: openAiLocation
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    customSubDomainName: openAiName
    publicNetworkAccess: 'Enabled'
    allowProjectManagement: true
  }
}

resource modelDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAi
  name: openAiModelName
  sku: {
    name: 'GlobalStandard'
    capacity: openAiModelCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: openAiModelName
      version: openAiModelVersion
    }
  }
}

// The account-scoped model deployment and Foundry project are sibling resources under this AIServices account.
resource aiProject 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: openAi
  name: aiProjectName
  location: openAiLocation
  dependsOn: [
    modelDeployment
  ]
  identity: {
    type: 'SystemAssigned'
  }
  properties: {}
}

var foundryProjectEndpoint = 'https://${openAiName}.services.ai.azure.com/api/projects/${aiProjectName}'

// ── Azure Container Apps Managed Environment ────────────────────────────────

resource acaEnvironment 'Microsoft.App/managedEnvironments@2026-03-02-preview' = {
  name: acaEnvName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

// ── Azure Container Apps Sandbox Group ──────────────────────────────────────

resource sandboxGroup 'Microsoft.App/sandboxGroups@2026-02-01-preview' = {
  name: sandboxGroupName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${sandboxGroupUami.id}': {}
    }
  }
  properties: {
    imageRegistryCredentials: [
      {
        server: acr.properties.loginServer
        identity: sandboxGroupUami.id
      }
    ]
  }
}

// ── Orchestrator Container App ──────────────────────────────────────────────

resource orchestratorApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: orchestratorAppName
  location: location
  dependsOn: [
    orchestratorAcrPull
    sandboxGroupAcrPull
    orchestratorSandboxDataOwner
    orchestratorOpenAiRole
    orchestratorFoundryUserRole
  ]
  tags: union(
    { 'azd-service-name': azdServiceName },
    empty(azdEnvName) ? {} : { 'azd-env-name': azdEnvName }
  )
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${orchestratorUami.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: acaEnvironment.id
    configuration: {
      secrets: []
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
      }
      registries: [
        {
          server: acr.properties.loginServer
          identity: orchestratorUami.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'orchestrator'
          image: !empty(orchestratorImage) ? orchestratorImage : quickstartImage
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: [
            { name: 'AZURE_CLIENT_ID',                value: orchestratorUami.properties.clientId }
            { name: 'AZURE_OPENAI_ENDPOINT',          value: openAi.properties.endpoint }
            { name: 'AZURE_OPENAI_DEPLOYMENT',        value: modelDeployment.name }
            { name: 'FOUNDRY_PROJECT_ENDPOINT',       value: foundryProjectEndpoint }
            { name: 'FOUNDRY_MODEL_DEPLOYMENT',       value: !empty(foundryModelDeploymentName) ? foundryModelDeploymentName : modelDeployment.name }
            { name: 'LLM_PRIMARY_PROVIDER',           value: 'foundry' }
            { name: 'SUBSCRIPTION_ID',                value: subscription().subscriptionId }
            { name: 'RESOURCE_GROUP',                 value: resourceGroup().name }
            { name: 'SANDBOX_GROUP',                  value: sandboxGroupName }
            { name: 'SANDBOX_GROUP_UAMI_RESOURCE_ID', value: sandboxGroupUami.id }
            { name: 'SANDBOX_GROUP_UAMI_CLIENT_ID',   value: sandboxGroupUami.properties.clientId }
            { name: 'DEFAULT_REGION',                 value: location }
            { name: 'ACR_LOGIN_SERVER',               value: acr.properties.loginServer }
            { name: 'WORKER_AGENT_IMAGE',             value: !empty(workerAgentImage) ? workerAgentImage : '${acr.properties.loginServer}/swarm-worker:latest' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsights.properties.ConnectionString }
            { name: 'OTEL_SERVICE_NAME',              value: 'orchestrator' }
            { name: 'ENABLE_INSTRUMENTATION',         value: 'true' }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 5
      }
    }
  }
}

// ── Role Assignments ────────────────────────────────────────────────────────

// Orchestrator UAMI -> AcrPull
resource orchestratorAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, orchestratorUami.id, acrPullRoleId)
  scope: acr
  properties: {
    principalId: orchestratorUami.properties.principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRoleId)
    principalType: 'ServicePrincipal'
  }
}

// Sandbox Group UAMI -> AcrPull (pulls worker agent images into sandboxes)
resource sandboxGroupAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, sandboxGroupUami.id, acrPullRoleId)
  scope: acr
  properties: {
    principalId: sandboxGroupUami.properties.principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRoleId)
    principalType: 'ServicePrincipal'
  }
}

// Orchestrator UAMI -> Cognitive Services OpenAI User
resource orchestratorOpenAiRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openAi.id, orchestratorUami.id, cognitiveServicesOpenAIUserId)
  scope: openAi
  properties: {
    principalId: orchestratorUami.properties.principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAIUserId)
    principalType: 'ServicePrincipal'
  }
}

// Sandbox Group UAMI -> Cognitive Services OpenAI User (for egress proxy token injection)
resource sandboxGroupOpenAiRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openAi.id, sandboxGroupUami.id, cognitiveServicesOpenAIUserId)
  scope: openAi
  properties: {
    principalId: sandboxGroupUami.properties.principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAIUserId)
    principalType: 'ServicePrincipal'
  }
}

// Sandbox Group UAMI -> Foundry User
resource sandboxGroupFoundryUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(aiProject.id, sandboxGroupUami.id, foundryUserRoleId)
  scope: aiProject
  dependsOn: [
    aiProject
  ]
  properties: {
    principalId: sandboxGroupUami.properties.principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleId)
    principalType: 'ServicePrincipal'
  }
}

// Orchestrator UAMI -> Foundry User (primary model inference from the project endpoint)
resource orchestratorFoundryUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(aiProject.id, orchestratorUami.id, foundryUserRoleId)
  scope: aiProject
  dependsOn: [
    aiProject
  ]
  properties: {
    principalId: orchestratorUami.properties.principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleId)
    principalType: 'ServicePrincipal'
  }
}

// Orchestrator UAMI -> SandboxGroup Data Owner (grants permission to manage sandboxes & disk images)
resource orchestratorSandboxDataOwner 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(sandboxGroupResourceId, orchestratorUami.id, sandboxGroupDataOwnerRoleId)
  scope: sandboxGroup
  properties: {
    principalId: orchestratorUami.properties.principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', sandboxGroupDataOwnerRoleId)
    principalType: 'ServicePrincipal'
  }
}

// Local Developer Principal Role Assignments (if principalId provided)
resource localDevAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(acr.id, principalId, acrPullRoleId)
  scope: acr
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRoleId)
  }
}

resource localDevOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(openAi.id, principalId, cognitiveServicesOpenAIUserId)
  scope: openAi
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAIUserId)
  }
}

resource localDevFoundryUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(aiProject.id, principalId, foundryUserRoleId)
  scope: aiProject
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleId)
  }
}

resource localDevSandboxDataOwner 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(sandboxGroupResourceId, principalId, sandboxGroupDataOwnerRoleId)
  scope: sandboxGroup
  properties: {
    principalId: principalId
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', sandboxGroupDataOwnerRoleId)
  }
}

// ── Outputs ─────────────────────────────────────────────────────────────────

output acrLoginServer                   string = acr.properties.loginServer
output acrName                          string = acr.name
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = acr.properties.loginServer
output openAiEndpoint                   string = openAi.properties.endpoint
output openAiDeployment                 string = modelDeployment.name
output foundryProjectEndpoint           string = foundryProjectEndpoint
output foundryModelDeployment           string = !empty(foundryModelDeploymentName) ? foundryModelDeploymentName : modelDeployment.name
output acaEnvironmentName               string = acaEnvironment.name
output orchestratorAppName              string = orchestratorApp.name
output orchestratorFqdn                 string = orchestratorApp.properties.configuration.ingress.fqdn
output orchestratorUrl                  string = 'https://${orchestratorApp.properties.configuration.ingress.fqdn}'
output sandboxGroupName                 string = sandboxGroup.name
output sandboxGroupId                   string = sandboxGroup.id
output SANDBOX_GROUP_UAMI_RESOURCE_ID   string = sandboxGroupUami.id
output SANDBOX_GROUP_UAMI_CLIENT_ID     string = sandboxGroupUami.properties.clientId
output resourceGroupName                string = resourceGroup().name
output subscriptionId                   string = subscription().subscriptionId
output applicationInsightsConnectionString string = appInsights.properties.ConnectionString
