"""
CloudWatch Metrics utility for publishing custom metrics.
Supports batch operations and automatic namespace/dimension handling.
"""

import time
from typing import Dict, Any, List, Optional
import boto3
from datetime import datetime

cloudwatch = boto3.client('cloudwatch')


class MetricsCollector:
    """Collect and publish CloudWatch metrics."""
    
    def __init__(self, namespace: str = 'EcommerceAnalytics'):
        self.namespace = namespace
        self.metrics: List[Dict[str, Any]] = []
        self.start_time = None
        self.dimensions = {}
    
    def start_timer(self):
        """Start timing for latency metrics."""
        self.start_time = time.time()
    
    def get_duration_ms(self) -> float:
        """Get elapsed time in milliseconds."""
        if self.start_time is None:
            return 0.0
        return (time.time() - self.start_time) * 1000
    
    def set_dimensions(self, **kwargs):
        """Set dimensions for all metrics (e.g., environment, function_name)."""
        self.dimensions = {
            'Dimensions': [
                {'Name': k, 'Value': str(v)}
                for k, v in kwargs.items()
            ]
        }
    
    def add_metric(self, metric_name: str, value: float, unit: str = 'None'):
        """
        Add a metric to the batch.
        
        Args:
            metric_name: Name of metric
            value: Metric value
            unit: Unit (Count, Seconds, Milliseconds, Bytes, etc.)
        """
        self.metrics.append({
            'MetricName': metric_name,
            'Value': value,
            'Unit': unit,
            'Timestamp': datetime.utcnow(),
            **self.dimensions
        })
    
    def record_success(self):
        """Record successful operation."""
        self.add_metric('SuccessCount', 1, 'Count')
    
    def record_validation_error(self):
        """Record validation error."""
        self.add_metric('ValidationErrorCount', 1, 'Count')
    
    def record_processing_error(self):
        """Record processing error."""
        self.add_metric('ProcessingErrorCount', 1, 'Count')
    
    def record_kinesis_error(self):
        """Record Kinesis operation error."""
        self.add_metric('KinesisErrorCount', 1, 'Count')
    
    def record_dynamodb_error(self):
        """Record DynamoDB operation error."""
        self.add_metric('DynamoDBErrorCount', 1, 'Count')
    
    def record_latency(self):
        """Record operation latency in milliseconds."""
        duration = self.get_duration_ms()
        self.add_metric('OperationLatency', duration, 'Milliseconds')
    
    def record_custom_metric(self, metric_name: str, value: float, unit: str = 'None'):
        """Record custom metric."""
        self.add_metric(metric_name, value, unit)
    
    def publish(self):
        """
        Publish all collected metrics to CloudWatch.
        CloudWatch has max 20 metrics per request, so batch if needed.
        """
        if not self.metrics:
            return
        
        # Batch metrics in groups of 20
        for i in range(0, len(self.metrics), 20):
            batch = self.metrics[i:i+20]
            try:
                cloudwatch.put_metric_data(
                    Namespace=self.namespace,
                    MetricData=batch
                )
            except Exception as e:
                print(f"Failed to publish metrics: {e}")
    
    def __enter__(self):
        """Context manager entry."""
        self.start_timer()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - auto-publish metrics."""
        if exc_type is None:
            self.record_latency()
            self.record_success()
        else:
            self.record_processing_error()
        self.publish()


class MetricsBuffer:
    """Buffer metrics for batch publishing (e.g., in stream processors)."""
    
    def __init__(self, namespace: str = 'EcommerceAnalytics', max_batch_size: int = 100):
        self.namespace = namespace
        self.buffer: List[Dict[str, Any]] = []
        self.max_batch_size = max_batch_size
    
    def add(self, metric_name: str, value: float, unit: str = 'None', **dimensions):
        """Add metric to buffer."""
        metric = {
            'MetricName': metric_name,
            'Value': value,
            'Unit': unit,
            'Timestamp': datetime.utcnow(),
        }
        
        if dimensions:
            metric['Dimensions'] = [
                {'Name': k, 'Value': str(v)}
                for k, v in dimensions.items()
            ]
        
        self.buffer.append(metric)
        
        # Auto-flush if buffer is full
        if len(self.buffer) >= self.max_batch_size:
            self.flush()
    
    def flush(self):
        """Publish all buffered metrics."""
        if not self.buffer:
            return
        
        try:
            for i in range(0, len(self.buffer), 20):
                batch = self.buffer[i:i+20]
                cloudwatch.put_metric_data(
                    Namespace=self.namespace,
                    MetricData=batch
                )
        except Exception as e:
            print(f"Failed to flush metrics: {e}")
        finally:
            self.buffer = []
