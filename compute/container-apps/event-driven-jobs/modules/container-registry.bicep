@description('Globally unique Azure Container Registry name.')
@minLength(5)
@maxLength(50)
param registryName string

@description('Principal ID of the job identity that pulls the worker image.')
param imagePullPrincipalId string

@description('Azure region for the registry.')
param location string

@description('Tags applied to the registry.')
param tags object = {}

module registry 'br/public:avm/res/container-registry/registry:0.13.3' = {
  name: 'create-container-registry'
  params: {
    name: registryName
    location: location
    acrSku: 'Basic'
    acrAdminUserEnabled: false
    azureADAuthenticationAsArmPolicyStatus: 'enabled'
    roleAssignments: [
      {
        principalId: imagePullPrincipalId
        principalType: 'ServicePrincipal'
        roleDefinitionIdOrName: 'AcrPull'
      }
    ]
    tags: tags
  }
}

output registryName string = registry.outputs.name
output registryResourceId string = registry.outputs.resourceId
output loginServer string = registry.outputs.loginServer
