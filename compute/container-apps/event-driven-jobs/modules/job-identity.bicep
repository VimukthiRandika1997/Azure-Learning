@description('Name of the user-assigned identity used by the job.')
param identityName string

@description('Azure region for the identity.')
param location string

@description('Tags applied to the identity.')
param tags object = {}

module identity 'br/public:avm/res/managed-identity/user-assigned-identity:0.6.0' = {
  name: 'create-job-identity'
  params: {
    name: identityName
    location: location
    tags: tags
  }
}

output identityName string = identity.outputs.name
output identityResourceId string = identity.outputs.resourceId
output principalId string = identity.outputs.principalId
output clientId string = identity.outputs.clientId
