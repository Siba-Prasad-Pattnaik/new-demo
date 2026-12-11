"""
Metrics and Performance Tracking Models
"""

import enum
from datetime import datetime, date
from decimal import Decimal
from typing import Optional, Dict, Any, List

from sqlalchemy import (
    Column, Integer, String, DateTime, Boolean, Numeric, ForeignKey,
    Enum, Text, JSON, CheckConstraint, Index, Date, BigInteger
)
from sqlalchemy.orm import relationship, validates
from sqlalchemy.sql import func

from .base import BaseModel


class MetricType(str, enum.Enum):
    """Types of metrics tracked."""
    PROCESSING_TIME = "processing_time"
    QUALITY_SCORE = "quality_score"
    VOLUME = "volume" 
    THROUGHPUT = "throughput"
    ACCURACY = "accuracy"
    EFFICIENCY = "efficiency"
    COST = "cost"
    USER_SATISFACTION = "user_satisfaction"
    SYSTEM_PERFORMANCE = "system_performance"
    RISK_SCORE = "risk_score"


class MetricPeriod(str, enum.Enum):
    """Time periods for metric aggregation."""
    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"


class MetricsAggregation(BaseModel):
    """
    Daily aggregated metrics for performance tracking.
    
    Maps to `metrics_aggregations` table.
    """
    __tablename__ = "metrics_aggregations"
    
    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Date and period
    metric_date = Column(
        Date,
        nullable=False,
        index=True,
        comment="Date for which metrics are aggregated"
    )
    period = Column(
        Enum(MetricPeriod),
        nullable=False,
        default=MetricPeriod.DAILY,
        index=True,
        comment="Aggregation period"
    )
    
    # Volume metrics
    total_cases_received = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Total cases received"
    )
    total_cases_completed = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Total cases completed"
    )
    total_cases_pending = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Total cases pending"
    )
    total_cases_escalated = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Total cases escalated"
    )
    total_cases_rejected = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Total cases rejected"
    )
    
    # Timing metrics (in minutes)
    avg_processing_time = Column(
        Numeric(8, 2),
        nullable=True,
        comment="Average processing time per case"
    )
    median_processing_time = Column(
        Numeric(8, 2),
        nullable=True,
        comment="Median processing time per case"
    )
    p95_processing_time = Column(
        Numeric(8, 2),
        nullable=True,
        comment="95th percentile processing time"
    )
    max_processing_time = Column(
        Numeric(8, 2),
        nullable=True,
        comment="Maximum processing time"
    )
    
    # Quality metrics
    auto_approval_rate = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Percentage of cases auto-approved (0-1)"
    )
    manual_review_rate = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Percentage of cases requiring manual review (0-1)"
    )
    underwriting_referral_rate = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Percentage of cases referred to underwriting (0-1)"
    )
    accuracy_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Overall accuracy score (0-100)"
    )
    data_quality_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Data quality assessment score (0-100)"
    )
    
    # Efficiency metrics
    cases_per_analyst_hour = Column(
        Numeric(8, 2),
        nullable=True,
        comment="Cases processed per analyst hour"
    )
    system_utilization = Column(
        Numeric(5, 4),
        nullable=True,
        comment="System utilization percentage (0-1)"
    )
    resource_efficiency = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Resource efficiency score (0-1)"
    )
    
    # SLA compliance
    sla_compliance_rate = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Percentage of cases meeting SLA (0-1)"
    )
    sla_breach_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of SLA breaches"
    )
    avg_sla_margin = Column(
        Numeric(8, 2),
        nullable=True,
        comment="Average margin to SLA (positive = margin, negative = breach)"
    )
    
    # Risk metrics
    avg_risk_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Average risk score (0-100)"
    )
    high_risk_cases_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of high-risk cases"
    )
    critical_risk_cases_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of critical-risk cases"
    )
    
    # Cost metrics
    avg_cost_per_case = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Average cost per case"
    )
    external_data_cost = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Total external data cost"
    )
    processing_cost = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Total processing cost"
    )
    
    # User satisfaction
    user_satisfaction_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="User satisfaction score (0-100)"
    )
    complaint_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of complaints"
    )
    escalation_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of escalations"
    )
    
    # System performance
    system_availability = Column(
        Numeric(5, 4),
        nullable=True,
        comment="System availability percentage (0-1)"
    )
    avg_response_time_ms = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Average API response time in milliseconds"
    )
    error_rate = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Error rate (0-1)"
    )
    
    # Snapshot data
    snapshot_data = Column(
        JSON,
        nullable=True,
        comment="Raw snapshot of metric values"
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
        # Volume metrics must be non-negative
        CheckConstraint(
            "total_cases_received >= 0",
            name="ck_total_cases_received_non_negative"
        ),
        CheckConstraint(
            "total_cases_completed >= 0",
            name="ck_total_cases_completed_non_negative"
        ),
        CheckConstraint(
            "total_cases_pending >= 0",
            name="ck_total_cases_pending_non_negative"
        ),
        CheckConstraint(
            "total_cases_escalated >= 0",
            name="ck_total_cases_escalated_non_negative"
        ),
        CheckConstraint(
            "total_cases_rejected >= 0",
            name="ck_total_cases_rejected_non_negative"
        ),
        
        # Rates must be between 0 and 1
        CheckConstraint(
            "auto_approval_rate IS NULL OR (auto_approval_rate >= 0 AND auto_approval_rate <= 1)",
            name="ck_auto_approval_rate_range"
        ),
        CheckConstraint(
            "manual_review_rate IS NULL OR (manual_review_rate >= 0 AND manual_review_rate <= 1)",
            name="ck_manual_review_rate_range"
        ),
        CheckConstraint(
            "underwriting_referral_rate IS NULL OR (underwriting_referral_rate >= 0 AND underwriting_referral_rate <= 1)",
            name="ck_underwriting_referral_rate_range"
        ),
        CheckConstraint(
            "system_utilization IS NULL OR (system_utilization >= 0 AND system_utilization <= 1)",
            name="ck_system_utilization_range"
        ),
        CheckConstraint(
            "resource_efficiency IS NULL OR (resource_efficiency >= 0 AND resource_efficiency <= 1)",
            name="ck_resource_efficiency_range"
        ),
        CheckConstraint(
            "sla_compliance_rate IS NULL OR (sla_compliance_rate >= 0 AND sla_compliance_rate <= 1)",
            name="ck_sla_compliance_rate_range"
        ),
        CheckConstraint(
            "error_rate IS NULL OR (error_rate >= 0 AND error_rate <= 1)",
            name="ck_error_rate_range"
        ),
        CheckConstraint(
            "system_availability IS NULL OR (system_availability >= 0 AND system_availability <= 1)",
            name="ck_system_availability_range"
        ),
        
        # Scores must be between 0 and 100
        CheckConstraint(
            "accuracy_score IS NULL OR (accuracy_score >= 0 AND accuracy_score <= 100)",
            name="ck_accuracy_score_range"
        ),
        CheckConstraint(
            "data_quality_score IS NULL OR (data_quality_score >= 0 AND data_quality_score <= 100)",
            name="ck_data_quality_score_range"
        ),
        CheckConstraint(
            "avg_risk_score IS NULL OR (avg_risk_score >= 0 AND avg_risk_score <= 100)",
            name="ck_avg_risk_score_range"
        ),
        CheckConstraint(
            "user_satisfaction_score IS NULL OR (user_satisfaction_score >= 0 AND user_satisfaction_score <= 100)",
            name="ck_user_satisfaction_score_range"
        ),
        
        # Timing metrics must be non-negative
        CheckConstraint(
            "avg_processing_time IS NULL OR avg_processing_time >= 0",
            name="ck_avg_processing_time_non_negative"
        ),
        CheckConstraint(
            "median_processing_time IS NULL OR median_processing_time >= 0",
            name="ck_median_processing_time_non_negative"
        ),
        CheckConstraint(
            "p95_processing_time IS NULL OR p95_processing_time >= 0",
            name="ck_p95_processing_time_non_negative"
        ),
        CheckConstraint(
            "max_processing_time IS NULL OR max_processing_time >= 0",
            name="ck_max_processing_time_non_negative"
        ),
        CheckConstraint(
            "avg_response_time_ms IS NULL OR avg_response_time_ms >= 0",
            name="ck_avg_response_time_ms_non_negative"
        ),
        
        # Cost metrics must be non-negative
        CheckConstraint(
            "avg_cost_per_case IS NULL OR avg_cost_per_case >= 0",
            name="ck_avg_cost_per_case_non_negative"
        ),
        CheckConstraint(
            "external_data_cost IS NULL OR external_data_cost >= 0",
            name="ck_external_data_cost_non_negative"
        ),
        CheckConstraint(
            "processing_cost IS NULL OR processing_cost >= 0",
            name="ck_processing_cost_non_negative"
        ),
        
        # Counts must be non-negative
        CheckConstraint(
            "sla_breach_count >= 0",
            name="ck_sla_breach_count_non_negative"
        ),
        CheckConstraint(
            "high_risk_cases_count >= 0",
            name="ck_high_risk_cases_count_non_negative"
        ),
        CheckConstraint(
            "critical_risk_cases_count >= 0",
            name="ck_critical_risk_cases_count_non_negative"
        ),
        CheckConstraint(
            "complaint_count >= 0",
            name="ck_complaint_count_non_negative"
        ),
        CheckConstraint(
            "escalation_count >= 0",
            name="ck_escalation_count_non_negative"
        ),
        
        # Efficiency metrics must be positive
        CheckConstraint(
            "cases_per_analyst_hour IS NULL OR cases_per_analyst_hour > 0",
            name="ck_cases_per_analyst_hour_positive"
        ),
        
        UniqueConstraint("metric_date", "period", name="uq_metrics_date_period"),
        Index("idx_metrics_date_period", "metric_date", "period"),
        Index("idx_metrics_created", "created_at"),
    )
    
    @validates("auto_approval_rate")
    def validate_auto_approval_rate(self, key, value):
        """Validate auto approval rate is within 0-1 range."""
        if value is not None:
            if not (0 <= float(value) <= 1):
                raise ValueError("Auto approval rate must be between 0 and 1")
        return value
    
    @validates("accuracy_score")
    def validate_accuracy_score(self, key, value):
        """Validate accuracy score is within 0-100 range."""
        if value is not None:
            if not (0 <= float(value) <= 100):
                raise ValueError("Accuracy score must be between 0 and 100")
        return value
    
    @property
    def completion_rate(self) -> Optional[float]:
        """Calculate case completion rate."""
        if self.total_cases_received > 0:
            return float(self.total_cases_completed) / self.total_cases_received
        return None
    
    @property
    def escalation_rate(self) -> Optional[float]:
        """Calculate case escalation rate."""
        if self.total_cases_received > 0:
            return float(self.total_cases_escalated) / self.total_cases_received
        return None
    
    @property
    def rejection_rate(self) -> Optional[float]:
        """Calculate case rejection rate."""
        if self.total_cases_received > 0:
            return float(self.total_cases_rejected) / self.total_cases_received
        return None


