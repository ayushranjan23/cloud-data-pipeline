"""
Architecture documentation for E-Commerce Analytics Pipeline.
"""

# E-Commerce Analytics Pipeline Architecture

## Overview

The E-Commerce Analytics Pipeline is a fully serverless AWS solution for real-time and batch processing of e-commerce transaction data. It provides real-time anomaly detection, aggregation, and analytics capabilities with enterprise-grade monitoring and scalability.

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Sales Events API                             │
│                    (API Gateway + Lambda)                           │
│                  POST /sales - 50 req/sec capacity                  │
└──────────────────────────┬──────────────────────────────────────────┘
                           │ (JSON validation)
                           ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      Kinesis Stream                                  │
│                  (4 shards, 24-hour retention)                      │
│              Real-time event ingestion & buffering                  │
└──────────────────────────┬──────────────────────────────────────────┘
         ┌────────────────┼────────────────┐
         │                │                │
         ▼                ▼                ▼
    ┌─────────────┐  ┌──────────────┐  ┌────────────────┐
    │  Real-time  │  │   DynamoDB   │  │    S3 Data     │
    │Aggregation  │  │  Streaming   │  │     Lake       │
    │   (Lambda)  │  │   (Events)   │  │  (Batch ETL)   │
    └──────┬──────┘  └──────┬───────┘  └────────┬───────┘
           │                 │                    │
           ▼                 ▼                    ▼
    ┌─────────────────────────────────────────────────────┐
    │           DynamoDB Tables                           │
    │ ┌──────────┐  ┌──────────┐  ┌──────────────────┐   │
    │ │Processed │  │Real-time │  │ Anomaly Flags    │   │
    │ │Transact- │  │Aggregates│  │                  │   │
    │ │ions      │  │(TTL: 7d) │  │(ML Scoring)      │   │
    │ └──────────┘  └──────────┘  └──────────────────┘   │
    └──────────────────────────────────────────────────────┘
           │                 │                    │
           └────────────────┬┴────────────────────┘
                            │
                            ▼
          ┌──────────────────────────────────┐
          │   QuickSight Dashboard           │
          │   - Real-time metrics            │
          │   - Anomaly trends               │
          │   - Revenue analytics            │
          └──────────────────────────────────┘
