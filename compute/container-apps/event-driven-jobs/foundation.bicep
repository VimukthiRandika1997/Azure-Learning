targetScope = 'resourceGroup'

@description('Short prefix used to derive globally unique resource names.')
@minLength(2)
@maxLength(10)
param resourcePrefix string = 'edj-dev'

@description('Azure region for all resources. Defaults to the resource group region.')
param location string = resourceGroup().location

@description('Name of the Azure Storage Queue consumed by the job.')
param queueName string = 'work-items'

@description('Log Analytics retention in days.')
@minValue(30)
@maxValue(730)
param logRetentionInDays int = 30

@description('Tags applied to deployed resources.')
param tags object = {
  environment: 'dev'
  workload: 'event-driven-jobs'
  managedBy: 'bicep'
}

var nameSuffix = uniqueString(resourceGroup().id, resourcePrefix)
var storageAccountName = 'st${nameSuffix}'
var poisonQueueName = 'poison-${nameSuffix}'
var containerRegistryName = 'acr${nameSuffix}'
var managedIdentityName = 'id-${resourcePrefix}-${nameSuffix}'
var logAnalyticsWorkspaceName = 'law-${resourcePrefix}-${nameSuffix}'
var containerAppEnvironmentName = 'cae-${resourcePrefix}-${nameSuffix}'

module jobIdentity './modules/job-identity.bicep' = {
  name: 'deploy-job-identity'
  params: {
    identityName: managedIdentityName
    location: location
    tags: tags
  }
}

module storageQueue './modules/storage-queue.bicep' = {
  name: 'deploy-storage-queue'
  params: {
    storageAccountName: storageAccountName
    queueName: queueName
    poisonQueueName: poisonQueueName
    workerPrincipalId: jobIdentity.outputs.principalId
    location: location
    tags: tags
  }
}

module containerRegistry './modules/container-registry.bicep' = {
  name: 'deploy-container-registry'
  params: {
    registryName: containerRegistryName
    imagePullPrincipalId: jobIdentity.outputs.principalId
    location: location
    tags: tags
  }
}

module containerAppEnvironment './modules/container-app-environment.bicep' = {
  name: 'deploy-container-app-environment'
  params: {
    logAnalyticsWorkspaceName: logAnalyticsWorkspaceName
    containerAppEnvironmentName: containerAppEnvironmentName
    logRetentionInDays: logRetentionInDays
    location: location
    tags: tags
  }
}

output storageAccountName string = storageQueue.outputs.storageAccountName
output storageAccountResourceId string = storageQueue.outputs.storageAccountResourceId
output queueName string = queueName
output queueResourceId string = storageQueue.outputs.queueResourceId
output poisonQueueName string = poisonQueueName
output poisonQueueResourceId string = storageQueue.outputs.poisonQueueResourceId
output containerRegistryName string = containerRegistry.outputs.registryName
output containerRegistryLoginServer string = containerRegistry.outputs.loginServer
output containerRegistryResourceId string = containerRegistry.outputs.registryResourceId
output managedIdentityName string = jobIdentity.outputs.identityName
output managedIdentityResourceId string = jobIdentity.outputs.identityResourceId
output managedIdentityPrincipalId string = jobIdentity.outputs.principalId
output managedIdentityClientId string = jobIdentity.outputs.clientId
output containerAppEnvironmentName string = containerAppEnvironment.outputs.environmentName
output containerAppEnvironmentResourceId string = containerAppEnvironment.outputs.environmentResourceId
output logAnalyticsWorkspaceName string = containerAppEnvironment.outputs.logAnalyticsWorkspaceName
output logAnalyticsWorkspaceResourceId string = containerAppEnvironment.outputs.logAnalyticsWorkspaceResourceId
