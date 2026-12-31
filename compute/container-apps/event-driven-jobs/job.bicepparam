using './job.bicep'

param resourcePrefix = 'edj-dev'
param queueName = 'work-items'
param containerImage = 'acrkrowy7voorhuy.azurecr.io/queue-reader-job:1.0'
param pollingInterval = 60
param queueLengthTarget = 1
param maxExecutions = 10
param replicaTimeout = 1800
param containerCpu = '0.5'
param containerMemory = '1Gi'
param tags = {
  environment: 'dev'
  workload: 'event-driven-jobs'
  managedBy: 'bicep'
}
