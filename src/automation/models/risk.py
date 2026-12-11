"""
Risk Assessment and Scoring Models
"""

import enum
from datetime import datetime
from decimal import Decimal
from typing import Optional, Dict, Any, List

from sqlalchemy import (
    Column, Integer, String, DateTime, Boolean, Numeric, ForeignKey,
    Enum, Text, JSON, CheckConstraint, Index, Text
)
from sqlalchemy.orm import relationship, validates
from sqlalchemy.sql import func

from .base import BaseModel


class RiskTier(str, enum.Enum):
    """Risk tier classification based on score ranges."""
    LOW = "low"           # 0-30
    MODERATE = "moderate" # 31-70
    HIGH = "high"         # 71-85
    CRITICAL = "critical" # 86-100


class RiskScore(BaseModel):
    """
    Risk assessment scoring for evidence records.
    
    Maps to `risk_scores` table.
    """
    __tablename__ = "risk_scores"
    
    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Foreign key to evidence record
    evidence_id = Column(
        Integer, 
        ForeignKey("evidence_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Reference to the evidence record being risk-scored"
    )
    
    # Risk scoring fields
    risk_score = Column(
        Numeric(5, 2),
        nullable=False,
        comment="Overall risk score from 0.00 to 100.00"
    )
    risk_tier = Column(
        Enum(RiskTier),
        nullable=False,
        index=True,
        comment="Risk tier classification (low/moderate/high/critical)"
    )
    auto_approved = Column(
        Boolean,
        default=False,
        nullable=False,
        index=True,
        comment="Indicates if the case was automatically approved based on risk score"
    )
    
    # Component scores
    driver_risk_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Risk score from driver history (0-100)"
    )
    claim_history_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Risk score from claims history (0-100)"
    )
    vehicle_data_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Risk score from vehicle data (0-100)"
    )
    credit_score_risk = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Risk score from credit data (0-100)"
    )
    location_risk_score = Column(
        Numeric(5, 2),
        nullable=True,
        comment="Risk score from location/geographic data (0-100)"
    )
    
    # Risk factors and flags
    risk_factors = Column(
        JSON,
        nullable=True,
        default=list,
        comment="List of identified risk factors with descriptions"
    )
    high_risk_flags = Column(
        JSON,
        nullable=True,
        default=list,
        comment="High-risk flags that require special attention"
    )
    
    # External data references
    external_data_snapshot_id = Column(
        Integer,
        ForeignKey("external_data_snapshots.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Snapshot of external data used in risk assessment"
    )
    
    # Assessment metadata
    assessment_method = Column(
        String(100),
        nullable=False,
        default="automated",
        comment="Method used for assessment (automated/manual/hybrid)"
    )
    assessed_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="User who performed manual assessment, if applicable"
    )
    assessment_reason = Column(
        Text,
        nullable=True,
        comment="Reason or notes for the risk assessment"
    )
    assessment_date = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True,
        comment="Timestamp when risk assessment was performed"
    )
    
    # Referral and review fields
    requires_underwriter_review = Column(
        Boolean,
        default=False,
        nullable=False,
        index=True,
        comment="Flag indicating if case requires underwriter review"
    )
    referral_created_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when underwriter referral was created"
    )
    referral_completed_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when underwriter referral was completed"
    )
    
    # Relationships
    evidence_record = relationship(
        "EvidenceRecord",
        back_populates="risk_assessments"
    )
    external_data_snapshot = relationship(
        "ExternalDataSnapshot",
        back_populates="risk_assessments"
    )
    assessed_by_user = relationship(
        "User",
        foreign_keys=[assessed_by_user_id],
        backref="risk_assessments_performed"
    )
    referral_reviews = relationship(
        "UnderwriterReview",
        back_populates="risk_score",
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
        # Risk score must be between 0 and 100
        CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100",
            name="ck_risk_score_range"
        ),
        # Risk score must be between 0 and 100
        CheckConstraint(
            "driver_risk_score IS NULL OR (driver_risk_score >= 0 AND driver_risk_score <= 100)",
            name="ck_driver_risk_score_range"
        ),
        CheckConstraint(
            "claim_history_score IS NULL OR (claim_history_score >= 0 AND claim_history_score <= 100)",
            name="ck_claim_history_score_range"
        ),
        CheckConstraint(
            "vehicle_data_score IS NULL OR (vehicle_data_score >= 0 AND vehicle_data_score <= 100)",
            name="ck_vehicle_data_score_range"
        ),
        CheckConstraint(
            "credit_score_risk IS NULL OR (credit_score_risk >= 0 AND credit_score_risk <= 100)",
            name="ck_credit_score_risk_range"
        ),
        CheckConstraint(
            "location_risk_score IS NULL OR (location_risk_score >= 0 AND location_risk_score <= 100)",
            name="ck_location_risk_score_range"
        ),
        # Risk tier must be consistent with score range (enforced at application level)
        Index("idx_risk_score_evidence", "evidence_id", "assessment_date"),
        Index("idx_risk_tier_score", "risk_tier", "risk_score"),
    )
    
    @validates("risk_score")
    def validate_risk_score(self, key, value):
        """Validate risk score is within 0-100 range."""
        if value is not None:
            if not (0 <= float(value) <= 100):
                raise ValueError("Risk score must be between 0 and 100")
        return value
    
    @property
    def is_high_risk(self) -> bool:
        """Check if risk score indicates high or critical risk."""
        return self.risk_tier in [RiskTier.HIGH, RiskTier.CRITICAL]
    
    @property
    def is_auto_approvable(self) -> bool:
        """
        Determine if case can be auto-approved based on risk score.
        
        Business rule: Low and moderate risk tiers with score <= 70
        and no high-risk flags can be auto-approved.
        """
        if self.risk_tier not in [RiskTier.LOW, RiskTier.MODERATE]:
            return False
        
        if float(self.risk_score) > 70:
            return False
        
        if self.high_risk_flags and len(self.high_risk_flags) > 0:
            return False
            
        return True


