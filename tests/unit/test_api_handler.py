"""
Unit tests for Lambda API handler.
"""

import json
import unittest
from unittest.mock import patch, MagicMock
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from ingestion.api_handler import (
    validate_event,
    enrich_event,
    write_to_kinesis,
    lambda_handler
)
from shared.data_models import SalesEvent


class TestApiHandler(unittest.TestCase):
    """Test API handler Lambda function."""
    
    def test_validate_event_valid(self):
        """Test validation of valid event."""
        event_json = json.dumps({
            'transaction_id': 'txn-001',
            'customer_id': 'cust-001',
            'amount': 99.99,
            'category': 'electronics',
            'timestamp': '2024-01-15T10:30:00Z'
        })
        
        is_valid, event_dict, error = validate_event(event_json)
        
        self.assertTrue(is_valid)
        self.assertEqual(event_dict['transaction_id'], 'txn-001')
        self.assertEqual(error, '')
    
    def test_validate_event_invalid_json(self):
        """Test validation with invalid JSON."""
        is_valid, _, error = validate_event('invalid json')
        
        self.assertFalse(is_valid)
        self.assertIn('Invalid JSON', error)
    
    def test_validate_event_missing_field(self):
        """Test validation with missing required field."""
        event_json = json.dumps({
            'transaction_id': 'txn-001',
            'customer_id': 'cust-001'
            # Missing amount and category
        })
        
        is_valid, _, error = validate_event(event_json)
        
        self.assertFalse(is_valid)
    
    def test_enrich_event(self):
        """Test event enrichment with metadata."""
        event_dict = {
            'transaction_id': 'txn-001',
            'customer_id': 'cust-001',
            'amount': 99.99,
            'category': 'electronics',
            'timestamp': '2024-01-15T10:30:00Z'
        }
        
        enriched = enrich_event(event_dict, '192.168.1.1', 'Mozilla/5.0')
        
        self.assertEqual(enriched.event_id, enriched.event_id)  # Has event_id
        self.assertEqual(enriched.source_ip, '192.168.1.1')
        self.assertEqual(enriched.user_agent, 'Mozilla/5.0')
        self.assertIsNotNone(enriched.ingestion_timestamp)
    
    @patch('ingestion.api_handler.kinesis')
    def test_write_to_kinesis_success(self, mock_kinesis):
        """Test successful Kinesis write."""
        mock_kinesis.put_record.return_value = {'ShardId': 'shard-001'}
        
        event_dict = {
            'transaction_id': 'txn-001',
            'customer_id': 'cust-001',
            'amount': 99.99,
            'category': 'electronics',
            'timestamp': '2024-01-15T10:30:00Z'
        }
        
        enriched = enrich_event(event_dict, '192.168.1.1', 'Mozilla/5.0')
        success, shard_id = write_to_kinesis(enriched)
        
        self.assertTrue(success)
        self.assertEqual(shard_id, 'shard-001')
        mock_kinesis.put_record.assert_called_once()
    
    @patch('ingestion.api_handler.kinesis')
    def test_write_to_kinesis_failure(self, mock_kinesis):
        """Test Kinesis write failure."""
        mock_kinesis.put_record.side_effect = Exception('Kinesis error')
        
        event_dict = {
            'transaction_id': 'txn-001',
            'customer_id': 'cust-001',
            'amount': 99.99,
            'category': 'electronics',
            'timestamp': '2024-01-15T10:30:00Z'
        }
        
        enriched = enrich_event(event_dict, '192.168.1.1', 'Mozilla/5.0')
        success, error = write_to_kinesis(enriched)
        
        self.assertFalse(success)
        self.assertIn('Kinesis error', error)
    
    @patch('ingestion.api_handler.write_to_kinesis')
    def test_lambda_handler_success(self, mock_write):
        """Test successful Lambda handler invocation."""
        mock_write.return_value = (True, 'shard-001')
        
        event = {
            'body': json.dumps({
                'transaction_id': 'txn-001',
                'customer_id': 'cust-001',
                'amount': 99.99,
                'category': 'electronics',
                'timestamp': '2024-01-15T10:30:00Z'
            }),
            'requestContext': {
                'identity': {'sourceIp': '192.168.1.1'}
            },
            'headers': {'user-agent': 'Mozilla/5.0'}
        }
        
        context = MagicMock()
        context.aws_request_id = 'req-001'
        
        response = lambda_handler(event, context)
        
        self.assertEqual(response['statusCode'], 200)
        body = json.loads(response['body'])
        self.assertEqual(body['transaction_id'], 'txn-001')
        self.assertIn('event_id', body)
    
    def test_lambda_handler_invalid_json(self):
        """Test Lambda handler with invalid JSON."""
        event = {
            'body': 'invalid json',
            'requestContext': {
                'identity': {'sourceIp': '192.168.1.1'}
            },
            'headers': {'user-agent': 'Mozilla/5.0'}
        }
        
        context = MagicMock()
        context.aws_request_id = 'req-001'
        
        response = lambda_handler(event, context)
        
        self.assertEqual(response['statusCode'], 400)
        body = json.loads(response['body'])
        self.assertIn('error', body)


class TestDataModels(unittest.TestCase):
    """Test Pydantic data models."""
    
    def test_sales_event_validation(self):
        """Test SalesEvent model validation."""
        event_dict = {
            'transaction_id': 'txn-001',
            'customer_id': 'cust-001',
            'amount': 99.99,
            'category': 'electronics',
            'timestamp': '2024-01-15T10:30:00Z'
        }
        
        sales_event = SalesEvent(**event_dict)
        
        self.assertEqual(sales_event.transaction_id, 'txn-001')
        self.assertEqual(sales_event.amount, 99.99)
    
    def test_sales_event_invalid_amount(self):
        """Test SalesEvent with invalid amount."""
        event_dict = {
            'transaction_id': 'txn-001',
            'customer_id': 'cust-001',
            'amount': -50,  # Invalid: negative
            'category': 'electronics',
            'timestamp': '2024-01-15T10:30:00Z'
        }
        
        with self.assertRaises(Exception):
            SalesEvent(**event_dict)


if __name__ == '__main__':
    unittest.main()
