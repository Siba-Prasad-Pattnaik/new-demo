"""
External Data Integration Models
"""

import enum
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List

from sqlalchemy import (
    Column, Integer, String, DateTime, Boolean, Numeric, ForeignKey,
    Enum, Text, JSON, CheckConstraint, Index, Text, Interval
)
from sqlalchemy.orm import relationship, validates
from sqlalchemy.sql import func

from .base import BaseModel


class DataSource(str, enum.Enum):
    """External data sources integrated with the platform."""
    DMV = "dmv"                    # Department of Motor Vehicles
    CREDIT_BUREAU = "credit_bureau"  # Credit reporting agencies
    INSURANCE_DB = "insurance_db"    # Insurance industry databases
    CLAIMS_HISTORY = "claims_history"  # Previous claims databases
    FRAUD_DB = "fraud_db"          # Fraud detection databases
    VEHICLE_REGISTRY = "vehicle_registry"  # Vehicle registration databases
    GEOCODING = "geocoding"        # Geographic/location data services
    WEATHER = "weather"            # Historical weather data
    COURT_RECORDS = "court_records"  # Court and legal records
    CUSTOM = "custom"              # Custom/third-party integrations


class DataRefreshFrequency(str, enum.Enum):
    """Frequency of data refresh/update."""
    REALTIME = "realtime"        # Real-time or near real-time
    DAILY = "daily"              # Updated once per day
    WEEKLY = "weekly"            # Updated once per week
    MONTHLY = "monthly"          # Updated once per month
    ON_DEMAND = "on_demand"      # Only when explicitly requested
    STATIC = "static"            # Static data, never refreshed


