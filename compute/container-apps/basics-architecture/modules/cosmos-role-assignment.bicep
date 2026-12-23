@description('Name of the existing Azure Cosmos DB account')
param cosmosAccountName string

@description('Name of the Cosmos DB SQL database (used if scoping role assignment to the database level)')
param cosmosDatabaseName string = ''

@description('Principal ID (Object ID) of the Container App Managed Identity')
param principalId string

@description('Cosmos DB Built-in Data Role ID. Defaults to 00000000-0000-0000-0000-000000000002 (Cosmos DB Built-in Data Contributor). Use 00000000-0000-0000-0000-000000000001 for Data Reader.')
@allowed([
  '00000000-0000-0000-0000-000000000001'
  '00000000-0000-0000-0000-000000000002'
])
param roleDefinitionIdGuid string = '00000000-0000-0000-0000-000000000002'

@description('If true, scopes the Cosmos DB data plane role assignment strictly to the parameterized database instead of the entire Cosmos DB account')
param scopeRoleToDatabaseOnly bool = false

resource cosmosAccount 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' existing = {
  name: cosmosAccountName
}

var roleDefinitionId = resourceId(
  'Microsoft.DocumentDB/databaseAccounts/sqlRoleDefinitions',
  cosmosAccount.name,
  roleDefinitionIdGuid
)

var assignableScope = (scopeRoleToDatabaseOnly && !empty(cosmosDatabaseName))
  ? '${cosmosAccount.id}/dbs/${cosmosDatabaseName}'
  : cosmosAccount.id

resource sqlRoleAssignment 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-05-15' = {
  parent: cosmosAccount
  name: guid(cosmosAccount.id, assignableScope, principalId, roleDefinitionIdGuid)
  properties: {
    roleDefinitionId: roleDefinitionId
    principalId: principalId
    scope: assignableScope
  }
}

@description('Resource ID of the Cosmos DB SQL role assignment')
output roleAssignmentId string = sqlRoleAssignment.id
