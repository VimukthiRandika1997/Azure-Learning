@description('Name of the event-driven Container Apps Job.')
param jobName string

@description('Azure region for the job.')
param location string

@description('Tags applied to the job.')
param tags object = {}

@description('Resource ID of the existing Container Apps managed environment.')
param environmentResourceId string

@description('Storage account name watched by the scale rule.')
param storageAccountName string

@description('Queue name watched and consumed by the job.')
param queueName string

@description('Queue that receives permanently failed and exhausted messages.')
param poisonQueueName string

@description('Full image reference for the worker container.')
param containerImage string

@description('ACR login server used to pull the worker image.')
param registryLoginServer string

@description('Resource ID of the user-assigned identity used for queue access and image pulls.')
param identityResourceId string

@description('Client ID of the user-assigned identity exposed to the worker SDK.')
param identityClientId string

@description('Scale rule polling interval in seconds.')
param pollingInterval int = 60

@description('Queue message count that triggers one execution.')
param queueLengthTarget int = 1

@description('Maximum event-driven executions per polling interval.')
param maxExecutions int = 10

@description('Maximum duration for one job replica, in seconds.')
param replicaTimeout int = 1800

@description('Initial queue visibility lease in seconds; the worker renews it during processing.')
param queueVisibilityTimeoutSeconds int = 120

@description('Maximum queue receives before moving a message to the poison queue.')
param messageMaxDequeueCount int = 5

@description('Base delay in seconds for the first queue retry.')
param messageRetryBaseDelaySeconds int = 30

@description('Maximum queue retry delay in seconds.')
param messageRetryMaxDelaySeconds int = 900

@description('CPU allocation for the worker container as a numeric string.')
param containerCpu string = '0.5'

@description('Memory allocation for the worker container.')
param containerMemory string = '1Gi'

module job 'br/public:avm/res/app/job:0.7.2' = {
  name: 'create-event-driven-container-app-job'
  params: {
    name: jobName
    location: location
    tags: tags
    environmentResourceId: environmentResourceId
    triggerType: 'Event'
    eventTriggerConfig: {
      parallelism: 1
      replicaCompletionCount: 1
      scale: {
        maxExecutions: maxExecutions
        minExecutions: 0
        pollingInterval: pollingInterval
        rules: [
          {
            name: 'storage-queue'
            type: 'azure-queue'
            auth: []
            identity: identityResourceId
            metadata: {
              accountName: storageAccountName
              cloud: 'AzurePublicCloud'
              queueLength: string(queueLengthTarget)
              queueName: queueName
            }
          }
        ]
      }
    }
    replicaTimeout: replicaTimeout
    // Queue visibility and dequeue count own message retries. Avoid immediate
    // Container Apps replica retries against a message that is still hidden.
    replicaRetryLimit: 0
    managedIdentities: {
      systemAssigned: false
      userAssignedResourceIds: [
        identityResourceId
      ]
    }
    registries: [
      {
        server: registryLoginServer
        identity: identityResourceId
      }
    ]
    containers: [
      {
        name: 'queue-worker'
        image: containerImage
        resources: {
          cpu: containerCpu
          memory: containerMemory
        }
        env: [
          {
            name: 'AZURE_STORAGE_ACCOUNT_NAME'
            value: storageAccountName
          }
          {
            name: 'AZURE_STORAGE_QUEUE_NAME'
            value: queueName
          }
          {
            name: 'AZURE_STORAGE_POISON_QUEUE_NAME'
            value: poisonQueueName
          }
          {
            name: 'AZURE_CLIENT_ID'
            value: identityClientId
          }
          {
            name: 'QUEUE_VISIBILITY_TIMEOUT_SECONDS'
            value: string(queueVisibilityTimeoutSeconds)
          }
          {
            name: 'MESSAGE_MAX_DEQUEUE_COUNT'
            value: string(messageMaxDequeueCount)
          }
          {
            name: 'MESSAGE_RETRY_BASE_DELAY_SECONDS'
            value: string(messageRetryBaseDelaySeconds)
          }
          {
            name: 'MESSAGE_RETRY_MAX_DELAY_SECONDS'
            value: string(messageRetryMaxDelaySeconds)
          }
        ]
      }
    ]
  }
}

output jobName string = job.outputs.name
output jobResourceId string = job.outputs.resourceId
