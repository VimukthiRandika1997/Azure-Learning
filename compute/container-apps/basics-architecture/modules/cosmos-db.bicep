@export()
@description('Configuration for a Cosmos DB SQL container')
type cosmosContainerConfig = {
  @description('Name of the Cosmos DB container')
  name: string

  @description('Partition key path (e.g., /id, /tenantId)')
  partitionKeyPath: string

  @description('Partition key kind (Hash, MultiHash)')
  partitionKeyKind: ('Hash' | 'MultiHash')?

  @description('Default TTL in seconds (-1 for enabled without default expiry, null/omitted to disable)')
  defaultTtl: int?

  @description('Optional dedicated manual throughput (RU/s). Leave null for shared database throughput or serverless accounts.')
  throughput: int?

  @description('Optional autoscale max throughput (RU/s). Leave null for shared database throughput or serverless accounts.')
  autoscaleMaxThroughput: int?
}

@description('Name of the existing Azure Cosmos DB account')
param cosmosAccountName string

@description('Name of the Cosmos DB SQL database to create or update')
param cosmosDatabaseName string

@description('List of Cosmos DB containers to create or update inside the database')
param cosmosContainers cosmosContainerConfig[]

@description('Optional manual throughput (RU/s) at the database level. Leave 0/null for serverless or container-level throughput.')
param databaseThroughput int?

@description('Optional autoscale max throughput (RU/s) at the database level. Leave 0/null for serverless or manual throughput.')
param databaseAutoscaleMaxThroughput int?

resource cosmosAccount 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' existing = {
  name: cosmosAccountName
}

resource sqlDatabase 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: cosmosAccount
  name: cosmosDatabaseName
  properties: {
    resource: {
      id: cosmosDatabaseName
    }
    options: databaseAutoscaleMaxThroughput != null
      ? {
          autoscaleSettings: {
            maxThroughput: databaseAutoscaleMaxThroughput!
          }
        }
      : databaseThroughput != null
          ? {
              throughput: databaseThroughput!
            }
          : {}
  }
}

resource sqlContainers 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = [
  for container in cosmosContainers: {
    parent: sqlDatabase
    name: container.name
    properties: {
      resource: union(
        {
          id: container.name
          partitionKey: {
            paths: [
              container.partitionKeyPath
            ]
            kind: container.?partitionKeyKind ?? 'Hash'
            version: 2
          }
          indexingPolicy: {
            indexingMode: 'consistent'
            automatic: true
            includedPaths: [
              {
                path: '/*'
              }
            ]
            excludedPaths: [
              {
                path: '/"_etag"/?'
              }
            ]
          }
        },
        container.?defaultTtl != null
          ? {
              defaultTtl: container.defaultTtl!
            }
          : {}
      )
      options: container.?autoscaleMaxThroughput != null
        ? {
            autoscaleSettings: {
              maxThroughput: container.autoscaleMaxThroughput!
            }
          }
        : container.?throughput != null
            ? {
                throughput: container.throughput!
              }
            : {}
    }
  }
]

@description('Resource ID of the existing Cosmos DB account')
output cosmosAccountId string = cosmosAccount.id

@description('Document endpoint URI of the existing Cosmos DB account')
output cosmosEndpoint string = cosmosAccount.properties.documentEndpoint

@description('Name of the provisioned Cosmos DB SQL database')
output databaseName string = sqlDatabase.name

@description('Names of the provisioned Cosmos DB containers')
output containerNames string[] = [for (container, i) in cosmosContainers: sqlContainers[i].name]
