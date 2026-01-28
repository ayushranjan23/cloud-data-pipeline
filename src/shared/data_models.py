"""
Shared data models for type safety and validation using Pydantic.
Ensures data consistency across all Lambda functions.
"""

from pydantic import BaseModel, Field, validator, condecimal
from typing import Literal, Optional, Dict, Any
from datetime import datetime
from enum import Enum


class ProductCategory(str, Enum):
    """Valid e-commerce product categories."""
    ELECTRONICS = "electronics"
    CLOTHING = "clothing"
    HOME = "home"
    BEAUTY = "beauty"
    SPORTS = "sports"
    BOOKS = "books"
    FOOD = "food"
    OTHER = "other"


class Currency(str, Enum):
    """Supported currencies."""
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    JPY = "JPY"
    CAD = "CAD"
    AUD = "AUD"


class SalesEvent(BaseModel):
    """
    Incoming sales transaction from API or Kinesis.
    
    Validates:
    - Positive amounts
    - Future timestamp detection
    - Enum values
    """
    transaction_id: str = Field(..., min_length=1, max_length=50, description="Unique transaction ID")
    customer_id: str = Field(..., min_length=1, max_length=50, description="Customer identifier")
    product_id: str = Field(..., min_length=1, max_length=50, description="Product identifier")
    amount: condecimal(gt=0, max_digits=10, decimal_places=2) = Field(..., description="Transaction amount > 0")
    currency: Currency = Field(default=Currency.USD, description="Currency code")
    timestamp: datetime = Field(..., description="Transaction timestamp")
    category: ProductCategory = Field(..., description="Product category")
    source: Optional[str] = Field(default="api", description="Data source (api, mobile, web)")
    
    @validator('timestamp')
    def validate_timestamp(cls, v):
        """Ensure timestamp is not in the future."""
        if v > datetime.utcnow():
            raise ValueError('Timestamp cannot be in the future')
        # Ensure not older than 2 years
        if (datetime.utcnow() - v).days > 730:
            raise ValueError('Timestamp older than 2 years')
        return v

    @validator('amount', pre=True)
    def validate_amount(cls, v):
        """Ensure amount is positive and reasonable."""
        try:
            amount = float(v)
            if amount <= 0:
                raise ValueError('Amount must be greater than 0')
            if amount > 1_000_000:
                raise ValueError('Amount exceeds maximum (1 million)')
            return amount
        except (TypeError, ValueError) as e:
            raise ValueError(f'Invalid amount: {e}')

    class Config:
        json_schema_extra = {
            "example": {
                "transaction_id": "TXN_20240115_00001",
                "customer_id": "CUST_12345",
                "product_id": "PROD_67890",
                "amount": 149.99,
                "currency": "USD",
                "timestamp": "2024-01-15T10:30:45Z",
                "category": "electronics",
                "source": "api"
            }
        }


class EnrichedSalesEvent(SalesEvent):
    """
    Sales event enriched with metadata by ingestion Lambda.
    Adds tracking and source information.
    """
    event_id: str = Field(..., description="Generated event ID for deduplication")
    ingestion_timestamp: datetime = Field(..., description="When event was ingested")
    source_ip: Optional[str] = Field(default=None, description="Source IP address")
    user_agent: Optional[str] = Field(default=None, description="Client user agent")


class ProcessedTransaction(BaseModel):
    """
    Transaction after ETL processing with calculated fields.
    Output from batch processor.
    """
    transaction_id: str
    customer_id: str
    product_id: str
    amount: float
    currency: str
    timestamp: datetime
    category: str
    source: str
    
    # Calculated fields
    amount_in_usd: float = Field(..., description="Normalized to USD")
    total_with_tax: float = Field(..., description="Amount including sales tax")
    tax_rate: float = Field(default=0.08, description="Applied tax rate")
    profit_margin: float = Field(..., description="Product profit margin %")
    customer_lifetime_value: Optional[float] = Field(default=None, description="CLV in USD")
    is_high_value: bool = Field(default=False, description="Amount > 250 USD")
    is_anomaly: bool = Field(default=False, description="Flagged as anomalous")
    anomaly_score: Optional[float] = Field(default=None, description="Anomaly confidence 0-1")
    
    # Partitioning fields
    year: int
    month: int
    day: int
    hour: int


class RealTimeAggregate(BaseModel):
    """
    Hourly or daily aggregate for dashboard updates.
    Stored in DynamoDB RealTimeAggregates table.
    """
    aggregate_type: str = Field(..., description="hourly_sales_by_category")
    timestamp: datetime = Field(..., description="Aggregation period")
    category: str = Field(..., description="Product category")
    
    # Aggregated metrics
    total_sales: float = Field(..., description="Sum of amounts in USD")
    transaction_count: int = Field(..., description="Number of transactions")
    average_transaction: float = Field(..., description="Average transaction amount")
    unique_customers: int = Field(..., description="Unique customer count")
    
    # Trend metrics
    growth_rate: float = Field(default=0.0, description="% change from previous period")
    top_product_id: Optional[str] = Field(default=None, description="Best-selling product")
    top_product_sales: Optional[float] = Field(default=None, description="Top product revenue")


class AnomalyFlag(BaseModel):
    """
    Result of anomaly detection with ML confidence score.
    Stored in DynamoDB AnomalyFlags table.
    """
    anomaly_id: str = Field(..., description="Unique anomaly ID")
    transaction_id: str = Field(..., description="Associated transaction")
    customer_id: str = Field(..., description="Customer identifier")
    timestamp: datetime = Field(..., description="When anomaly detected")
    
    # Anomaly details
    anomaly_type: Literal["fraud", "unusual_pattern", "data_quality"] = Field(...)
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="ML confidence 0-1")
    flags: list = Field(..., description="List of triggered rules")
    
    # Context
    transaction_amount: float
    customer_history_avg: float
    z_score: float = Field(..., description="Statistical z-score")
    
    # Action
    action_taken: Optional[str] = Field(default=None, description="Review, block, alert")
    review_status: Literal["pending", "approved", "rejected"] = Field(default="pending")


class APIResponse(BaseModel):
    """Standardized API response structure."""
    status_code: int
    message: str
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    request_id: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class LambdaContext(BaseModel):
    """AWS Lambda context information."""
    function_name: str
    function_version: str
    invoked_function_arn: str
    memory_limit_in_mb: int
    aws_request_id: str
    log_group_name: str
    log_stream_name: str


# Type aliases for convenience
EventDict = Dict[str, Any]
ProcessingResult = tuple[bool, Optional[ProcessedTransaction], Optional[str]]