class RiskFactor(BaseModel):
    """
    Standardized risk factors with weights and descriptions.
    
    Maps to `risk_factors` table.
    """
    __tablename__ = "risk_factors"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(50), nullable=False, unique=True, index=True)
    category = Column(String(100), nullable=False, index=True)
    description = Column(Text, nullable=False)
    default_weight = Column(Numeric(4, 2), nullable=False, default=1.0)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    __table_args__ = (
        CheckConstraint("default_weight >= 0 AND default_weight <= 5", 
                       name="ck_risk_factor_weight_range"),
    )


class UnderwriterReview(BaseModel):
    """
    Underwriter review records for high-risk cases.
    
    Maps to `underwriter_reviews` table.
    """
    __tablename__ = "underwriter_reviews"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    risk_score_id = Column(
        Integer,
        ForeignKey("risk_scores.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    underwriter_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    review_status = Column(
        String(50),
        nullable=False,
        default="pending",
        index=True,
        comment="pending/in_progress/completed/cancelled"
    )
    decision = Column(
        String(50),
        nullable=True,
        index=True,
        comment="approved/denied/escalated/referred"
    )
    decision_reason = Column(Text, nullable=True)
    review_notes = Column(Text, nullable=True)
    
    # Review timeframe
    assigned_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    
    # SLA tracking
    sla_deadline = Column(DateTime, nullable=True)
    sla_breached = Column(Boolean, default=False, nullable=False)
    
    # Relationships
    risk_score = relationship("RiskScore", back_populates="referral_reviews")
    underwriter = relationship("User", foreign_keys=[underwriter_user_id])
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )
    
    __table_args__ = (
        Index("idx_review_status_assigned", "review_status", "assigned_at"),
    )
    
    @property
    def is_overdue(self) -> bool:
        """Check if review is past SLA deadline."""
        if not self.sla_deadline:
            return False
        return datetime.utcnow() > self.sla_deadline and self.review_status == "pending"


class RiskAssessmentRule(BaseModel):
    """
    Configurable rules for automated risk assessment.
    
    Maps to `risk_assessment_rules` table.
    """
    __tablename__ = "risk_assessment_rules"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    rule_name = Column(String(200), nullable=False, unique=True, index=True)
    rule_description = Column(Text, nullable=False)
    rule_expression = Column(Text, nullable=False, comment="JSON or SQL-like rule expression")
    rule_type = Column(String(50), nullable=False, index=True, comment="score_calculation/flagging/decision")
    risk_factor_code = Column(
        String(50),
        ForeignKey("risk_factors.code", ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    weight = Column(Numeric(4, 2), nullable=True)
    threshold = Column(Numeric(5, 2), nullable=True)
    
    # Activation and ordering
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    execution_order = Column(Integer, nullable=False, default=0)
    
    # Audit fields
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )
    
    # Relationships
    risk_factor = relationship("RiskFactor", foreign_keys=[risk_factor_code])
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    
    __table_args__ = (
        CheckConstraint("weight IS NULL OR (weight >= 0 AND weight <= 5)", 
                       name="ck_rule_weight_range"),
        CheckConstraint("threshold IS NULL OR (threshold >= 0 AND threshold <= 100)", 
                       name="ck_rule_threshold_range"),
        Index("idx_rule_active_order", "is_active", "execution_order"),
    )