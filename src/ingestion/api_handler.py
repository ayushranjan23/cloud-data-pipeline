"""
API Gateway handler for POST /sales endpoint.
Validates incoming sales events, enriches metadata, and writes to Kinesis.
"""

import json
import os
import uuid
from datetime import datetime
from typing import Dict, Any

import boto3
import jsonschema
from jsonschema import validate, ValidationError

from shared.data_models import SalesEvent, EnrichedSalesEvent, APIResponse
from shared.logger import get_logger
from shared.metrics import MetricsCollector

logger = get_logger(__name__)
kinesis = boto3.client('kinesis')
metrics = MetricsCollector()

STREAM_NAME = os.environ.get('KINESIS_STREAM_NAME', 'ecommerce-sales-stream')
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), 'event_schema.json')

# Load JSON schema for validation
try:
    with open(SCHEMA_FILE, 'r') as f:
        EVENT_SCHEMA = json.load(f)
except FileNotFoundError:
    logger.warning(f"Schema file not found: {SCHEMA_FILE}")
    EVENT_SCHEMA = {}


def load_schema():
    """Load JSON schema from file for event validation."""
    try:
        with open(SCHEMA_FILE, 'r') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load schema: {e}")
        return {}


def validate_event(event_body: str) -> tuple[bool, Dict[str, Any], str]:
    """
    Validate incoming event against JSON schema.
    
    Args:
        event_body: Raw event body string
        
    Returns:
        (is_valid, parsed_dict, error_message)
    """
    try:
        # Parse JSON
        event_dict = json.loads(event_body)
    except json.JSONDecodeError as e:
        return False, {}, f"Invalid JSON: {str(e)}"
    
    # Validate with schema
    try:
        if EVENT_SCHEMA:
            validate(instance=event_dict, schema=EVENT_SCHEMA)
    except ValidationError as e:
        return False, {}, f"Schema validation failed: {e.message}"
    
    # Validate with Pydantic model
    try:
        sales_event = SalesEvent(**event_dict)
        return True, sales_event.dict(), ""
    except Exception as e:
        return False, {}, f"Validation error: {str(e)}"


def enrich_event(event_dict: Dict[str, Any], source_ip: str, user_agent: str) -> EnrichedSalesEvent:
    """
    Enrich event with metadata from API Gateway context.
    
    Args:
        event_dict: Validated event dictionary
        source_ip: Client IP address
        user_agent: Client user agent
        
    Returns:
        Enriched event with metadata
    """
    enriched = EnrichedSalesEvent(
        **event_dict,
        event_id=str(uuid.uuid4()),
        ingestion_timestamp=datetime.utcnow(),
        source_ip=source_ip,
        user_agent=user_agent
    )
    return enriched


def write_to_kinesis(event: EnrichedSalesEvent) -> tuple[bool, str]:
    """
    Write enriched event to Kinesis stream for real-time processing.
    
    Args:
        event: Enriched sales event
        
    Returns:
        (success, shard_id or error_message)
    """
    try:
        # Use customer_id as partition key for data distribution
        response = kinesis.put_record(
            StreamName=STREAM_NAME,
            Data=event.json(),
            PartitionKey=event.customer_id
        )
        shard_id = response.get('ShardId')
        logger.info(f"Written to Kinesis: {event.event_id} -> Shard: {shard_id}")
        return True, shard_id
    except Exception as e:
        logger.error(f"Kinesis write failed: {str(e)}", exc_info=True)
        return False, str(e)


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for API Gateway POST /sales endpoint.
    
    Flow:
    1. Extract and validate JSON payload
    2. Enrich with metadata (IP, timestamp, event_id)
    3. Write to Kinesis stream
    4. Return response with event_id for tracking
    
    Args:
        event: API Gateway Lambda proxy integration event
        context: Lambda context
        
    Returns:
        API Gateway Lambda proxy integration response
    """
    request_id = context.aws_request_id
    metrics.start_timer()
    
    try:
        # Extract API Gateway details
        body = event.get('body', '')
        source_ip = event.get('requestContext', {}).get('identity', {}).get('sourceIp', 'unknown')
        user_agent = event.get('headers', {}).get('user-agent', '')
        
        logger.info(f"Processing request {request_id} from {source_ip}")
        
        # 1. Validate event
        is_valid, event_dict, error_msg = validate_event(body)
        if not is_valid:
            logger.warning(f"Validation failed: {error_msg}")
            metrics.record_validation_error()
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'Validation failed',
                    'message': error_msg,
                    'request_id': request_id
                })
            }
        
        # 2. Enrich event
        try:
            enriched_event = enrich_event(event_dict, source_ip, user_agent)
        except Exception as e:
            logger.error(f"Enrichment failed: {str(e)}")
            metrics.record_processing_error()
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Enrichment failed',
                    'request_id': request_id
                })
            }
        
        # 3. Write to Kinesis
        success, shard_info = write_to_kinesis(enriched_event)
        if not success:
            logger.error(f"Kinesis write failed: {shard_info}")
            metrics.record_kinesis_error()
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Failed to process event',
                    'request_id': request_id
                })
            }
        
        # Success response
        metrics.record_success()
        duration_ms = metrics.get_duration_ms()
        
        response = {
            'event_id': enriched_event.event_id,
            'transaction_id': enriched_event.transaction_id,
            'request_id': request_id,
            'message': 'Event received and queued for processing',
            'processing_time_ms': duration_ms
        }
        
        logger.info(f"Request {request_id} succeeded in {duration_ms}ms")
        
        return {
            'statusCode': 200,
            'body': json.dumps(response),
            'headers': {
                'Content-Type': 'application/json',
                'X-Request-Id': request_id,
                'X-Event-Id': enriched_event.event_id
            }
        }
        
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        metrics.record_processing_error()
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': 'Internal server error',
                'request_id': request_id
            })
        }
