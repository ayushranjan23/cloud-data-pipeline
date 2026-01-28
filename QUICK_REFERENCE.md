# Quick Reference Guide

## Essential Commands

### Setup & Installation
```bash
# Install dependencies
make install

# Setup CDK environment
make setup-cdk

# Setup Terraform environment
make setup-tf
```

### Development
```bash
# Run tests
make test

# Lint code
make lint

# Format code
make format

# Generate test data
make generate-data
```

### Deployment
```bash
# Deploy to dev
make deploy ENVIRONMENT=dev

# Deploy to prod
make deploy ENVIRONMENT=prod DEPLOYMENT_METHOD=cdk

# Validate deployment
make validate

# Destroy resources
make destroy
```

### Monitoring
```bash
# View logs
make logs

# Show metrics
make metrics

# Open dashboard
make dashboard
```

### Load Testing
```bash
# Run K6 load test
make load-test

# Run end-to-end tests
make e2e-test
```

---

## API Examples

### Send Sales Event
```bash
curl -X POST https://api.example.com/sales \
  -H "Content-Type: application/json" \
  -d '{
    "transaction_id": "txn-001",
    "customer_id": "cust-001",
    "amount": 99.99,
    "category": "electronics",
    "timestamp": "2024-01-15T10:30:00Z"
  }'
```

### Response
```json
{
  "event_id": "evt-12345",
  "transaction_id": "txn-001",
  "request_id": "req-67890",
  "message": "Event received and queued for processing",
  "processing_time_ms": 45.2
}
```

---

## AWS CLI Shortcuts

### View API Endpoint
```bash
aws cloudformation describe-stacks \
  --stack-name ecommerce-analytics-pipeline \
  --query "Stacks[0].Outputs[?OutputKey=='ApiEndpoint'].OutputValue" \
  --output text
```

### Check Lambda Status
```bash
aws lambda get-function-concurrency \
  --function-name ecommerce-api-handler
```

### View DynamoDB Metrics
```bash
aws cloudwatch get-metric-statistics \
  --namespace AWS/DynamoDB \
  --metric-name ConsumedWriteCapacityUnits \
  --dimensions Name=TableName,Value=ecommerce-processed-transactions \
  --start-time 2024-01-15T00:00:00Z \
  --end-time 2024-01-15T01:00:00Z \
  --period 60 \
  --statistics Sum
```

### View Lambda Logs
```bash
aws logs tail /aws/lambda/ecommerce-api-handler --follow
```

### Get CloudWatch Dashboard
```bash
aws cloudwatch get-dashboard \
  --dashboard-name ecommerce-analytics-dashboard-dev
```

---

## Environment Variables

### Required
```bash
export ENVIRONMENT=dev
export AWS_REGION=us-east-1
export DEPLOYMENT_METHOD=cdk
```

### Optional
```bash
export DEBUG=false
export LOG_LEVEL=INFO
export ANOMALY_SCORE_THRESHOLD=0.75
```

---

## File Locations

| File | Purpose |
|------|---------|
| `infrastructure/cdk/app.py` | CDK entry point |
| `infrastructure/cdk/ecommerce_stack.py` | Main stack |
| `src/ingestion/api_handler.py` | API Lambda |
| `src/processing/batch_processor.py` | Batch ETL Lambda |
| `src/analytics/anomaly_detector.py` | Anomaly detection |
| `src/shared/data_models.py` | Pydantic models |
| `src/shared/logger.py` | Structured logging |
| `src/shared/metrics.py` | CloudWatch metrics |
| `scripts/deploy.sh` | Deployment automation |
| `scripts/generate_test_data.py` | Test data generation |
| `docs/architecture.md` | Architecture details |
| `docs/operations.md` | Operations guide |

---

## Troubleshooting Quick Links

| Issue | Solution |
|-------|----------|
| API returning 500 | Check `make logs` |
| High latency | Increase Lambda memory with `make deploy` |
| DynamoDB throttling | Check `make metrics` and switch to on-demand |
| Tests failing | Run `make lint` and `make test` |
| Deployment failed | Check CDK synthesis with `cdk synth` |

---

## Key Metrics to Monitor

```
API Response Time (p99):       < 200ms
Lambda Duration:               < 100ms
Kinesis Iterator Age:          < 1 min
DynamoDB Consumed Capacity:    < 80%
S3 Latency:                    < 500ms
Anomaly Detection Latency:     < 100ms
```

---

## Production Deployment Checklist

- [ ] Review architecture: `docs/architecture.md`
- [ ] Read operations guide: `docs/operations.md`
- [ ] Set environment to "prod"
- [ ] Configure KMS encryption keys
- [ ] Set up CloudWatch alarms
- [ ] Configure SNS subscriptions
- [ ] Run load tests: `make load-test`
- [ ] Enable VPC (optional)
- [ ] Enable X-Ray tracing
- [ ] Set up backup/disaster recovery
- [ ] Configure Lambda provisioned concurrency
- [ ] Review cost estimation

---

## Performance Tips

1. **Reduce Cold Starts**
   - Enable provisioned concurrency
   - Use Lambda layers for dependencies

2. **Optimize DynamoDB**
   - Use on-demand billing for variable load
   - Use TTL for automatic cleanup

3. **Reduce Lambda Duration**
   - Increase memory (more CPU)
   - Optimize Pydantic validation
   - Cache ML model in memory

4. **Monitor Costs**
   - Review CloudWatch cost metrics monthly
   - Use AWS Cost Explorer
   - Set up budget alerts

---

## Useful Links

- [AWS Lambda Best Practices](https://docs.aws.amazon.com/lambda/latest/dg/best-practices.html)
- [DynamoDB Design Patterns](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/best-practices.html)
- [Kinesis Performance](https://docs.aws.amazon.com/kinesis/latest/dev/performance.html)
- [CloudWatch Logs Insights](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AnalyzingLogData.html)

---

## Support

- **Documentation**: See `docs/` directory
- **Issues**: GitHub Issues
- **Slack**: #ecommerce-analytics
- **On-Call**: PagerDuty

---

**Last Updated**: January 2024  
**Version**: 1.0.0
