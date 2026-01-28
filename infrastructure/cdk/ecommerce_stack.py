"""
Main CDK Stack for E-Commerce Analytics Pipeline.
Orchestrates all AWS services: Lambda, API Gateway, Kinesis, DynamoDB, S3, Step Functions, etc.
"""

from aws_cdk import (
    core,
    aws_lambda as lambda_,
    aws_apigateway as apigw,
    aws_kinesis as kinesis,
    aws_dynamodb as dynamodb,
    aws_s3 as s3,
    aws_s3_notifications as s3_notif,
    aws_events as events,
    aws_events_targets as targets,
    aws_stepfunctions as sfn,
    aws_stepfunctions_tasks as tasks,
    aws_sns as sns,
    aws_sns_subscriptions as subscriptions,
    aws_logs as logs,
    aws_cloudwatch as cloudwatch,
    aws_iam as iam,
    aws_lambda_python as lambda_python,
    duration
)


class EcommerceAnalyticsStack(core.Stack):
    """CDK Stack for complete serverless analytics pipeline."""
    
    def __init__(self, scope: core.Construct, id: str, environment: str = 'dev', **kwargs):
        super().__init__(scope, id, **kwargs)
        
        self.environment = environment
        self.project_name = 'ecommerce-analytics'
        
        # Create all resources
        self._create_kinesis_streams()
        self._create_dynamodb_tables()
        self._create_s3_buckets()
        self._create_lambda_layers()
        self._create_lambda_functions()
        self._create_api_gateway()
        self._create_event_rules()
        self._create_step_functions()
        self._create_sns_topics()
        self._create_monitoring()
        
        # Create outputs
        self._create_outputs()
    
    def _create_kinesis_streams(self):
        """Create Kinesis streams for real-time ingestion."""
        self.sales_stream = kinesis.Stream(
            self, 'SalesStream',
            stream_name=f'{self.project_name}-sales-stream',
            shard_count=2,  # Auto-scaling recommended for production
            retention_period=duration.hours(24)
        )
        
        core.Tags.of(self.sales_stream).add('Environment', self.environment)
    
    def _create_dynamodb_tables(self):
        """Create DynamoDB tables for data storage."""
        # Processed transactions table
        self.processed_table = dynamodb.Table(
            self, 'ProcessedTransactions',
            table_name=f'{self.project_name}-processed-transactions-{self.environment}',
            partition_key=dynamodb.Attribute(name='transaction_id', type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name='date', type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            stream=dynamodb.StreamSpecification.NEW_AND_OLD_IMAGES
        )
        
        # Add GSI for querying by customer and date
        self.processed_table.add_global_secondary_index(
            index_name='CustomerDateIndex',
            partition_key=dynamodb.Attribute(name='customer_id', type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name='date', type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL
        )
        
        # Real-time aggregates table
        self.realtime_table = dynamodb.Table(
            self, 'RealtimeAggregates',
            table_name=f'{self.project_name}-realtime-aggregates-{self.environment}',
            partition_key=dynamodb.Attribute(name='agg_key', type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name='category', type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute='ttl'  # Auto-cleanup after 7 days
        )
        
        # Anomaly flags table
        self.anomaly_table = dynamodb.Table(
            self, 'AnomalyFlags',
            table_name=f'{self.project_name}-anomaly-flags-{self.environment}',
            partition_key=dynamodb.Attribute(name='transaction_id', type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name='flagged_at', type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST
        )
        
        core.Tags.of(self.processed_table).add('Environment', self.environment)
        core.Tags.of(self.realtime_table).add('Environment', self.environment)
        core.Tags.of(self.anomaly_table).add('Environment', self.environment)
    
    def _create_s3_buckets(self):
        """Create S3 buckets for data lake and archives."""
        # Data lake bucket
        self.data_lake = s3.Bucket(
            self, 'DataLake',
            bucket_name=f'{self.project_name}-data-lake-{core.Stack.of(self).account}-{self.environment}',
            versioned=True,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            lifecycle_rules=[
                s3.LifecycleRule(
                    prefix='raw/',
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.INTELLIGENT_TIERING,
                            transition_after=duration.days(30)
                        )
                    ]
                )
            ]
        )
        
        # Archive bucket
        self.archive_bucket = s3.Bucket(
            self, 'ArchiveBucket',
            bucket_name=f'{self.project_name}-archive-{core.Stack.of(self).account}-{self.environment}',
            encryption=s3.BucketEncryption.S3_MANAGED,
            lifecycle_rules=[
                s3.LifecycleRule(
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.GLACIER,
                            transition_after=duration.days(90)
                        )
                    ]
                )
            ]
        )
        
        # ML models bucket
        self.models_bucket = s3.Bucket(
            self, 'ModelsBucket',
            bucket_name=f'{self.project_name}-ml-models-{core.Stack.of(self).account}-{self.environment}',
            encryption=s3.BucketEncryption.S3_MANAGED
        )
        
        core.Tags.of(self.data_lake).add('Environment', self.environment)
        core.Tags.of(self.archive_bucket).add('Environment', self.environment)
        core.Tags.of(self.models_bucket).add('Environment', self.environment)
    
    def _create_lambda_layers(self):
        """Create Lambda layers for shared dependencies."""
        # Python dependencies layer
        self.deps_layer = lambda_python.PythonLayerVersion(
            self, 'DependenciesLayer',
            entry='../lambda-layers/dependencies',
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_11],
            description='Shared Python dependencies'
        )
    
    def _create_lambda_functions(self):
        """Create all Lambda functions."""
        # API Handler Lambda
        self.api_handler = lambda_python.PythonFunction(
            self, 'ApiHandler',
            entry='../../src/ingestion',
            handler='api_handler.lambda_handler',
            runtime=lambda_.Runtime.PYTHON_3_11,
            timeout=duration.seconds(30),
            memory_size=256,
            layers=[self.deps_layer],
            environment={
                'KINESIS_STREAM_NAME': self.sales_stream.stream_name,
                'ENVIRONMENT': self.environment
            },
            description='POST /sales endpoint handler'
        )
        
        # Grant permissions
        self.sales_stream.grant_write(self.api_handler)
        
        # Batch Processor Lambda
        self.batch_processor = lambda_python.PythonFunction(
            self, 'BatchProcessor',
            entry='../../src/processing',
            handler='batch_processor.lambda_handler',
            runtime=lambda_.Runtime.PYTHON_3_11,
            timeout=duration.seconds(300),
            memory_size=1024,
            layers=[self.deps_layer],
            environment={
                'PROCESSED_TABLE': self.processed_table.table_name,
                'ARCHIVE_BUCKET': self.archive_bucket.bucket_name,
                'ENVIRONMENT': self.environment
            },
            description='S3-triggered batch ETL processor'
        )
        
        # Grant permissions
        self.processed_table.grant_write_data(self.batch_processor)
        self.archive_bucket.grant_write(self.batch_processor)
        self.data_lake.grant_read(self.batch_processor)
        
        # Anomaly Detector Lambda
        self.anomaly_detector = lambda_python.PythonFunction(
            self, 'AnomalyDetector',
            entry='../../src/analytics',
            handler='anomaly_detector.lambda_handler',
            runtime=lambda_.Runtime.PYTHON_3_11,
            timeout=duration.seconds(60),
            memory_size=512,
            layers=[self.deps_layer],
            environment={
                'ANOMALY_TABLE': self.anomaly_table.table_name,
                'MODEL_BUCKET': self.models_bucket.bucket_name,
                'ENVIRONMENT': self.environment
            },
            description='ML-based anomaly detection'
        )
        
        # Grant permissions
        self.anomaly_table.grant_write_data(self.anomaly_detector)
        self.models_bucket.grant_read(self.anomaly_detector)
        
        core.Tags.of(self.api_handler).add('Environment', self.environment)
        core.Tags.of(self.batch_processor).add('Environment', self.environment)
        core.Tags.of(self.anomaly_detector).add('Environment', self.environment)
    
    def _create_api_gateway(self):
        """Create API Gateway for sales event ingestion."""
        api = apigw.RestApi(
            self, 'SalesApi',
            rest_api_name=f'{self.project_name}-api',
            description='E-commerce sales event ingestion API'
        )
        
        # POST /sales endpoint
        sales_resource = api.root.add_resource('sales')
        sales_resource.add_method(
            'POST',
            apigw.LambdaIntegration(
                self.api_handler,
                proxy=False,
                integration_responses=[
                    apigw.IntegrationResponse(
                        status_code='200',
                        response_templates={
                            'application/json': '$input.json("$")'
                        }
                    )
                ]
            ),
            method_responses=[
                apigw.MethodResponse(status_code='200')
            ]
        )
        
        # Add request validator
        validator = api.add_request_validator(
            'RequestValidator',
            validate_request_body=True,
            validate_request_parameters=True
        )
        
        # Enable CloudWatch logging
        api.add_stages(
            stage_options=apigw.StageOptions(
                logging_level=apigw.MethodLoggingLevel.INFO,
                data_trace_enabled=True,
                metrics_enabled=True
            )
        )
        
        self.api = api
        core.Tags.of(api).add('Environment', self.environment)
    
    def _create_event_rules(self):
        """Create EventBridge rules for scheduled tasks."""
        # Daily batch processing at 2 AM UTC
        events.Rule(
            self, 'DailyBatchRule',
            schedule=events.Schedule.cron(hour='2', minute='0'),
            targets=[
                targets.LambdaFunction(self.batch_processor)
            ]
        )
    
    def _create_step_functions(self):
        """Create Step Functions state machines."""
        # ETL state machine
        definition = sfn.Chain.start(
            tasks.LambdaInvoke(
                self, 'InvokeBatchProcessor',
                lambda_function=self.batch_processor,
                integration_pattern=sfn.IntegrationPattern.WAIT_FOR_TASK_TOKEN
            )
        )
        
        self.etl_machine = sfn.StateMachine(
            self, 'ETLStateMachine',
            definition=definition,
            state_machine_name=f'{self.project_name}-etl-state-machine'
        )
        
        core.Tags.of(self.etl_machine).add('Environment', self.environment)
    
    def _create_sns_topics(self):
        """Create SNS topics for alerts."""
        self.alert_topic = sns.Topic(
            self, 'AlertTopic',
            topic_name=f'{self.project_name}-alerts-{self.environment}',
            display_name='E-Commerce Analytics Alerts'
        )
        
        # Pass topic ARN to Lambda
        self.anomaly_detector.add_environment('ALERT_SNS_TOPIC', self.alert_topic.topic_arn)
        self.alert_topic.grant_publish(self.anomaly_detector)
        
        core.Tags.of(self.alert_topic).add('Environment', self.environment)
    
    def _create_monitoring(self):
        """Create CloudWatch dashboards and alarms."""
        dashboard = cloudwatch.Dashboard(
            self, 'Dashboard',
            dashboard_name=f'{self.project_name}-dashboard-{self.environment}'
        )
        
        # API invocations metric
        dashboard.add_widgets(
            cloudwatch.GraphWidget(
                title='API Invocations',
                left=[
                    self.api_handler.metric_invocations()
                ]
            ),
            cloudwatch.GraphWidget(
                title='API Errors',
                left=[
                    self.api_handler.metric_errors()
                ]
            )
        )
        
        core.Tags.of(dashboard).add('Environment', self.environment)
    
    def _create_outputs(self):
        """Create stack outputs."""
        core.CfnOutput(
            self, 'ApiEndpoint',
            value=self.api.url,
            description='API Gateway endpoint for sales events'
        )
        
        core.CfnOutput(
            self, 'KinesisStreamArn',
            value=self.sales_stream.stream_arn,
            description='Kinesis stream for real-time events'
        )
        
        core.CfnOutput(
            self, 'ProcessedTableName',
            value=self.processed_table.table_name,
            description='DynamoDB table for processed transactions'
        )
        
        core.CfnOutput(
            self, 'DataLakeBucketName',
            value=self.data_lake.bucket_name,
            description='S3 data lake bucket'
        )