class KPI(BaseModel):
    """
    Key Performance Indicators with targets and thresholds.
    
    Maps to `kpis` table.
    """
    __tablename__ = "kpis"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # KPI definition
    kpi_code = Column(
        String(100),
        nullable=False,
        unique=True,
        index=True,
        comment="Unique KPI code identifier"
    )
    kpi_name = Column(
        String(200),
        nullable=False,
        comment="Human-readable KPI name"
    )
    kpi_description = Column(
        Text,
        nullable=False,
        comment="Detailed KPI description"
    )
    metric_type = Column(
        Enum(MetricType),
        nullable=False,
        index=True,
        comment="Type of metric used for this KPI"
    )
    calculation_formula = Column(
        Text,
        nullable=True,
        comment="Formula for calculating KPI value"
    )
    unit_of_measure = Column(
        String(50),
        nullable=False,
        default="percentage",
        comment="Unit of measurement"
    )
    
    # Targets and thresholds
    target_value = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Target value for this KPI"
    )
    minimum_acceptable_value = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Minimum acceptable value"
    )
    warning_threshold = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Warning threshold value"
    )
    critical_threshold = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Critical threshold value"
    )
    
    # Weight and importance
    weight = Column(
        Numeric(5, 2),
        nullable=False,
        default=1.0,
        comment="Weight in overall performance calculation"
    )
    is_critical = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether this is a critical KPI"
    )
    affects_sla = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether this KPI affects SLA compliance"
    )
    
    # Display and reporting
    decimal_places = Column(
        Integer,
        nullable=False,
        default=2,
        comment="Number of decimal places for display"
    )
    higher_is_better = Column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether higher values are better"
    )
    display_order = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Display order in reports"
    )
    
    # Activation
    is_active = Column(
        Boolean,
        default=True,
        nullable=False,
        index=True,
        comment="Whether this KPI is active"
    )
    valid_from = Column(
        Date,
        nullable=False,
        default=datetime.utcnow().date(),
        comment="Date from which KPI is valid"
    )
    valid_to = Column(
        Date,
        nullable=True,
        comment="Date until which KPI is valid"
    )
    
    # Relationships
    baseline_metrics = relationship(
        "KPIBaseline",
        back_populates="kpi",
        cascade="all, delete-orphan"
    )
    kpi_measurements = relationship(
        "KPIMeasurement",
        back_populates="kpi",
        cascade="all, delete-orphan"
    )
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )
    
    __table_args__ = (
        CheckConstraint(
            "weight > 0 AND weight <= 10",
            name="ck_kpi_weight_range"
        ),
        CheckConstraint(
            "decimal_places >= 0 AND decimal_places <= 6",
            name="ck_kpi_decimal_places_range"
        ),
        CheckConstraint(
            "display_order >= 0",
            name="ck_kpi_display_order_non_negative"
        ),
        Index("idx_kpi_active_valid", "is_active", "valid_from", "valid_to"),
    )


