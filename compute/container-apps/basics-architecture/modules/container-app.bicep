@description('Location for the Container App')
param location string = resourceGroup().location

@description('Tags to apply to the Container App')
param tags object = {}

@description('Name of the Container App')
param containerAppName string

@description('Resource ID of the Container Apps Managed Environment')
param containerAppEnvironmentId string

@description('Container image to deploy (e.g., mcr.microsoft.com/k8se/quickstart:latest)')
param containerImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

@description('CPU cores allocated to the container (e.g., 0.5, 1.0)')
param cpu string = '0.5'

@description('Memory allocated to the container (e.g., 1.0Gi, 2.0Gi)')
param memory string = '1.0Gi'

@description('Enable HTTP/TCP ingress for the Container App')
param enableIngress bool = true

@description('Allow external traffic from outside the Container Apps Environment')
param externalIngress bool = true

@description('Target port exposed by the container')
param targetPort int = 8080

@description('Minimum number of container replicas')
@minValue(0)
@maxValue(300)
param minReplicas int = 1

@description('Maximum number of container replicas')
@minValue(1)
@maxValue(300)
param maxReplicas int = 5

@description('Cosmos DB account document endpoint URI')
param cosmosEndpoint string

@description('Cosmos DB SQL database name')
param cosmosDatabaseName string

@description('List of Cosmos DB container names accessible by the Container App')
param cosmosContainerNames string[]

@description('Optional resource ID of an existing User-Assigned Managed Identity. If empty, System-Assigned Managed Identity is used.')
param userAssignedIdentityId string = ''

@description('Optional Client ID of the User-Assigned Managed Identity (injected as AZURE_CLIENT_ID when provided)')
param userAssignedIdentityClientId string = ''

@description('Optional Azure Container Registry login server (e.g., myacr.azurecr.io) if pulling from a private ACR via Managed Identity')
param containerRegistryServer string = ''

@description('Additional custom environment variables for the container')
param additionalEnvVars array = []

var useUserAssignedIdentity = !empty(userAssignedIdentityId)

var cosmosEnvVars = concat(
  [
    {
      name: 'COSMOS_ENDPOINT'
      value: cosmosEndpoint
    }
    {
      name: 'COSMOS_DATABASE_NAME'
      value: cosmosDatabaseName
    }
    {
      name: 'COSMOS_CONTAINER_NAME'
      value: !empty(cosmosContainerNames) ? cosmosContainerNames[0] : ''
    }
    {
      name: 'COSMOS_CONTAINERS'
      value: join(cosmosContainerNames, ',')
    }
  ],
  useUserAssignedIdentity && !empty(userAssignedIdentityClientId)
    ? [
        {
          name: 'AZURE_CLIENT_ID'
          value: userAssignedIdentityClientId
        }
      ]
    : []
)

resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: containerAppName
  location: location
  tags: tags
  identity: {
    type: useUserAssignedIdentity ? 'SystemAssigned,UserAssigned' : 'SystemAssigned'
    userAssignedIdentities: useUserAssignedIdentity
      ? {
          '${userAssignedIdentityId}': {}
        }
      : null
  }
  properties: {
    managedEnvironmentId: containerAppEnvironmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: enableIngress
        ? {
            external: externalIngress
            targetPort: targetPort
            transport: 'auto'
            allowInsecure: false
          }
        : null
      registries: !empty(containerRegistryServer)
        ? [
            {
              server: containerRegistryServer
              identity: useUserAssignedIdentity ? userAssignedIdentityId : 'system'
            }
          ]
        : []
    }
    template: {
      containers: [
        {
          name: containerAppName
          image: containerImage
          resources: {
            cpu: json(cpu)
            memory: memory
          }
          env: concat(cosmosEnvVars, additionalEnvVars)
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: enableIngress
          ? [
              {
                name: 'http-scaling-rule'
                http: {
                  metadata: {
                    concurrentRequests: '10'
                  }
                }
              }
            ]
          : []
      }
    }
  }
}

@description('Resource ID of the Container App')
output containerAppId string = containerApp.id

@description('Name of the Container App')
output containerAppName string = containerApp.name

@description('System-Assigned Managed Identity Principal ID of the Container App')
output systemAssignedPrincipalId string = containerApp.identity.principalId

@description('FQDN of the Container App (if ingress is enabled)')
output fqdn string = enableIngress ? containerApp.properties.configuration.ingress.fqdn : ''
