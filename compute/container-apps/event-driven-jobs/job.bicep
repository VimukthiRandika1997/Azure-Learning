targetScope = 'resourceGroup'

@description('Must match resourcePrefix used by foundation.bicep.')
@minLength(2)
@maxLength(10)
param resourcePrefix string = 'edj-dev'

@description('Must match queueName used by foundation.bicep.')
param queueName string = 'work-items'

@description('Container image already pushed to the ACR created by foundation.bicep.')
param containerImage string

@description('Azure region for the job. Defaults to the resource group region.')
param location string = resourceGroup().location

@description('Job scale polling interval in seconds.')
@minValue(5)
@maxValue(3600)
param pollingInterval int = 60

@description('Queue message count that triggers one execution.')
@minValue(1)
param queueLengthTarget int = 1

@description('Maximum event-driven executions per polling interval.')
@minValue(1)
@maxValue(1000)
param maxExecutions int = 10

@description('Maximum duration for one job replica, in seconds.')
@minValue(1)
@maxValue(3600)
param replicaTimeout int = 1800

@description('Initial visibility lease in seconds; the worker renews it while processing.')
@minValue(15)
@maxValue(604800)
param queueVisibilityTimeoutSeconds int = 120

@description('Maximum number of receives before the message is moved to the poison queue.')
@minValue(1)
@maxValue(100)
param messageMaxDequeueCount int = 5

@description('Base delay in seconds for the first retry; later retries use exponential backoff.')
@minValue(1)
@maxValue(3600)
param messageRetryBaseDelaySeconds int = 30

@description('Maximum delay in seconds between retries.')
@minValue(1)
@maxValue(604800)
param messageRetryMaxDelaySeconds int = 900

@description('CPU allocated to the worker container, expressed as a numeric string such as 0.5.')
param containerCpu string = '0.5'

@description('Memory allocated to the worker container, such as 1Gi.')
param containerMemory string = '1Gi'

@description('Tags applied to the job.')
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
var containerAppEnvironmentName = 'cae-${resourcePrefix}-${nameSuffix}'
var containerAppJobName = 'job-${resourcePrefix}-${nameSuffix}'
var registryLoginServer = '${containerRegistryName}.azurecr.io'

resource managedEnvironment 'Microsoft.App/managedEnvironments@2024-10-02-preview' existing = {
  name: containerAppEnvironmentName
}

resource storageAccount 'Microsoft.Storage/storageAccounts@2024-01-01' existing = {
  name: storageAccountName
}

resource workerIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' existing = {
  name: managedIdentityName
}

module containerAppJob './modules/container-app-job.bicep' = {
  name: 'deploy-event-driven-job'
  params: {
    jobName: containerAppJobName
    location: location
    tags: tags
    environmentResourceId: managedEnvironment.id
    storageAccountName: storageAccount.name
    queueName: queueName
    poisonQueueName: poisonQueueName
    containerImage: containerImage
    registryLoginServer: registryLoginServer
    identityResourceId: workerIdentity.id
    identityClientId: workerIdentity.properties.clientId
    pollingInterval: pollingInterval
    queueLengthTarget: queueLengthTarget
    maxExecutions: maxExecutions
    replicaTimeout: replicaTimeout
    queueVisibilityTimeoutSeconds: queueVisibilityTimeoutSeconds
    messageMaxDequeueCount: messageMaxDequeueCount
    messageRetryBaseDelaySeconds: messageRetryBaseDelaySeconds
    messageRetryMaxDelaySeconds: messageRetryMaxDelaySeconds
    containerCpu: containerCpu
    containerMemory: containerMemory
  }
}

output jobName string = containerAppJob.outputs.jobName
output jobResourceId string = containerAppJob.outputs.jobResourceId
output containerImage string = containerImage
output poisonQueueName string = poisonQueueName