class KPIBaseline(BaseModel):
    """
    Baseline values for KPIs by period.
    
    Maps to `kpi_baselines` table.
    """
    __tablename__ = "kpi_baselines"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    kpi_id = Column(
        Integer,
        ForeignKey("kpis.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    # Baseline period
    baseline_period = Column(
        Enum(MetricPeriod),
        nullable=False,
        index=True,
        comment="Period for baseline calculation"
    )
    baseline_start_date = Column(
        Date,
        nullable=False,
        comment="Start date for baseline period"
    )
    baseline_end_date = Column(
        Date,
        nullable=False,
        comment="End date for baseline period"
    )
    
    # Baseline values
    baseline_value = Column(
        Numeric(10, 2),
        nullable=False,
        comment="Baseline value"
    )
    standard_deviation = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Standard deviation of baseline"
    )
    sample_size = Column(
        Integer,
        nullable=True,
        comment="Sample size for baseline calculation"
    )
    
    # Calculation metadata
    calculation_method = Column(
        String(100),
        nullable=False,
        default="simple_average",
        comment="Method used to calculate baseline"
    )
    confidence_level = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Confidence level for baseline (0-1)"
    )
    
    # Relationships
    kpi = relationship("KPI", back_populates="baseline_metrics")
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )
    
    __table_args__ = (
        CheckConstraint(
            "sample_size IS NULL OR sample_size > 0",
            name="ck_baseline_sample_size_positive"
        ),
        CheckConstraint(
            "confidence_level IS NULL OR (confidence_level >= 0 AND confidence_level <= 1)",
            name="ck_baseline_confidence_level_range"
        ),
        UniqueConstraint("kpi_id", "baseline_period", name="uq_baseline_kpi_period"),
        Index("idx_baseline_period_dates", "baseline_period", "baseline_start_date", "baseline_end_date"),
    )


