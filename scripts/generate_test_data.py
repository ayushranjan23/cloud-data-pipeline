"""
Generate synthetic test data for E-Commerce Analytics Pipeline.
Supports Kinesis stream publishing, S3 upload, and local JSON generation.
"""

import json
import random
import argparse
import boto3
from datetime import datetime, timedelta
from typing import Dict, List, Any
import uuid

# AWS clients
kinesis = boto3.client('kinesis')
s3 = boto3.client('s3')

# Configuration
CATEGORIES = ['electronics', 'clothing', 'books', 'home', 'sports', 'toys']
PAYMENT_METHODS = ['credit_card', 'debit_card', 'paypal', 'apple_pay', 'google_pay']
CURRENCIES = ['USD', 'EUR', 'GBP']


def generate_sale_event() -> Dict[str, Any]:
    """Generate a random sales event."""
    now = datetime.utcnow()
    timestamp = now - timedelta(seconds=random.randint(0, 3600))
    
    # Generate amount with some high-value transactions (5%)
    if random.random() < 0.05:
        amount = random.uniform(1000, 50000)
    else:
        amount = random.uniform(9.99, 999.99)
    
    event = {
        'transaction_id': str(uuid.uuid4()),
        'customer_id': f"cust-{random.randint(1000, 99999)}",
        'amount': round(amount, 2),
        'category': random.choice(CATEGORIES),
        'currency': random.choice(CURRENCIES),
        'payment_method': random.choice(PAYMENT_METHODS),
        'quantity': random.randint(1, 20),
        'product_id': f"prod-{random.randint(10000, 99999)}",
        'timestamp': timestamp.isoformat() + 'Z',
    }
    
    return event


def generate_batch(count: int) -> List[Dict[str, Any]]:
    """Generate batch of sales events."""
    return [generate_sale_event() for _ in range(count)]


def publish_to_kinesis(stream_name: str, events: List[Dict[str, Any]]):
    """Publish events to Kinesis stream."""
    print(f"Publishing {len(events)} events to Kinesis stream: {stream_name}")
    
    successful = 0
    failed = 0
    
    for event in events:
        try:
            kinesis.put_record(
                StreamName=stream_name,
                Data=json.dumps(event),
                PartitionKey=event['customer_id']
            )
            successful += 1
        except Exception as e:
            print(f"Failed to publish event: {e}")
            failed += 1
    
    print(f"Published {successful} events, {failed} failed")


def upload_to_s3(bucket: str, key: str, events: List[Dict[str, Any]]):
    """Upload events as CSV to S3."""
    print(f"Uploading {len(events)} events to S3: s3://{bucket}/{key}")
    
    # Convert to CSV format
    if not events:
        print("No events to upload")
        return
    
    # Get headers from first event
    headers = list(events[0].keys())
    
    csv_lines = [','.join(headers)]
    for event in events:
        values = [str(event.get(h, '')) for h in headers]
        csv_lines.append(','.join(values))
    
    csv_content = '\n'.join(csv_lines)
    
    try:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=csv_content.encode('utf-8'),
            ContentType='text/csv'
        )
        print(f"Successfully uploaded {len(events)} events to S3")
    except Exception as e:
        print(f"Failed to upload to S3: {e}")


def save_to_file(filename: str, events: List[Dict[str, Any]]):
    """Save events to local JSON file (one event per line)."""
    print(f"Saving {len(events)} events to file: {filename}")
    
    with open(filename, 'w') as f:
        for event in events:
            f.write(json.dumps(event) + '\n')
    
    print(f"Successfully saved {len(events)} events")


def generate_anomalies(base_events: List[Dict[str, Any]], count: int) -> List[Dict[str, Any]]:
    """Generate events with anomaly characteristics."""
    anomalies = []
    
    for _ in range(count):
        event = generate_sale_event()
        
        # Create anomalies
        anomaly_type = random.choice(['high_amount', 'bulk_quantity', 'unusual_time'])
        
        if anomaly_type == 'high_amount':
            event['amount'] = random.uniform(5000, 100000)
        elif anomaly_type == 'bulk_quantity':
            event['quantity'] = random.randint(100, 500)
        elif anomaly_type == 'unusual_time':
            midnight = datetime.utcnow().replace(hour=3, minute=0, second=0)
            event['timestamp'] = midnight.isoformat() + 'Z'
        
        anomalies.append(event)
    
    return anomalies


def main():
    """Main function."""
    parser = argparse.ArgumentParser(
        description='Generate synthetic test data for E-Commerce Analytics Pipeline'
    )
    
    parser.add_argument(
        '--count',
        type=int,
        default=100,
        help='Number of events to generate'
    )
    
    parser.add_argument(
        '--stream',
        help='Kinesis stream name (publishes events if provided)'
    )
    
    parser.add_argument(
        '--s3-bucket',
        help='S3 bucket name (uploads events as CSV if provided)'
    )
    
    parser.add_argument(
        '--s3-key',
        default='raw/sales.csv',
        help='S3 object key for CSV (default: raw/sales.csv)'
    )
    
    parser.add_argument(
        '--file',
        help='Local file to save events (JSON lines format)'
    )
    
    parser.add_argument(
        '--anomalies',
        type=int,
        default=0,
        help='Number of anomalous events to generate'
    )
    
    parser.add_argument(
        '--output',
        choices=['kinesis', 's3', 'file'],
        default='file',
        help='Output destination'
    )
    
    args = parser.parse_args()
    
    # Generate events
    print(f"Generating {args.count} sales events...")
    events = generate_batch(args.count)
    
    # Add anomalies if requested
    if args.anomalies > 0:
        print(f"Generating {args.anomalies} anomalous events...")
        anomalies = generate_anomalies(events, args.anomalies)
        events.extend(anomalies)
    
    # Output events
    if args.output == 'kinesis':
        if not args.stream:
            print("Error: --stream required for Kinesis output")
            exit(1)
        publish_to_kinesis(args.stream, events)
    
    elif args.output == 's3':
        if not args.s3_bucket:
            print("Error: --s3-bucket required for S3 output")
            exit(1)
        upload_to_s3(args.s3_bucket, args.s3_key, events)
    
    else:  # file
        filename = args.file or f"sales-events-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}.jsonl"
        save_to_file(filename, events)
    
    # Print sample
    print("\nSample events:")
    for event in events[:3]:
        print(json.dumps(event, indent=2))


if __name__ == '__main__':
    main()
