"""
CloudWatch structured logging utility with Lambda Insights support.
Ensures consistent logging format across all Lambda functions.
"""

import json
import logging
import sys
from typing import Any, Optional
from datetime import datetime

# Configure structured logging
class StructuredLogger(logging.Logger):
    """Custom logger that outputs structured JSON for CloudWatch Logs Insights."""
    
    def __init__(self, name: str):
        super().__init__(name)
        self.setLevel(logging.INFO)
        
        # Remove default handlers
        self.handlers = []
        
        # Add JSON formatter to stdout
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter('%(message)s')
        handler.setFormatter(formatter)
        self.addHandler(handler)
    
    def _log_structured(self, level: str, message: str, **kwargs):
        """Log structured JSON with metadata."""
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': level,
            'logger': self.name,
            'message': message,
            **kwargs
        }
        
        # Log the structured entry
        record = logging.LogRecord(
            name=self.name,
            level=getattr(logging, level),
            pathname='',
            lineno=0,
            msg=json.dumps(log_entry),
            args=(),
            exc_info=None
        )
        self.handle(record)
    
    def info(self, message: str, **kwargs):
        """Log info level with optional metadata."""
        self._log_structured('INFO', message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        """Log warning level with optional metadata."""
        self._log_structured('WARNING', message, **kwargs)
    
    def error(self, message: str, exc_info: bool = False, **kwargs):
        """Log error level with optional exception info."""
        if exc_info:
            import traceback
            kwargs['traceback'] = traceback.format_exc()
        self._log_structured('ERROR', message, **kwargs)
    
    def debug(self, message: str, **kwargs):
        """Log debug level with optional metadata."""
        self._log_structured('DEBUG', message, **kwargs)


def get_logger(name: str) -> StructuredLogger:
    """
    Get a structured logger instance.
    
    Args:
        name: Logger name (typically __name__)
        
    Returns:
        Configured StructuredLogger instance
    """
    logging.setLoggerClass(StructuredLogger)
    return logging.getLogger(name)


def log_event(logger: StructuredLogger, event: Any, context: Optional[Any] = None):
    """
    Log incoming Lambda event with context information.
    
    Args:
        logger: Logger instance
        event: Lambda event
        context: Lambda context
    """
    event_dict = {
        'event_type': event.get('source', 'unknown'),
        'request_id': context.aws_request_id if context else 'unknown'
    }
    logger.info('Lambda invoked', **event_dict)


def log_error(logger: StructuredLogger, error: Exception, context: Optional[Any] = None):
    """
    Log error with context information.
    
    Args:
        logger: Logger instance
        error: Exception instance
        context: Lambda context
    """
    logger.error(
        f'{error.__class__.__name__}: {str(error)}',
        exc_info=True,
        request_id=context.aws_request_id if context else 'unknown'
    )
