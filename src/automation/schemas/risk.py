"""
Risk Assessment Pydantic schemas for Dsuite Vibe Flows automation module.

Implements the API contract gaps for risk assessment, external data aggregation,
and underwriter referral operations.
"""
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime, date
from pydantic import BaseModel, Field, validator, conint, confloat
from .base import BaseSchema


class RiskFactor(BaseSchema):
    """Schema for an individual risk factor."""
    factor_type: Literal[
        "claims_history", 
        "driver_record", 
        "vehicle_data", 
        "credit_score", 
        "location_risk",
        "industry_risk",
        "compliance_history"
    ] = Field(..., description="Type of risk factor")
    score: float = Field(..., ge=0.0, le=100.0, description="Risk score for this factor (0-100)")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence in this factor's score")
    source: str = Field(..., description="Source system or data provider")
    retrieved_at: datetime = Field(..., description="When this data was retrieved")
    details: Optional[Dict[str, Any]] = Field(None, description="Detailed factor data")


class ExternalDataRequest(BaseSchema):
    """Schema for requesting external data for risk assessment."""
    data_types: List[Literal["claims", "drivers", "vehicles", "credit", "location"]] = Field(
        ..., min_items=1, description="Types of external data to retrieve"
    )
    priority: Literal["low", "medium", "high"] = Field(default="medium", description="Retrieval priority")
    timeout_seconds: int = Field(default=30, ge=5, le=300, description="Timeout for data retrieval")
    use_cache: bool = Field(default=True, description="Whether to use cached data when available")


class ExternalDataResult(BaseSchema):
    """Schema for external data retrieval results."""
    data_type: Literal["claims", "drivers", "vehicles", "credit", "location"] = Field(
        ..., description="Type of data retrieved"
    )
    success: bool = Field(..., description="Whether retrieval was successful")
    data: Optional[Dict[str, Any]] = Field(None, description="Retrieved data")
    error: Optional[str] = Field(None, description="Error message if retrieval failed")
    retrieved_at: datetime = Field(..., description="When data was retrieved")
    cache_hit: bool = Field(default=False, description="Whether data came from cache")


class RiskAssessmentRequest(BaseSchema):
    """Schema for requesting a risk assessment."""
    work_queue_item_id: str = Field(..., description="Work queue item ID to assess")
    include_external_data: bool = Field(default=True, description="Whether to retrieve external data")
    external_data_types: Optional[List[Literal["claims", "drivers", "vehicles", "credit", "location"]]] = Field(
        None, description="Specific external data types to retrieve"
    )
    assessor_user_id: Optional[str] = Field(None, description="User ID of the human assessor if manual review needed")


class RiskAssessmentScore(BaseSchema):
    """Schema for risk assessment scores."""
    overall_score: float = Field(..., ge=0.0, le=100.0, description="Overall risk score (0-100)")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence in the overall score")
    components: List[RiskFactor] = Field(..., description="Individual risk factor scores")
    assessment_method: Literal["automated", "manual_review", "hybrid"] = Field(
        ..., description="How the assessment was performed"
    )
    
    @validator("overall_score")
    def validate_risk_score_range(cls, v):
        """Validate risk_score is between 0 and 100."""
        if v < 0 or v > 100:
            raise ValueError("Risk score must be between 0 and 100")
        return v


class RiskAssessmentResult(BaseSchema):
    """Complete risk assessment result."""
    id: str = Field(..., description="Unique assessment ID")
    work_queue_item_id: str = Field(..., description="Work queue item ID assessed")
    assessment_time: datetime = Field(..., description="When assessment was performed")
    scores: RiskAssessmentScore = Field(..., description="Risk scores")
    external_data_results: List[ExternalDataResult] = Field(
        default_factory=list, description="Results of external data retrieval"
    )
    recommendation: Literal["approve", "review", "refer", "reject"] = Field(
        ..., description="Recommendation based on risk assessment"
    )
    recommendation_reason: str = Field(..., description="Reason for the recommendation")
    threshold_breached: bool = Field(..., description="Whether risk threshold was breached")
    manual_review_required: bool = Field(..., description="Whether manual review is required")
    next_review_date: Optional[date] = Field(None, description="Date for next risk review if applicable")
    notes: Optional[str] = Field(None, description="Additional assessment notes")


