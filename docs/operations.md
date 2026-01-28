# E-Commerce Analytics Pipeline - Operations Runbook

## Table of Contents
1. [Deployment](#deployment)
2. [Monitoring & Alerts](#monitoring--alerts)
3. [Troubleshooting](#troubleshooting)
4. [Performance Tuning](#performance-tuning)
5. [Disaster Recovery](#disaster-recovery)
6. [Cost Optimization](#cost-optimization)

## Deployment

### Prerequisites
- AWS CLI configured with credentials
- Python 3.11+
- Node.js 18+ (for CDK)
- Docker (optional, for local testing)

### Deployment Steps

```bash
# 1. Clone repository and install dependencies
git clone <repo>
cd ecommerce-analytics-pipeline
pip install -r requirements.txt

# 2. Set environment variables
export ENVIRONMENT=dev
export AWS_REGION=us-east-1
export DEPLOYMENT_METHOD=cdk

# 3. Deploy infrastructure
./scripts/deploy.sh deploy

# 4. Validate deployment
./scripts/deploy.sh validate
```

### Deployment Validation
- ✓ API Gateway endpoint responds to test requests
- ✓ Kinesis stream receives events
- ✓ DynamoDB tables created with correct schema
- ✓ Lambda functions deployed and IAM roles configured
- ✓ CloudWatch logs streaming

## Monitoring & Alerts

### Key Metrics to Monitor

| Metric | Threshold | Alert |
|--------|-----------|-------|
| API p99 latency | > 200ms | Page on-call |
| Lambda errors | > 1% | Email ops team |
| Kinesis iterator age | > 1 minute | Check consumer lag |
| DynamoDB write throttle | > 0 | Scale on-demand |
| S3 ingestion delay | > 5 minutes | Check ETL pipeline |
| Anomaly detection latency | > 100ms | Review Lambda duration |

### CloudWatch Dashboard
```bash
# View dashboard in AWS Console
aws cloudwatch describe-dashboards \
  --dashboard-name ecommerce-analytics-dashboard-dev
```

### Log Insights Queries

**API Performance**
```
fields @timestamp, @duration, statusCode
| stats avg(@duration), max(@duration), pct(@duration, 99) by statusCode
| sort @timestamp desc
```

**Lambda Errors**
```
fields @timestamp, @message, @logStream
| filter @message like /ERROR/
| stats count() by @logStream
```

**Anomalies Detected**
```
fields @timestamp, anomaly_score, event_id, customer_id
| filter anomaly_score > 0.75
| stats count(), avg(amount) by category
```

### Setting Up Alarms

```bash
# High API error rate
aws cloudwatch put-metric-alarm \
  --alarm-name ApiHighErrorRate \
  --alarm-description "Alert on API error rate > 1%" \
  --metric-name Errors \
  --namespace AWS/Lambda \
  --statistic Sum \
  --period 60 \
  --threshold 100 \
  --comparison-operator GreaterThanThreshold

# Kinesis iterator age
aws cloudwatch put-metric-alarm \
  --alarm-name KinesisHighIteratorAge \
  --metric-name GetRecords.IteratorAgeMilliseconds \
  --namespace AWS/Kinesis \
  --statistic Maximum \
  --period 300 \
  --threshold 60000 \
  --comparison-operator GreaterThanThreshold
```

## Troubleshooting

### Issue: API Returns 500 Errors

**Symptoms**: All requests fail with 500

**Diagnosis**:
```bash
# Check Lambda function errors
aws lambda get-function-concurrency --function-name ecommerce-api-handler

# View recent error logs
aws logs tail /aws/lambda/ecommerce-api-handler --follow

# Check Kinesis stream status
aws kinesis describe-stream --stream-name ecommerce-sales-stream
```

**Solutions**:
1. Verify Kinesis stream exists and has available shards
2. Check Lambda IAM role has `kinesis:PutRecord` permission
3. Increase Lambda timeout if needed (default: 30s)
4. Review recent code deployments with `aws lambda list-function-by-creation-date`

### Issue: High Latency (> 500ms)

**Symptoms**: API responses taking > 500ms

**Diagnosis**:
```bash
# Check Lambda cold start frequency
# In CloudWatch Logs, search for "REPORT Duration"

# Check Kinesis shard utilization
aws cloudwatch get-metric-statistics \
  --namespace AWS/Kinesis \
  --metric-name IncomingRecords \
  --start-time 2024-01-15T00:00:00Z \
  --end-time 2024-01-15T01:00:00Z \
  --period 300 \
  --statistics Sum
```

**Solutions**:
1. Enable Lambda provisioned concurrency (20 concurrent instances)
2. Increase Lambda memory to 512 MB (faster CPU)
3. Review CloudWatch X-Ray service map for bottlenecks
4. Check DynamoDB write capacity

### Issue: Anomaly Detection Delays

**Symptoms**: SNS alerts arriving > 5 minutes late

**Diagnosis**:
```bash
# Check anomaly detector Lambda duration
aws logs filter-log-events \
  --log-group-name /aws/lambda/ecommerce-anomaly-detector \
  --query 'events[*].message' | grep REPORT

# Check Lambda concurrent executions
aws cloudwatch get-metric-statistics \
  --namespace AWS/Lambda \
  --metric-name ConcurrentExecutions \
  --dimensions Name=FunctionName,Value=ecommerce-anomaly-detector
```

**Solutions**:
1. Increase Lambda timeout from 60s to 120s
2. Increase memory from 512 MB to 1024 MB
3. Optimize ML model inference with batching
4. Add provisioned concurrency (10 instances)

### Issue: DynamoDB Write Throttling

**Symptoms**: BatchWriteItem failures in batch processor

**Diagnosis**:
```bash
# Check consumed write capacity
aws cloudwatch get-metric-statistics \
  --namespace AWS/DynamoDB \
  --metric-name ConsumedWriteCapacityUnits \
  --dimensions Name=TableName,Value=ecommerce-processed-transactions \
  --start-time 2024-01-15T00:00:00Z \
  --end-time 2024-01-15T01:00:00Z \
  --period 60 \
  --statistics Sum
```

**Solutions**:
1. Switch to on-demand billing (automatic scaling)
2. Reduce batch size from 25 to 10 items per request
3. Implement exponential backoff with jitter
4. Split large batch into parallel Lambda invocations

## Performance Tuning

### API Handler Optimization

```python
# Enable Lambda provisioned concurrency
aws lambda put-provisioned-concurrency-config \
  --function-name ecommerce-api-handler \
  --provisioned-concurrent-executions 20 \
  --qualifier LIVE

# Increase memory for better CPU
aws lambda update-function-configuration \
  --function-name ecommerce-api-handler \
  --memory-size 512 \
  --timeout 60
```

### Lambda Layer for Dependencies

```bash
# Pre-package dependencies to reduce cold start
mkdir -p lambda-layer/python
pip install pydantic boto3 pandas -t lambda-layer/python/

# Update Lambda to use layer
aws lambda update-function-code \
  --function-name ecommerce-api-handler \
  --zip-file fileb://lambda-layer.zip
```

### Kinesis Shard Scaling

```bash
# Monitor shard metrics
aws cloudwatch get-metric-statistics \
  --namespace AWS/Kinesis \
  --metric-name IncomingRecords \
  --start-time 2024-01-15T00:00:00Z \
  --end-time 2024-01-15T01:00:00Z \
  --period 300 \
  --statistics Average

# Auto-scale shards (on-demand mode)
aws kinesis update-stream-mode \
  --stream-name ecommerce-sales-stream \
  --stream-mode-details StreamMode=ON_DEMAND
```

## Disaster Recovery

### Backup Strategy

**Data Backups**:
- DynamoDB: Continuous backups enabled (35-day retention)
- S3 Data Lake: Versioning enabled
- S3 Archive: Cross-region replication (async)

**Configuration Backups**:
```bash
# Export CloudFormation template
aws cloudformation describe-stacks \
  --stack-name ecommerce-analytics-pipeline \
  --query 'Stacks[0].TemplateBody' > backup-template.json
```

### Recovery Procedures

**RTO**: 15 minutes | **RPO**: 5 minutes (for real-time), 24 hours (for batch)

**Scenario 1: Lambda Function Corruption**
```bash
# Rollback to previous version
aws lambda update-function-code \
  --function-name ecommerce-api-handler \
  --s3-bucket deployment-bucket \
  --s3-key lambda/api-handler-v2.zip

# Test in staging first
aws lambda invoke \
  --function-name ecommerce-api-handler-staging \
  --payload '{"test": true}' \
  response.json
```

**Scenario 2: DynamoDB Data Loss**
```bash
# Restore from backup (point-in-time recovery)
aws dynamodb restore-table-to-point-in-time \
  --source-table-name ecommerce-processed-transactions \
  --target-table-name ecommerce-processed-transactions-restored \
  --restore-date-time 2024-01-15T10:00:00Z
```

**Scenario 3: Region Failover**
```bash
# Pre-configured in alternate region via CDK
# Switch Route53 alias to alternate region
aws route53 change-resource-record-sets \
  --hosted-zone-id Z1234567890ABC \
  --change-batch 'file://failover-routing.json'
```

## Cost Optimization

### Monthly Cost Breakdown
```
API Gateway:      $5
Lambda:           $15
Kinesis:          $20
DynamoDB:         $25
S3:               $10
CloudWatch:       $5
Total:            $80/month (dev)
```

### Cost Optimization Tips

1. **Kinesis On-Demand Pricing**
   - Automatic scaling, pay per record
   - Better for variable traffic

2. **DynamoDB On-Demand**
   - Pay per read/write unit
   - Good for unpredictable patterns

3. **S3 Intelligent-Tiering**
   - Auto-transition to cheaper storage
   - Save 70% on archive data

4. **Lambda Duration Optimization**
   - Reduce from 300s to 60s for batch processor
   - Save ~80% on batch processing costs

5. **CloudWatch Logs Retention**
   - Set to 30 days instead of indefinite
   - Auto-delete old logs

```bash
# Configure log retention
aws logs put-retention-policy \
  --log-group-name /aws/lambda/ecommerce-api-handler \
  --retention-in-days 30
```

### Reserved Capacity (Production)

```bash
# Reserve Kinesis capacity for 1 year
aws kinesis put-provisioned-throughput-limit \
  --stream-name ecommerce-sales-stream \
  --provisioned-throughput-limit 100

# Reserve DynamoDB capacity
aws dynamodb create-reservation-purchase \
  --service-code AmazonDynamoDB \
  --reservation-type ALL_UPFRONT
```

## Scheduled Maintenance

### Daily Tasks
- Monitor CloudWatch dashboards
- Review error logs
- Check anomaly alerts

### Weekly Tasks
- Review cost trends
- Analyze performance metrics
- Update runbook if needed

### Monthly Tasks
- Capacity planning review
- Security audit logs
- Disaster recovery drill

### Quarterly Tasks
- Performance optimization review
- Model retraining (anomaly detector)
- Cost optimization analysis

---

**On-Call Contact**: #ecommerce-ops Slack channel
**Escalation Path**: Ops Lead → Engineering Manager → VP Engineering
**Emergency**: Page on-call via PagerDuty
