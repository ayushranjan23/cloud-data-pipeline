"""
Kinesis stream consumer Lambda for real-time sales event processing.
Decodes base64-encoded records from Kinesis and triggers downstream processing.
"""

import json
import base64
from typing import Dict, Any, List
import boto3
from datetime import datetime

from shared.data_models import EnrichedSalesEvent
from shared.logger import get_logger
from shared.metrics import MetricsCollector

logger = get_logger(__name__)
dynamodb = boto3.resource('dynamodb')
lambda_client = boto3.client('lambda')

REALTIME_AGGREGATE_TABLE = os.environ.get('REALTIME_AGGREGATE_TABLE', 'realtime-aggregates')
REALTIME_AGGREGATOR_FUNCTION = os.environ.get('REALTIME_AGGREGATOR_FUNCTION', 'ecommerce-realtime-aggregator')


def process_kinesis_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Decode and parse Kinesis record.
    
    Args:
        record: Kinesis stream record
        
    Returns:
        Parsed event dictionary
    """
    try:
        # Kinesis data is base64-encoded
        payload = base64.b64decode(record['kinesis']['data']).decode('utf-8')
        event = json.loads(payload)
        return event
    except Exception as e:
        logger.error(f"Failed to decode Kinesis record: {e}")
        raise


def write_to_realtime_aggregate(event: Dict[str, Any]):
    """
    Update real-time aggregates in DynamoDB based on incoming event.
    Uses atomic counter updates for performance.
    
    Args:
        event: Parsed sales event
    """
    table = dynamodb.Table(REALTIME_AGGREGATE_TABLE)
    
    try:
        # Create partition key: date#hour
        timestamp = datetime.fromisoformat(event.get('timestamp', datetime.utcnow().isoformat()))
        partition_key = f"{timestamp.strftime('%Y-%m-%d')}#{timestamp.hour:02d}"
        
        # Update atomic counters
        table.update_item(
            Key={'agg_key': partition_key, 'category': event.get('category', 'unknown')},
            UpdateExpression="""
                ADD transaction_count :one, total_amount :amount
                SET last_updated = :now
            """,
            ExpressionAttributeValues={
                ':one': 1,
                ':amount': float(event.get('amount', 0)),
                ':now': datetime.utcnow().isoformat()
            },
            ReturnValues='UPDATED_NEW'
        )
        
        logger.info(f"Updated realtime aggregate for {partition_key}")
    except Exception as e:
        logger.error(f"Failed to update realtime aggregate: {e}")
        # Don't raise - continue processing other records


def invoke_anomaly_detector(event: Dict[str, Any]):
    """
    Asynchronously invoke anomaly detector Lambda for this event.
    
    Args:
        event: Sales event to check for anomalies
    """
    try:
        lambda_client.invoke(
            FunctionName=REALTIME_AGGREGATOR_FUNCTION,
            InvocationType='Event',  # Asynchronous
            Payload=json.dumps(event)
        )
        logger.info(f"Invoked anomaly detector for event {event.get('event_id')}")
    except Exception as e:
        logger.error(f"Failed to invoke anomaly detector: {e}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for Kinesis stream events.
    
    Flow:
    1. Decode each Kinesis record
    2. Validate against Pydantic model
    3. Update realtime aggregates in DynamoDB
    4. Invoke anomaly detection for high-value transactions
    5. Report batch results
    
    Args:
        event: Kinesis stream event
        context: Lambda context
        
    Returns:
        Batch processing result
    """
    request_id = context.aws_request_id
    metrics = MetricsCollector()
    metrics.start_timer()
    
    records = event.get('Records', [])
    logger.info(f"Processing {len(records)} Kinesis records")
    
    successful = 0
    failed = 0
    failed_record_ids = []
    
    try:
        for record in records:
            try:
                # 1. Decode record
                event_dict = process_kinesis_record(record)
                event_id = event_dict.get('event_id', 'unknown')
                
                # 2. Validate with Pydantic
                try:
                    sales_event = EnrichedSalesEvent(**event_dict)
                except Exception as e:
                    logger.error(f"Validation failed for event {event_id}: {e}")
                    metrics.record_validation_error()
                    failed_record_ids.append(record['kinesis']['sequenceNumber'])
                    failed += 1
                    continue
                
                # 3. Update realtime aggregates
                write_to_realtime_aggregate(event_dict)
                
                # 4. Check for high-value transactions (async anomaly detection)
                if float(event_dict.get('amount', 0)) > 1000:
                    invoke_anomaly_detector(event_dict)
                
                successful += 1
                metrics.add_metric('EventProcessed', 1, 'Count')
                
            except Exception as e:
                logger.error(f"Error processing record: {e}")
                metrics.record_processing_error()
                failed_record_ids.append(record['kinesis']['sequenceNumber'])
                failed += 1
        
        # Report batch results
        metrics.record_latency()
        metrics.add_metric('BatchSuccessfulRecords', successful, 'Count')
        metrics.add_metric('BatchFailedRecords', failed, 'Count')
        metrics.publish()
        
        # If some records failed, report for DLQ handling
        result = {
            'statusCode': 200,
            'request_id': request_id,
            'batch_item_failures': [
                {'itemId': fid} for fid in failed_record_ids
            ] if failed_record_ids else [],
            'successful_records': successful,
            'failed_records': failed,
            'processing_time_ms': metrics.get_duration_ms()
        }
        
        logger.info(f"Batch processing complete: {successful} success, {failed} failed")
        return result
        
    except Exception as e:
        logger.error(f"Batch processing failed: {e}", exc_info=True)
        metrics.record_processing_error()
        metrics.publish()
        
        return {
            'statusCode': 500,
            'request_id': request_id,
            'error': str(e),
            'batch_item_failures': [{'itemId': r['kinesis']['sequenceNumber']} for r in records]
        }