class UnderwriterReferralRequest(BaseSchema):
    """Schema for referring a case to an underwriter."""
    risk_assessment_id: str = Field(..., description="Risk assessment ID being referred")
    referral_reason: Literal[
        "high_risk_score", 
        "complex_risk_profile", 
        "regulatory_requirement",
        "manual_override",
        "escalation_requested"
    ] = Field(..., description="Reason for underwriter referral")
    priority: Literal["high", "urgent"] = Field(..., description="Referral priority")
    underwriter_user_id: Optional[str] = Field(None, description="Specific underwriter user ID")
    referral_notes: Optional[str] = Field(None, description="Notes for the underwriter")
    deadline_hours: int = Field(default=24, ge=1, le=168, description="Deadline for response in hours")
    
    @validator("priority")
    def validate_priority_for_escalation(cls, v):
        """Validate priority for escalation purposes."""
        if v in ["high", "urgent"]:
            return v
        raise ValueError("Priority must be 'high' or 'urgent' for underwriter referral")


class UnderwriterDecision(BaseSchema):
    """Schema for underwriter decision on a referred case."""
    referral_id: str = Field(..., description="Referral ID being decided")
    decision: Literal["approve", "approve_with_conditions", "decline", "request_more_info"] = Field(
        ..., description="Underwriter decision"
    )
    decision_notes: str = Field(..., description="Notes explaining the decision")
    conditions: Optional[List[str]] = Field(None, description="Conditions if approved with conditions")
    follow_up_required: Optional[bool] = Field(None, description="Whether follow-up is required")
    follow_up_deadline: Optional[date] = Field(None, description="Deadline for follow-up if required")
    risk_score_adjustment: Optional[float] = Field(None, ge=0.0, le=100.0, description="Adjusted risk score")


class RiskAssessmentFilter(BaseSchema):
    """Filter schema for querying risk assessments."""
    work_queue_item_id: Optional[str] = Field(None, description="Work queue item ID filter")
    recommendation: Optional[Literal["approve", "review", "refer", "reject"]] = Field(
        None, description="Recommendation filter"
    )
    threshold_breached: Optional[bool] = Field(None, description="Whether risk threshold was breached")
    manual_review_required: Optional[bool] = Field(None, description="Whether manual review is required")
    date_from: Optional[date] = Field(None, description="Assessment date from filter")
    date_to: Optional[date] = Field(None, description="Assessment date to filter")
    min_score: Optional[confloat(ge=0.0, le=100.0)] = Field(None, description="Minimum risk score filter")
    max_score: Optional[confloat(ge=0.0, le=100.0)] = Field(None, description="Maximum risk score filter")


class RiskThresholdConfig(BaseSchema):
    """Schema for risk threshold configuration."""
    threshold_name: str = Field(..., description="Name of the threshold")
    threshold_value: float = Field(..., ge=0.0, le=100.0, description="Threshold value (0-100)")
    action_required: Literal["auto_approve", "flag_for_review", "escalate", "auto_reject"] = Field(
        ..., description="Action required when threshold is breached"
    )
    severity: Literal["low", "medium", "high", "critical"] = Field(..., description="Severity level")
    applies_to: List[Literal["claims_history", "driver_record", "vehicle_data", "credit_score", "location_risk"]] = Field(
        ..., description="Which risk factors this threshold applies to"
    )
    notification_users: Optional[List[str]] = Field(None, description="User IDs to notify on threshold breach")


class RiskMetrics(BaseSchema):
    """Schema for risk assessment metrics."""
    total_assessments: int = Field(..., description="Total number of assessments")
    average_risk_score: float = Field(..., description="Average risk score across all assessments")
    approval_rate: float = Field(..., ge=0.0, le=1.0, description="Percentage of cases approved")
    referral_rate: float = Field(..., ge=0.0, le=1.0, description="Percentage of cases referred to underwriter")
    rejection_rate: float = Field(..., ge=0.0, le=1.0, description="Percentage of cases rejected")
    threshold_breach_rate: float = Field(..., ge=0.0, le=1.0, description="Percentage of threshold breaches")
    average_assessment_time_seconds: float = Field(..., description="Average assessment time in seconds")
    top_risk_factors: List[Dict[str, Any]] = Field(..., description="Most common high-risk factors")


class BatchRiskAssessmentRequest(BaseSchema):
    """Schema for batch risk assessment requests."""
    work_queue_item_ids: List[str] = Field(..., min_items=1, max_items=50, description="Work queue item IDs to assess")
    include_external_data: bool = Field(default=True, description="Whether to retrieve external data")
    priority: Literal["low", "medium", "high"] = Field(default="medium", description="Batch processing priority")


class BatchRiskAssessmentResult(BaseSchema):
    """Schema for batch risk assessment results."""
    total_items: int = Field(..., description="Total items processed")
    successful_assessments: int = Field(..., description="Number of successful assessments")
    failed_assessments: int = Field(..., description="Number of failed assessments")
    assessment_results: List[RiskAssessmentResult] = Field(..., description="Individual assessment results")
    batch_metrics: Optional[RiskMetrics] = Field(None, description="Batch-level metrics")