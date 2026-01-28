"""
S3-triggered Lambda for daily batch processing.
Reads raw sales data from S3, applies transformations, and writes to DynamoDB.
"""

import json
import os
from typing import Dict, Any, List
import boto3
import pandas as pd
from io import BytesIO
from datetime import datetime

from shared.data_models import ProcessedTransaction
from shared.logger import get_logger
from shared.metrics import MetricsCollector

logger = get_logger(__name__)
s3 = boto3.client('s3')
dynamodb = boto3.resource('dynamodb')

PROCESSED_TABLE = os.environ.get('PROCESSED_TABLE', 'processed-transactions')
ARCHIVE_BUCKET = os.environ.get('ARCHIVE_BUCKET', 'ecommerce-archive')


def read_s3_csv(bucket: str, key: str) -> pd.DataFrame:
    """
    Read CSV file from S3 into pandas DataFrame.
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
        
    Returns:
        DataFrame with CSV contents
    """
    try:
        obj = s3.get_object(Bucket=bucket, Key=key)
        df = pd.read_csv(obj['Body'])
        logger.info(f"Read {len(df)} rows from s3://{bucket}/{key}")
        return df
    except Exception as e:
        logger.error(f"Failed to read S3 object: {e}")
        raise


def transform_transactions(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Apply transformations to raw transaction data.
    
    Transformations:
    - Calculate additional fields (day_of_week, hour_of_day)
    - Standardize amounts to 2 decimal places
    - Create category flags
    - Handle missing values
    
    Args:
        df: Raw transaction DataFrame
        
    Returns:
        List of transformed transaction dictionaries
    """
    try:
        # Ensure required columns exist
        required_cols = ['transaction_id', 'timestamp', 'customer_id', 'amount', 'category']
        if not all(col in df.columns for col in required_cols):
            missing = [c for c in required_cols if c not in df.columns]
            raise ValueError(f"Missing required columns: {missing}")
        
        # Parse timestamp
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        
        # Calculate derived fields
        df['date'] = df['timestamp'].dt.date.astype(str)
        df['hour'] = df['timestamp'].dt.hour
        df['day_of_week'] = df['timestamp'].dt.day_name()
        df['week_of_year'] = df['timestamp'].dt.isocalendar().week
        
        # Standardize amounts
        df['amount'] = df['amount'].astype(float).round(2)
        
        # Enrich with business rules
        df['high_value'] = df['amount'] > 500
        df['bulk_purchase'] = df.get('quantity', 0) > 10 if 'quantity' in df.columns else False
        
        # Create category flags
        for category in df['category'].unique():
            df[f'is_{category.lower()}'] = df['category'] == category
        
        # Convert to list of dicts for DynamoDB
        transactions = []
        for _, row in df.iterrows():
            transaction = {
                'transaction_id': row['transaction_id'],
                'timestamp': row['timestamp'].isoformat(),
                'date': row['date'],
                'hour': int(row['hour']),
                'day_of_week': row['day_of_week'],
                'week_of_year': int(row['week_of_year']),
                'customer_id': row['customer_id'],
                'amount': float(row['amount']),
                'category': row['category'],
                'high_value': bool(row['high_value']),
                'bulk_purchase': bool(row.get('bulk_purchase', False)),
                'processing_timestamp': datetime.utcnow().isoformat()
            }
            
            # Add optional fields if present
            if 'quantity' in row and pd.notna(row['quantity']):
                transaction['quantity'] = int(row['quantity'])
            if 'product_id' in row and pd.notna(row['product_id']):
                transaction['product_id'] = str(row['product_id'])
            if 'payment_method' in row and pd.notna(row['payment_method']):
                transaction['payment_method'] = str(row['payment_method'])
            
            transactions.append(transaction)
        
        logger.info(f"Transformed {len(transactions)} transactions")
        return transactions
    
    except Exception as e:
        logger.error(f"Transformation failed: {e}")
        raise


def write_to_dynamodb(transactions: List[Dict[str, Any]], table_name: str) -> tuple[int, int]:
    """
    Write transformed transactions to DynamoDB.
    Uses batch write to improve performance.
    
    Args:
        transactions: List of transaction dictionaries
        table_name: DynamoDB table name
        
    Returns:
        (success_count, error_count)
    """
    table = dynamodb.Table(table_name)
    success_count = 0
    error_count = 0
    
    # Batch write in groups of 25 (DynamoDB limit)
    for i in range(0, len(transactions), 25):
        batch = transactions[i:i+25]
        
        try:
            with table.batch_writer(
                batch_size=25,
                overwrite_by_pkeys=['transaction_id', 'date']
            ) as batch_writer:
                for transaction in batch:
                    try:
                        batch_writer.put_item(Item=transaction)
                        success_count += 1
                    except Exception as e:
                        logger.error(f"Failed to write transaction {transaction.get('transaction_id')}: {e}")
                        error_count += 1
        except Exception as e:
            logger.error(f"Batch write failed: {e}")
            error_count += len(batch)
    
    logger.info(f"DynamoDB write completed: {success_count} success, {error_count} errors")
    return success_count, error_count


def archive_processed_file(bucket: str, key: str, archive_bucket: str):
    """
    Copy processed file to archive bucket and delete from source.
    
    Args:
        bucket: Source bucket
        key: S3 object key
        archive_bucket: Archive bucket name
    """
    try:
        # Copy to archive
        copy_source = {'Bucket': bucket, 'Key': key}
        archive_key = f"processed/{datetime.utcnow().strftime('%Y/%m/%d')}/{key}"
        s3.copy_object(CopySource=copy_source, Bucket=archive_bucket, Key=archive_key)
        
        # Delete from source
        s3.delete_object(Bucket=bucket, Key=key)
        
        logger.info(f"Archived {key} to {archive_bucket}/{archive_key}")
    except Exception as e:
        logger.error(f"Archiving failed: {e}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for S3-triggered batch processing.
    
    Flow:
    1. Extract S3 bucket and key from S3:ObjectCreated:Put event
    2. Read CSV from S3
    3. Transform data (enrich, validate, calculate metrics)
    4. Write to DynamoDB
    5. Archive source file
    
    Args:
        event: S3 event
        context: Lambda context
        
    Returns:
        Processing result summary
    """
    request_id = context.aws_request_id
    metrics = MetricsCollector()
    metrics.start_timer()
    
    try:
        # Extract S3 details from event
        records = event.get('Records', [])
        if not records:
            logger.warning("No S3 records in event")
            return {'statusCode': 400, 'message': 'No records'}
        
        record = records[0]
        bucket = record['s3']['bucket']['name']
        key = record['s3']['object']['key']
        
        logger.info(f"Processing S3 event: s3://{bucket}/{key}")
        
        # 1. Read from S3
        df = read_s3_csv(bucket, key)
        metrics.add_metric('RecordsRead', len(df), 'Count')
        
        if df.empty:
            logger.warning(f"Empty CSV file: {key}")
            return {'statusCode': 400, 'message': 'Empty file'}
        
        # 2. Transform
        transactions = transform_transactions(df)
        
        # 3. Write to DynamoDB
        success, errors = write_to_dynamodb(transactions, PROCESSED_TABLE)
        metrics.add_metric('TransactionsWritten', success, 'Count')
        if errors > 0:
            metrics.add_metric('TransactionErrors', errors, 'Count')
        
        # 4. Archive file
        archive_processed_file(bucket, key, ARCHIVE_BUCKET)
        
        # Publish metrics
        metrics.record_latency()
        metrics.record_success()
        metrics.publish()
        
        duration_ms = metrics.get_duration_ms()
        logger.info(f"Batch processing completed: {success} records in {duration_ms}ms")
        
        return {
            'statusCode': 200,
            'request_id': request_id,
            'bucket': bucket,
            'key': key,
            'records_processed': success,
            'records_failed': errors,
            'processing_time_ms': duration_ms
        }
        
    except Exception as e:
        logger.error(f"Batch processing failed: {e}", exc_info=True)
        metrics.record_processing_error()
        metrics.publish()
        
        return {
            'statusCode': 500,
            'request_id': request_id,
            'error': str(e)
        }