class ExternalDataSnapshot(BaseModel):
    """
    Snapshot of external data retrieved for a specific case or evidence.
    
    Maps to `external_data_snapshots` table.
    """
    __tablename__ = "external_data_snapshots"
    
    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Core identification
    external_reference_id = Column(
        String(100),
        nullable=False,
        unique=True,
        index=True,
        comment="External system's reference ID for this data"
    )
    data_source = Column(
        Enum(DataSource),
        nullable=False,
        index=True,
        comment="Source system where data was retrieved from"
    )
    
    # Data content and metadata
    raw_data = Column(
        JSON,
        nullable=False,
        comment="Raw JSON data as returned from the external source"
    )
    normalized_data = Column(
        JSON,
        nullable=True,
        comment="Normalized/standardized version of the raw data"
    )
    data_schema_version = Column(
        String(20),
        nullable=False,
        default="1.0",
        comment="Schema version for data normalization"
    )
    
    # Caching and refresh fields
    cache_ttl_seconds = Column(
        Integer,
        nullable=False,
        default=86400,  # 24 hours default
        comment="Time-to-live for cached data in seconds"
    )
    is_cached = Column(
        Boolean,
        default=True,
        nullable=False,
        index=True,
        comment="Indicates if this data is currently cached"
    )
    cache_expires_at = Column(
        DateTime,
        nullable=True,
        index=True,
        comment="Timestamp when cached data expires"
    )
    refresh_frequency = Column(
        Enum(DataRefreshFrequency),
        nullable=False,
        default=DataRefreshFrequency.DAILY,
        comment="Recommended refresh frequency"
    )
    last_refresh_attempt = Column(
        DateTime,
        nullable=True,
        comment="Last attempt to refresh this data"
    )
    last_refresh_success = Column(
        DateTime,
        nullable=True,
        comment="Last successful refresh of this data"
    )
    refresh_error_count = Column(
        Integer,
        default=0,
        nullable=False,
        comment="Number of consecutive refresh failures"
    )
    
    # Quality and reliability indicators
    data_quality_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Quality assessment score (0-100)"
    )
    data_freshness_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Freshness/timeliness score (0-100)"
    )
    completeness_percentage = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Percentage of expected fields populated (0-100)"
    )
    
    # Reference to evidence/case
    evidence_id = Column(
        Integer,
        ForeignKey("evidence_records.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="Related evidence record"
    )
    work_queue_item_id = Column(
        Integer,
        ForeignKey("work_queue_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Related work queue item"
    )
    
    # Request/response metadata
    request_parameters = Column(
        JSON,
        nullable=True,
        comment="Parameters used to request this data"
    )
    response_metadata = Column(
        JSON,
        nullable=True,
        comment="HTTP headers, status codes, timing from source"
    )
    retrieval_duration_ms = Column(
        Integer,
        nullable=True,
        comment="Time taken to retrieve data (milliseconds)"
    )
    
    # Audit fields
    retrieved_by_system = Column(
        String(100),
        nullable=False,
        default="automation_system",
        comment="System/service that retrieved this data"
    )
    retrieval_cost_credits = Column(
        Numeric(10, 4),
        nullable=True,
        comment="Cost in credits/units for retrieving this data"
    )
    
    # Relationships
    evidence_record = relationship(
        "EvidenceRecord",
        back_populates="external_data_snapshots"
    )
    work_queue_item = relationship(
        "WorkQueueItem",
        back_populates="external_data_snapshots"
    )
    risk_assessments = relationship(
        "RiskScore",
        back_populates="external_data_snapshot",
        cascade="all, delete-orphan"
    )
    
    # Timestamps
    created_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        index=True
    )
    
    # Table-level constraints
    __table_args__ = (
        # Cache TTL must be positive
        CheckConstraint(
            "cache_ttl_seconds > 0",
            name="ck_cache_ttl_positive"
        ),
        # Data quality scores must be 0-100
        CheckConstraint(
            "data_quality_score IS NULL OR (data_quality_score >= 0 AND data_quality_score <= 100)",
            name="ck_data_quality_score_range"
        ),
        CheckConstraint(
            "data_freshness_score IS NULL OR (data_freshness_score >= 0 AND data_freshness_score <= 100)",
            name="ck_data_freshness_score_range"
        ),
        CheckConstraint(
            "completeness_percentage IS NULL OR (completeness_percentage >= 0 AND completeness_percentage <= 100)",
            name="ck_completeness_percentage_range"
        ),
        # Refresh error count must be non-negative
        CheckConstraint(
            "refresh_error_count >= 0",
            name="ck_refresh_error_count_non_negative"
        ),
        # Index for cache management
        Index("idx_cache_expiry", "cache_expires_at", "is_cached"),
        Index("idx_data_source_refresh", "data_source", "last_refresh_success"),
        Index("idx_external_ref", "external_reference_id", "data_source"),
    )
    
    @validates("cache_ttl_seconds")
    def validate_cache_ttl_seconds(self, key, value):
        """Validate cache TTL is positive."""
        if value is not None:
            if value <= 0:
                raise ValueError("Cache TTL must be positive number of seconds")
        return value
    
    @property
    def is_expired(self) -> bool:
        """Check if cached data has expired."""
        if not self.is_cached or not self.cache_expires_at:
            return False
        return datetime.utcnow() > self.cache_expires_at
    
    @property
    def requires_refresh(self) -> bool:
        """
        Determine if data requires refresh based on cache TTL and frequency.
        """
        if self.is_expired:
            return True
        
        if not self.last_refresh_success:
            return True
        
        # Check based on refresh frequency
        now = datetime.utcnow()
        if self.refresh_frequency == DataRefreshFrequency.DAILY:
            return (now - self.last_refresh_success) > timedelta(days=1)
        elif self.refresh_frequency == DataRefreshFrequency.WEEKLY:
            return (now - self.last_refresh_success) > timedelta(weeks=1)
        elif self.refresh_frequency == DataRefreshFrequency.MONTHLY:
            return (now - self.last_refresh_success) > timedelta(days=30)
        
        return False
    
    def update_cache_expiry(self):
        """Update cache expiry timestamp based on TTL."""
        if self.is_cached and self.cache_ttl_seconds:
            self.cache_expires_at = datetime.utcnow() + timedelta(seconds=self.cache_ttl_seconds)


class ExternalDataSourceConfig(BaseModel):
    """
    Configuration and credentials for external data sources.
    
    Maps to `external_data_source_configs` table.
    """
    __tablename__ = "external_data_source_configs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    data_source = Column(
        Enum(DataSource),
        nullable=False,
        unique=True,
        index=True,
        comment="External data source"
    )
    api_endpoint = Column(
        String(500),
        nullable=False,
        comment="API endpoint URL"
    )
    api_key_encrypted = Column(
        String(500),
        nullable=True,
        comment="Encrypted API key/credentials"
    )
    auth_method = Column(
        String(50),
        nullable=False,
        default="api_key",
        comment="Authentication method (api_key/oauth/token)"
    )
    
    # Rate limiting and throttling
    requests_per_minute = Column(
        Integer,
        nullable=True,
        comment="Maximum requests per minute"
    )
    request_timeout_seconds = Column(
        Integer,
        nullable=False,
        default=30,
        comment="Request timeout in seconds"
    )
    retry_attempts = Column(
        Integer,
        nullable=False,
        default=3,
        comment="Number of retry attempts on failure"
    )
    retry_delay_base_seconds = Column(
        Integer,
        nullable=False,
        default=1,
        comment="Base delay for exponential backoff"
    )
    
    # Cost and billing
    cost_per_request = Column(
        Numeric(10, 4),
        nullable=True,
        comment="Cost per API request"
    )
    monthly_cost_limit = Column(
        Numeric(12, 2),
        nullable=True,
        comment="Monthly spending limit"
    )
    
    # Operational settings
    is_enabled = Column(
        Boolean,
        default=True,
        nullable=False,
        index=True,
        comment="Whether this data source is enabled"
    )
    default_cache_ttl_seconds = Column(
        Integer,
        nullable=False,
        default=86400,
        comment="Default cache TTL for data from this source"
    )
    data_schema_version = Column(
        String(20),
        nullable=False,
        default="1.0",
        comment="Current schema version for this source"
    )
    
    # Audit fields
    last_connection_test = Column(
        DateTime,
        nullable=True,
        comment="Last successful connection test"
    )
    connection_error_count = Column(
        Integer,
        default=0,
        nullable=False,
        comment="Consecutive connection failures"
    )
    last_updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )
    
    # Relationships
    updated_by_user = relationship("User", foreign_keys=[last_updated_by_user_id])
    
    __table_args__ = (
        CheckConstraint(
            "requests_per_minute IS NULL OR requests_per_minute > 0",
            name="ck_requests_per_minute_positive"
        ),
        CheckConstraint(
            "request_timeout_seconds > 0",
            name="ck_request_timeout_positive"
        ),
        CheckConstraint(
            "retry_attempts >= 0",
            name="ck_retry_attempts_non_negative"
        ),
        CheckConstraint(
            "retry_delay_base_seconds > 0",
            name="ck_retry_delay_positive"
        ),
        CheckConstraint(
            "cost_per_request IS NULL OR cost_per_request >= 0",
            name="ck_cost_per_request_non_negative"
        ),
        CheckConstraint(
            "monthly_cost_limit IS NULL OR monthly_cost_limit >= 0",
            name="ck_monthly_cost_limit_non_negative"
        ),
        CheckConstraint(
            "default_cache_ttl_seconds > 0",
            name="ck_default_cache_ttl_positive"
        ),
        CheckConstraint(
            "connection_error_count >= 0",
            name="ck_connection_error_count_non_negative"
        ),
    )


