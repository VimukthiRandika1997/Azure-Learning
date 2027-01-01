@description('Globally unique Azure Storage account name.')
@minLength(3)
@maxLength(24)
param storageAccountName string

@description('Name of the queue consumed by the event-driven job.')
@minLength(3)
@maxLength(63)
param queueName string

@description('Name of the queue that stores messages which cannot be processed.')
@minLength(3)
@maxLength(63)
param poisonQueueName string

@description('Principal ID of the worker identity that reads and deletes queue messages.')
param workerPrincipalId string

@description('Azure region for the storage account.')
param location string

@description('Tags applied to the storage account.')
param tags object = {}

module storageAccount 'br/public:avm/res/storage/storage-account:0.31.2' = {
  name: 'create-storage-account-and-queue'
  params: {
    name: storageAccountName
    location: location
    kind: 'StorageV2'
    skuName: 'Standard_LRS'
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    publicNetworkAccess: 'Enabled'
    supportsHttpsTrafficOnly: true
    networkAcls: {
      defaultAction: 'Allow'
    }
    queueServices: {
      queues: [
        {
          name: queueName
          roleAssignments: [
            {
              principalId: workerPrincipalId
              principalType: 'ServicePrincipal'
              roleDefinitionIdOrName: 'Storage Queue Data Contributor'
            }
          ]
        }
        {
          name: poisonQueueName
          roleAssignments: [
            {
              principalId: workerPrincipalId
              principalType: 'ServicePrincipal'
              roleDefinitionIdOrName: 'Storage Queue Data Message Sender'
            }
          ]
        }
      ]
    }
    tags: tags
  }
}

output storageAccountName string = storageAccount.outputs.name
output storageAccountResourceId string = storageAccount.outputs.resourceId
output queueResourceId string = resourceId('Microsoft.Storage/storageAccounts/queueServices/queues', storageAccountName, 'default', queueName)
output poisonQueueResourceId string = resourceId('Microsoft.Storage/storageAccounts/queueServices/queues', storageAccountName, 'default', poisonQueueName)
