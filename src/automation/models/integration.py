"""
Integration models for Dsuite Vibe Flows Automation Module.

This module contains ORM models for integration endpoints and external system connections.
"""

from sqlalchemy import Column, String, Integer, JSON, DateTime, ForeignKey, Text, Boolean
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
import uuid

from .base import BaseModel


class IntegrationEndpoint(BaseModel):
    """
    Integration endpoint configuration for connecting to external systems.
    
    Stores configuration for API endpoints, webhooks, and other integration points
    including authentication details, timeout settings, and retry policies.
    """
    __tablename__ = "integration_endpoints"

    # Primary key inherited from BaseModel
    id: str = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    
    # Integration endpoint details
    name: str = Column(String(255), nullable=False, comment="Display name of the integration endpoint")
    endpoint_type: str = Column(String(50), nullable=False, comment="Type of endpoint (api, webhook, websocket, etc.)")
    base_url: str = Column(String(500), nullable=False, comment="Base URL or endpoint for the integration")
    path: str = Column(String(500), comment="Additional path appended to base_url")
    
    # HTTP method and configuration
    http_method: str = Column(String(10), default="POST", comment="HTTP method (GET, POST, PUT, DELETE, etc.)")
    content_type: str = Column(String(100), default="application/json", comment="Content-Type header")
    
    # Timeout and retry configuration
    timeout_seconds: int = Column(Integer, default=30, comment="Timeout in seconds for endpoint requests")
    retry_attempts: int = Column(Integer, default=3, comment="Number of retry attempts on failure")
    retry_delay_ms: int = Column(Integer, default=1000, comment="Delay between retries in milliseconds")
    
    # Authentication configuration
    authentication_config: dict = Column(JSON, nullable=False, default=dict, 
                                         comment="Authentication configuration (API keys, OAuth, etc.)")
    
    # Headers and query parameters
    headers: dict = Column(JSON, default=dict, comment="Additional HTTP headers")
    query_params: dict = Column(JSON, default=dict, comment="Query parameters")
    
    # Request/response configuration
    request_template: dict = Column(JSON, default=dict, comment="Request body template")
    response_mapping: dict = Column(JSON, default=dict, comment="Response field mapping configuration")
    
    # Status and metadata
    is_active: bool = Column(Boolean, default=True, comment="Whether the endpoint is active")
    last_test_status: str = Column(String(50), comment="Status of last connection test")
    last_test_at: DateTime = Column(DateTime(timezone=True), comment="Timestamp of last connection test")
    
    # Relationships
    process_id: str = Column(String(36), ForeignKey("processes.id", ondelete="CASCADE"), 
                             nullable=True, comment="Associated process (if any)")
    created_by_id: str = Column(String(36), ForeignKey("users.id"), nullable=False, comment="User who created this endpoint")
    
    # Audit fields inherited from BaseModel
    created_at: DateTime = Column(DateTime(timezone=True), nullable=False)
    updated_at: DateTime = Column(DateTime(timezone=True), nullable=False)
    
    # Relationships
    # process = relationship("Process", back_populates="integration_endpoints")
    # created_by = relationship("User")
    
    def __repr__(self) -> str:
        return f"<IntegrationEndpoint(id='{self.id}', name='{self.name}', endpoint_type='{self.endpoint_type}', is_active={self.is_active})>"


class IntegrationLog(BaseModel):
    """
    Log of integration endpoint calls and responses.
    
    Records each call to external integration endpoints for auditing,
    debugging, and performance monitoring purposes.
    """
    __tablename__ = "integration_logs"

    # Primary key
    id: str = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    
    # Foreign keys
    endpoint_id: str = Column(String(36), ForeignKey("integration_endpoints.id", ondelete="CASCADE"), 
                              nullable=False, comment="Integration endpoint used")
    process_id: str = Column(String(36), ForeignKey("processes.id", ondelete="CASCADE"), 
                             nullable=True, comment="Associated process (if any)")
    work_queue_item_id: str = Column(String(36), ForeignKey("work_queue_items.id", ondelete="CASCADE"), 
                                     nullable=True, comment="Associated work queue item (if any)")
    
    # Request details
    request_method: str = Column(String(10), nullable=False, comment="HTTP method used")
    request_url: str = Column(String(1000), nullable=False, comment="Full URL requested")
    request_headers: dict = Column(JSON, default=dict, comment="Request headers sent")
    request_body: dict = Column(JSON, default=dict, comment="Request body sent")
    
    # Response details
    response_status_code: int = Column(Integer, comment="HTTP status code received")
    response_headers: dict = Column(JSON, default=dict, comment="Response headers received")
    response_body: dict = Column(JSON, default=dict, comment="Response body received")
    
    # Timing and performance
    request_started_at: DateTime = Column(DateTime(timezone=True), nullable=False, comment="When request started")
    request_completed_at: DateTime = Column(DateTime(timezone=True), comment="When request completed")
    duration_ms: int = Column(Integer, comment="Request duration in milliseconds")
    
    # Status and error information
    status: str = Column(String(50), nullable=False, comment="Status (success, error, timeout, etc.)")
    error_message: str = Column(Text, comment="Error message if failed")
    error_type: str = Column(String(100), comment="Type of error if failed")
    
    # Metadata
    correlation_id: str = Column(String(100), comment="Correlation ID for tracking")
    retry_count: int = Column(Integer, default=0, comment="Number of retry attempts made")
    
    # Audit fields inherited from BaseModel
    created_at: DateTime = Column(DateTime(timezone=True), nullable=False)
    updated_at: DateTime = Column(DateTime(timezone=True), nullable=False)
    
    # Relationships
    # endpoint = relationship("IntegrationEndpoint", back_populates="logs")
    # process = relationship("Process")
    # work_queue_item = relationship("WorkQueueItem")
    
    def __repr__(self) -> str:
        return f"<IntegrationLog(id='{self.id}', endpoint_id='{self.endpoint_id}', status='{self.status}', status_code={self.response_status_code})>"


# Add any additional integration-related models here

__all__ = ["IntegrationEndpoint", "IntegrationLog"]