class ExternalDataUsageLog(BaseModel):
    """
    Log of external data API usage for auditing and cost tracking.
    
    Maps to `external_data_usage_logs` table.
    """
    __tablename__ = "external_data_usage_logs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    data_source_config_id = Column(
        Integer,
        ForeignKey("external_data_source_configs.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    external_data_snapshot_id = Column(
        Integer,
        ForeignKey("external_data_snapshots.id", ondelete="CASCADE"),
        nullable=True,
        index=True
    )
    
    # Request details
    request_method = Column(
        String(10),
        nullable=False,
        comment="HTTP method (GET/POST/PUT)"
    )
    request_endpoint = Column(
        String(500),
        nullable=False,
        comment="Full API endpoint called"
    )
    request_parameters = Column(
        JSON,
        nullable=True,
        comment="Request parameters/body"
    )
    
    # Response details
    response_status_code = Column(
        Integer,
        nullable=True,
        comment="HTTP status code"
    )
    response_size_bytes = Column(
        Integer,
        nullable=True,
        comment="Response size in bytes"
    )
    response_time_ms = Column(
        Integer,
        nullable=False,
        comment="Response time in milliseconds"
    )
    
    # Cost and credits
    cost_credits_used = Column(
        Numeric(10, 4),
        nullable=True,
        comment="Credits/cost units consumed"
    )
    monthly_cost_accumulated = Column(
        Numeric(12, 2),
        nullable=True,
        comment="Accumulated monthly cost"
    )
    
    # Error tracking
    error_message = Column(
        Text,
        nullable=True,
        comment="Error message if request failed"
    )
    error_type = Column(
        String(100),
        nullable=True,
        comment="Type/category of error"
    )
    was_successful = Column(
        Boolean,
        nullable=False,
        default=True,
        index=True,
        comment="Whether request was successful"
    )
    
    # Request context
    requested_by_system = Column(
        String(100),
        nullable=False,
        default="automation_system",
        comment="System that made the request"
    )
    evidence_id = Column(
        Integer,
        ForeignKey("evidence_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    work_queue_item_id = Column(
        Integer,
        ForeignKey("work_queue_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    
    # Timestamps
    request_timestamp = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True
    )
    
    # Relationships
    data_source_config = relationship(
        "ExternalDataSourceConfig",
        back_populates="usage_logs"
    )
    external_data_snapshot = relationship(
        "ExternalDataSnapshot",
        back_populates="usage_logs"
    )
    evidence_record = relationship(
        "EvidenceRecord",
        back_populates="external_data_usage_logs"
    )
    work_queue_item = relationship(
        "WorkQueueItem",
        back_populates="external_data_usage_logs"
    )
    
    __table_args__ = (
        CheckConstraint(
            "response_time_ms >= 0",
            name="ck_response_time_non_negative"
        ),
        CheckConstraint(
            "response_size_bytes IS NULL OR response_size_bytes >= 0",
            name="ck_response_size_non_negative"
        ),
        CheckConstraint(
            "cost_credits_used IS NULL OR cost_credits_used >= 0",
            name="ck_cost_credits_non_negative"
        ),
        Index("idx_usage_timestamp_source", "request_timestamp", "data_source_config_id"),
        Index("idx_usage_success_evidence", "was_successful", "evidence_id"),
    )


# Add relationships back to other models
ExternalDataSourceConfig.usage_logs = relationship(
    "ExternalDataUsageLog",
    back_populates="data_source_config",
    cascade="all, delete-orphan"
)

ExternalDataSnapshot.usage_logs = relationship(
    "ExternalDataUsageLog",
    back_populates="external_data_snapshot",
    cascade="all, delete-orphan"
)