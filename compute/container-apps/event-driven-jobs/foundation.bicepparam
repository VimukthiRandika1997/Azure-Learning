using './foundation.bicep'

param resourcePrefix = 'edj-dev'
param queueName = 'work-items'
param logRetentionInDays = 30
param tags = {
  environment: 'dev'
  workload: 'event-driven-jobs'
  managedBy: 'bicep'
}