class KPIMeasurement(BaseModel):
    """
    Actual measurements of KPIs over time.
    
    Maps to `kpi_measurements` table.
    """
    __tablename__ = "kpi_measurements"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    kpi_id = Column(
        Integer,
        ForeignKey("kpis.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    # Measurement period
    measurement_date = Column(
        Date,
        nullable=False,
        index=True,
        comment="Date of measurement"
    )
    measurement_period = Column(
        Enum(MetricPeriod),
        nullable=False,
        index=True,
        comment="Period of measurement"
    )
    
    # Measurement values
    actual_value = Column(
        Numeric(10, 2),
        nullable=False,
        comment="Actual measured value"
    )
    variance_from_target = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Variance from target value"
    )
    variance_from_baseline = Column(
        Numeric(10, 2),
        nullable=True,
        comment="Variance from baseline"
    )
    performance_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Performance score (0-100)"
    )
    
    # Status categorization
    status = Column(
        String(50),
        nullable=False,
        default="unknown",
        index=True,
        comment="Status (on_target/above_target/below_target/at_risk/critical)"
    )
    is_breached = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether KPI threshold is breached"
    )
    
    # Metadata
    data_source = Column(
        String(200),
        nullable=True,
        comment="Source of measurement data"
    )
    calculation_timestamp = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        comment="When measurement was calculated"
    )
    
    # Relationships
    kpi = relationship("KPI", back_populates="kpi_measurements")
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )
    
    __table_args__ = (
        CheckConstraint(
            "performance_score IS NULL OR (performance_score >= 0 AND performance_score <= 100)",
            name="ck_kpi_measurement_performance_score_range"
        ),
        UniqueConstraint("kpi_id", "measurement_date", "measurement_period", 
                        name="uq_measurement_kpi_date_period"),
        Index("idx_measurement_status_date", "status", "measurement_date"),
    )


# Import UniqueConstraint for the constraint definitions above
from sqlalchemy.schema import UniqueConstraint