@description('Name of the Log Analytics workspace.')
param logAnalyticsWorkspaceName string

@description('Name of the Container Apps managed environment.')
param containerAppEnvironmentName string

@description('Log retention in days.')
@minValue(30)
@maxValue(730)
param logRetentionInDays int = 30

@description('Azure region for both resources.')
param location string

@description('Tags applied to both resources.')
param tags object = {}

module logAnalytics 'br/public:avm/res/operational-insights/workspace:0.15.0' = {
  name: 'create-log-analytics-workspace'
  params: {
    name: logAnalyticsWorkspaceName
    location: location
    skuName: 'PerGB2018'
    dataRetention: logRetentionInDays
    tags: tags
  }
}

module managedEnvironment 'br/public:avm/res/app/managed-environment:0.9.1' = {
  name: 'create-container-apps-environment'
  params: {
    name: containerAppEnvironmentName
    location: location
    logsDestination: 'log-analytics'
    logAnalyticsWorkspaceResourceId: logAnalytics.outputs.resourceId
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
    ]
    zoneRedundant: false
    tags: tags
  }
}

output environmentName string = managedEnvironment.outputs.name
output environmentResourceId string = managedEnvironment.outputs.resourceId
output logAnalyticsWorkspaceName string = logAnalytics.outputs.name
output logAnalyticsWorkspaceResourceId string = logAnalytics.outputs.resourceId