```

## Key Components

### 1. **API Gateway + Lambda (Ingestion)**
- **Purpose**: Accept sales events via HTTP POST
- **Endpoint**: POST /sales
- **Processing**: 
  - JSON schema validation
  - Pydantic model validation
  - Metadata enrichment (timestamp, event_id, source_ip)
  - Publishing to Kinesis
- **SLA**: < 100ms latency, 99.9% availability
- **Capacity**: Auto-scales to handle thousands of concurrent requests

### 2. **Kinesis Stream (Real-time Ingestion)**
- **Purpose**: Buffer and distribute events to multiple consumers
- **Configuration**: 
  - 4 shards (scalable on-demand)
  - 24-hour retention
  - On-demand billing
- **Throughput**: ~50,000 events/second
- **Consumer Groups**: 
  - Real-time aggregation
  - Anomaly detection
  - Direct DynamoDB writes

### 3. **Lambda Functions (Processing)**

#### a. **API Handler**
- Validates and enriches incoming events
- Publishes to Kinesis stream
- Returns event_id for tracking

#### b. **Batch Processor**
- Triggered by S3 ObjectCreated events (daily at 2 AM)
- Reads raw CSV data from S3
- Applies transformations:
  - Date/hour calculations
  - Category enrichment
  - High-value transaction flags
- Writes to DynamoDB via batch operations
- Archives processed files to Glacier

#### c. **Anomaly Detector**
- Consumes events from Kinesis or direct Lambda invocation
- ML-based detection (Isolation Forest):
  - Feature engineering (amount, time, quantity)
  - Model inference (< 50ms)
  - Hybrid scoring (70% ML + 30% rules)
- Rule-based detection:
  - Amount thresholds ($10k, $1k)
  - Time-based anomalies (3-5 AM)
  - Bulk quantity flags
- Writes flags to DynamoDB
- Publishes alerts via SNS (score >= 0.75)

#### d. **Real-time Aggregator**
- Triggered by DynamoDB Streams
- Updates hourly aggregates
- Atomic counter operations (< 10ms latency)
- TTL-based auto-cleanup

### 4. **DynamoDB Tables**

#### a. **Processed Transactions**
- **Partition Key**: transaction_id
- **Sort Key**: date
- **GSI**: customer_id + date (for customer analysis)
- **TTL**: None (archival handled by lifecycle policies)
- **Streaming**: Enabled for real-time triggers

#### b. **Real-time Aggregates**
- **Partition Key**: agg_key (date#hour)
- **Sort Key**: category
- **TTL**: 7 days (auto-delete old data)
- **Atomic Updates**: Minimal write conflicts

#### c. **Anomaly Flags**
- **Partition Key**: transaction_id
- **Sort Key**: flagged_at
- **Attributes**: ML score, detection method, reasons
- **Retention**: 90 days (manual lifecycle)

### 5. **S3 Data Lake**
- **Raw Data Bucket**: `ecommerce-data-lake-{account}-{env}`
  - Prefix: `raw/` (daily uploads from external systems)
  - Lifecycle: Intelligent-Tiering after 30 days
- **Archive Bucket**: `ecommerce-archive-{account}-{env}`
  - Prefix: `processed/{year}/{month}/{day}/`
  - Lifecycle: Glacier after 90 days
  - Retention: 7 years for compliance

### 6. **Monitoring & Observability**

#### CloudWatch Metrics
- API invocation count/latency
- Kinesis iterator age
- DynamoDB consumed capacity
- Lambda duration and errors
- Anomalies detected per hour

#### CloudWatch Dashboard
- Real-time API performance
- Data pipeline status
- Anomaly detection trends
- Resource utilization

#### CloudWatch Logs
- Structured JSON logging from all Lambda functions
- Log groups with retention: 30 days

#### X-Ray
- Tracing enabled for Lambda functions
- Service map visualization
- Latency analysis

### 7. **Security**

#### Network
- All data in transit: TLS 1.2+
- VPC-isolated (optional) for DynamoDB

#### Access Control
- IAM roles with least privilege
- API Key/throttling via API Gateway
- CloudTrail audit logging

#### Data Protection
- S3 encryption: KMS (customer-managed keys)
- DynamoDB encryption: KMS
- Secrets Manager for API keys

#### Compliance
- PCI DSS compliant architecture
- GDPR-ready (TTL cleanup, audit logs)
- Data residency: Single region

## Data Flow

### Real-Time Flow (< 5 second latency)
1. Client POSTs sales event to API Gateway
2. Lambda validates and enriches event
3. Event published to Kinesis stream
4. Realtime aggregator Lambda processes event
5. Atomic counter update in DynamoDB
6. QuickSight refreshes dashboard (real-time)

### Batch Flow (Daily)
1. Scheduled EventBridge rule triggers at 2 AM UTC
2. Batch processor Lambda invoked
3. Reads 24-hour raw data from S3
4. Transforms and validates records
5. Batch writes to DynamoDB (25 items/request)
6. Archives processed file to Glacier
7. Sends completion notification via SNS

### Anomaly Detection Flow
1. High-value transaction detected ($> 1000)
2. Async Lambda invocation for anomaly detector
3. ML model inference (isolation forest)
4. Rule-based scoring combined
5. Result written to anomaly DynamoDB table
6. If score >= 0.75, SNS alert published

## Scaling Characteristics

| Component | Scaling | Max Capacity | Cost Model |
|-----------|---------|--------------|------------|
| API Gateway | Auto (no config) | 10k req/sec | Per request + cache |
| Lambda | Auto (concurrent) | 1000 concurrency | Per GB-second |
| Kinesis | On-demand | ~50k events/sec | Per shard-hour + traffic |
| DynamoDB | On-demand | ~40k write units/sec | Per write unit |
| S3 | Auto | Unlimited | Per GB stored + requests |

## Cost Estimation (Monthly - Dev Environment)

- **API Gateway**: ~$5 (1M requests)
- **Lambda**: ~$15 (1B GB-seconds)
- **Kinesis**: ~$20 (24-hour retention, 2 shards)
- **DynamoDB**: ~$25 (on-demand)
- **S3**: ~$10 (100 GB storage)
- **CloudWatch**: ~$5
- **Total**: ~$80/month

Production environment with 100M monthly transactions: ~$500/month

## Deployment Options

### Option 1: AWS CDK (Recommended)
- Infrastructure as Python code
- Faster development iteration
- Type-safe constructs
- Easy testing

### Option 2: Terraform
- Multi-cloud portability
- Mature ecosystem
- State management
- Team collaboration

### Option 3: AWS SAM
- Lambda-native format
- Quick prototyping
- CloudFormation compatible
- Local testing with `sam local`

## Production Checklist

### Before Deployment
- [ ] VPC configuration reviewed
- [ ] KMS key created and policies set
- [ ] IAM roles with least privilege
- [ ] Secrets Manager values populated
- [ ] CloudTrail enabled
- [ ] Cost budgets configured
- [ ] Backup/disaster recovery plan

### Post-Deployment
- [ ] DNS/domain configured
- [ ] API Gateway throttling enabled
- [ ] CloudWatch alarms configured
- [ ] SNS subscriptions for alerts
- [ ] Load testing completed (K6)
- [ ] Security scanning (IAM, CloudFormation)
- [ ] Documentation updated

### Ongoing
- [ ] Weekly cost reviews
- [ ] Monthly performance analysis
- [ ] Quarterly security audit
- [ ] Annual disaster recovery drill
- [ ] Model retraining (anomaly detector: quarterly)

## Troubleshooting

### High API Latency
1. Check Kinesis iterator age
2. Verify Lambda cold start (provisioned concurrency)
3. Monitor DynamoDB write throttling
4. Review CloudWatch X-Ray traces

### Increased Anomaly False Positives
1. Retrain ML model with recent data
2. Adjust rule-based thresholds
3. Review business rule changes
4. Add feature engineering

### Data Processing Delays
1. Check S3 upload frequency
2. Verify Lambda timeout settings
3. Monitor batch processor error logs
4. Scale DynamoDB capacity if needed

## References
- [AWS Serverless Application Repository](https://serverlessrepo.aws.amazon.com/)
- [AWS Lambda Best Practices](https://docs.aws.amazon.com/lambda/latest/dg/best-practices.html)
- [DynamoDB Design Patterns](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/best-practices.html)
- [Kinesis Best Practices](https://docs.aws.amazon.com/kinesis/latest/dev/best-practices.html)
