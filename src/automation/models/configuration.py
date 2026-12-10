"""
Configuration models for Dsuite Vibe Flows automation module.
Includes ConfigurationStage, BindConfiguration, and TestResult models.
"""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from .base import BaseModel
from .process import ProcessVersion


class ConfigurationStage(BaseModel):
    """Configuration stage representing a step in the process configuration workflow."""
    __tablename__ = "configuration_stages"

    # Primary key as UUID inherited from BaseModel

    # Foreign keys
    process_version_id = Column(
        String(36),  # VARCHAR(36) for UUID
        ForeignKey("process_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        doc="Reference to the process version this stage belongs to"
    )

    # Stage metadata
    stage_type = Column(
        String(20),
        nullable=False,
        doc="Stage type: plan|bind|test|release"
    )
    stage_order = Column(
        Integer,
        nullable=False,
        doc="Order of the stage within the process configuration"
    )

    # Configuration data
    stage_configuration = Column(
        JSONB,  # Compatible with SQLite (JSON) and PostgreSQL (JSONB)
        nullable=True,
        doc="JSON configuration for the stage"
    )
    mapping_configuration = Column(
        JSONB,
        nullable=True,
        doc="JSON mapping configuration"
    )
    transformation_rules = Column(
        JSONB,
        nullable=True,
        doc="JSON transformation rules"
    )

    # Status and timestamps
    is_completed = Column(
        Boolean,
        default=False,
        nullable=False,
        doc="Whether this stage has been marked as completed"
    )
    completed_at = Column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp when stage was completed"
    )

    # Relationships
    process_version = relationship(
        "ProcessVersion",
        back_populates="configuration_stages",
        lazy="select"
    )
    bind_configurations = relationship(
        "BindConfiguration",
        back_populates="configuration_stage",
        lazy="select",
        cascade="all, delete-orphan"
    )
    test_results = relationship(
        "TestResult",
        back_populates="configuration_stage",
        lazy="select",
        cascade="all, delete-orphan"
    )

    # Constraints
    __table_args__ = (
        UniqueConstraint('process_version_id', 'stage_type', name='uq_process_version_stage_type'),
        UniqueConstraint('process_version_id', 'stage_order', name='uq_process_version_stage_order'),
    )

    def __repr__(self):
        return f"<ConfigurationStage(id={self.id!r}, stage_type={self.stage_type!r}, stage_order={self.stage_order!r})>"


class BindConfiguration(BaseModel):
    """Bind configuration for connecting processes to external systems."""
    __tablename__ = "bind_configurations"

    # Primary key as UUID inherited from BaseModel

    # Foreign keys
    configuration_stage_id = Column(
        String(36),  # VARCHAR(36) for UUID
        ForeignKey("configuration_stages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        doc="Reference to the configuration stage"
    )
    integration_endpoint_id = Column(
        String(36),  # VARCHAR(36) for UUID
        ForeignKey("integration_endpoints.id"),
        nullable=True,
        index=True,
        doc="Reference to an external integration endpoint"
    )

    # Bind configuration
    bind_type = Column(
        String(50),
        nullable=False,
        doc="Type of bind: data_mapping|api_call|webhook|event_trigger"
    )
    bind_configuration = Column(
        JSONB,
        nullable=True,
        doc="JSON configuration for the bind"
    )
    transformation_rules = Column(
        JSONB,
        nullable=True,
        doc="JSON transformation rules for this bind"
    )

    # Status and metadata
    is_active = Column(
        Boolean,
        default=True,
        nullable=False,
        doc="Whether this bind configuration is active"
    )
    last_executed_at = Column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp of last execution"
    )
    execution_count = Column(
        Integer,
        default=0,
        nullable=False,
        doc="Number of times this bind has been executed"
    )

    # Relationships
    configuration_stage = relationship(
        "ConfigurationStage",
        back_populates="bind_configurations",
        lazy="select"
    )
    integration_endpoint = relationship(
        "IntegrationEndpoint",
        lazy="select"
    )

    def __repr__(self):
        return f"<BindConfiguration(id={self.id!r}, bind_type={self.bind_type!r}, is_active={self.is_active})>"


class TestResult(BaseModel):
    """Test result for configuration stage validation."""
    __tablename__ = "test_results"

    # Primary key as UUID inherited from BaseModel

    # Foreign key
    configuration_stage_id = Column(
        String(36),  # VARCHAR(36) for UUID
        ForeignKey("configuration_stages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        doc="Reference to the configuration stage being tested"
    )

    # Test execution data
    test_run_timestamp = Column(
        DateTime(timezone=True),
        default=func.now(),
        nullable=False,
        doc="Timestamp when test was run"
    )
    test_input = Column(
        JSONB,
        nullable=True,
        doc="JSON input data used for the test"
    )
    test_output = Column(
        JSONB,
        nullable=True,
        doc="JSON output data from the test"
    )
    expected_output = Column(
        JSONB,
        nullable=True,
        doc="JSON expected output for validation"
    )
    passed = Column(
        Boolean,
        nullable=False,
        doc="Whether the test passed"
    )

    # Test metadata
    test_duration_ms = Column(
        Integer,
        nullable=True,
        doc="Test execution duration in milliseconds"
    )
    error_message = Column(
        Text,
        nullable=True,
        doc="Error message if test failed"
    )
    test_type = Column(
        String(50),
        nullable=False,
        default="manual",
        doc="Type of test: manual|automated|integration|performance"
    )

    # Relationships
    configuration_stage = relationship(
        "ConfigurationStage",
        back_populates="test_results",
        lazy="select"
    )

    def __repr__(self):
        return f"<TestResult(id={self.id!r}, passed={self.passed!r}, test_run_timestamp={self.test_run_timestamp!r})>"