"""
Work Queue Pydantic schemas for Dsuite Vibe Flows automation module.

Implements the API contract gaps for work queue operations including list with filters,
stats with ranking, and all action schemas (assign, review, escalate, complete, follow-up, bulk).
"""
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime, date
from pydantic import BaseModel, Field, validator, conint, confloat
from .base import BaseSchema, PaginationEnvelope


class WorkQueueItemBase(BaseSchema):
    """Base schema for work queue items."""
    reference_number: str = Field(..., description="Unique reference number formatted as REF-YYYY-NNNNNN")
    status: Literal["new", "processing", "awaiting_review", "follow_up_sent", "completed", "rejected"] = Field(
        ..., description="Current status of the work item"
    )
    priority: Literal["low", "medium", "high", "urgent"] = Field(
        default="medium", description="Priority level for processing"
    )
    channel: Literal["email", "upload", "direct"] = Field(..., description="Intake channel source")
    claimed_by_user_id: Optional[str] = Field(None, description="User ID who claimed this item")
    claimed_at: Optional[datetime] = Field(None, description="When the item was claimed")
    completed_at: Optional[datetime] = Field(None, description="When the item was marked completed")
    submitted_at: Optional[datetime] = Field(..., description="Original submission timestamp")
    processed_at: Optional[datetime] = Field(None, description="When processing started")
    follow_up_sent_at: Optional[datetime] = Field(None, description="When follow-up was sent")
    follow_up_deadline: Optional[datetime] = Field(None, description="Deadline for follow-up response")
    classification_confidence: Optional[float] = Field(None, ge=0.0, le=1.0, description="Confidence score from AI classification")
    needs_review: bool = Field(default=False, description="Whether manual review is required")
    touchless_eligible: bool = Field(default=False, description="Whether item qualifies for touchless processing")
    auto_escalation_reason: Optional[str] = Field(None, description="Reason for automatic escalation")
    rejection_reason: Optional[str] = Field(None, description="Reason for rejection if status is rejected")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional metadata")
    
    @validator("priority")
    def validate_priority_for_escalation(cls, v):
        """Validate priority for escalation purposes."""
        if v in ["high", "urgent"]:
            # Additional validation for urgent items
            return v
        return v


class WorkQueueItemCreate(WorkQueueItemBase):
    """Schema for creating a new work queue item."""
    pass


class WorkQueueItemUpdate(BaseSchema):
    """Schema for updating a work queue item."""
    status: Optional[Literal["new", "processing", "awaiting_review", "follow_up_sent", "completed", "rejected"]] = None
    priority: Optional[Literal["low", "medium", "high", "urgent"]] = None
    claimed_by_user_id: Optional[str] = None
    completed_at: Optional[datetime] = None
    processed_at: Optional[datetime] = None
    follow_up_sent_at: Optional[datetime] = None
    follow_up_deadline: Optional[datetime] = None
    classification_confidence: Optional[confloat(ge=0.0, le=1.0)] = None
    needs_review: Optional[bool] = None
    rejection_reason: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class WorkQueueItemOut(WorkQueueItemBase):
    """Full output schema for work queue items."""
    id: str = Field(..., description="Unique identifier")
    created_at: datetime = Field(..., description="Creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")
    claimed_by_username: Optional[str] = Field(None, description="Username of user who claimed the item")
    evidence_count: int = Field(default=0, description="Number of evidence records attached")
    extraction_count: int = Field(default=0, description="Number of extractions performed")
    follow_ups_count: int = Field(default=0, description="Number of follow-ups sent")
    processing_time_minutes: Optional[float] = Field(None, description="Total processing time in minutes")


class WorkQueueFilter(BaseSchema):
    """Filter schema for querying work queue items."""
    status: Optional[Literal["new", "processing", "awaiting_review", "follow_up_sent", "completed", "rejected"]] = None
    priority: Optional[Literal["low", "medium", "high", "urgent"]] = None
    channel: Optional[Literal["email", "upload", "direct"]] = None
    claimed_by_user_id: Optional[str] = None
    needs_review: Optional[bool] = None
    touchless_eligible: Optional[bool] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    awaiting_attention: Optional[bool] = Field(
        None, 
        description="Filter for items needing attention (awaiting_review or high/urgent priority)"
    )
    touchless_today: Optional[bool] = Field(
        None,
        description="Filter for touchless-eligible items submitted today"
    )


class WorkQueueListResponse(PaginationEnvelope):
    """Response schema for paginated work queue list."""
    items: List[WorkQueueItemOut] = Field(..., description="List of work queue items")
    stats: Optional["WorkQueueStats"] = Field(None, description="Queue statistics")


class WhyCaseNeedsAttention(BaseSchema):
    """Schema describing why a case needs attention with ranking."""
    reason: Literal[
        "classification_confidence_below_threshold",
        "duplicate_detected", 
        "risk_score_high",
        "extraction_validation_failed",
        "manual_review_flagged",
        "escalation_required"
    ] = Field(..., description="Reason why attention is needed")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score for this reason")
    details: Optional[str] = Field(None, description="Additional details")
    rank: int = Field(..., description="Rank/priority of this reason (1=highest)")


class WorkQueueStats(BaseSchema):
    """Comprehensive work queue statistics."""
    total_items: int = Field(..., description="Total items in queue")
    new_items: int = Field(..., description="Items with status 'new'")
    processing_items: int = Field(..., description="Items with status 'processing'")
    awaiting_review_items: int = Field(..., description="Items with status 'awaiting_review'")
    follow_up_items: int = Field(..., description="Items with status 'follow_up_sent'")
    completed_today: int = Field(..., description="Items completed today")
    avg_processing_time_minutes: float = Field(..., description="Average processing time in minutes")
    touchless_completion_rate: float = Field(..., ge=0.0, le=1.0, description="Percentage of touchless completions")
    high_priority_count: int = Field(..., description="Number of high priority items")
    urgent_priority_count: int = Field(..., description="Number of urgent priority items")
    awaiting_attention_count: int = Field(..., description="Items needing attention")
    why_cases_need_attention: List[WhyCaseNeedsAttention] = Field(
        default_factory=list, 
        description="Ranked list of reasons why cases need attention"
    )


class WorkQueueAssignIn(BaseSchema):
    """Schema for assigning a work queue item to a user."""
    user_id: Optional[str] = Field(None, description="User ID to assign to, None for self-assign")
    force: bool = Field(default=False, description="Force assignment even if already claimed")


class WorkQueueReviewIn(BaseSchema):
    """Schema for reviewing a work queue item."""
    approved: bool = Field(..., description="Whether the review approves the item")
    review_notes: Optional[str] = Field(None, description="Notes from the reviewer")
    next_action: Optional[Literal["process", "escalate", "request_info", "complete"]] = Field(
        None, 
        description="Recommended next action"
    )


class WorkQueueEscalateIn(BaseSchema):
    """Schema for escalating a work queue item."""
    escalation_reason: Literal[
        "complex_case", 
        "requires_specialist", 
        "regulatory_compliance", 
        "risk_threshold_exceeded",
        "manual_intervention_required"
    ] = Field(..., description="Reason for escalation")
    notes: Optional[str] = Field(None, description="Additional escalation notes")
    target_user_id: Optional[str] = Field(None, description="Target user ID for escalation")
    priority_change: Optional[Literal["high", "urgent"]] = Field(
        None, 
        description="Optional priority change with escalation"
    )


class WorkQueueCompleteIn(BaseSchema):
    """Schema for completing a work queue item."""
    completion_notes: Optional[str] = Field(None, description="Notes on completion")
    auto_generated_summary: bool = Field(default=True, description="Whether to auto-generate a summary")
    mark_as_touchless: bool = Field(default=False, description="Mark as touchless completion")


class WorkQueueFollowUpIn(BaseSchema):
    """Schema for sending follow-up for a work queue item."""
    follow_up_type: Literal["information_request", "clarification", "documentation", "confirmation"] = Field(
        ..., 
        description="Type of follow-up"
    )
    message: str = Field(..., description="Follow-up message content")
    deadline_hours: int = Field(default=24, ge=1, le=168, description="Deadline in hours")
    attach_evidence_summary: bool = Field(default=True, description="Whether to attach evidence summary")


class BulkOperationItem(BaseSchema):
    """Schema for a single item in a bulk operation."""
    item_id: str = Field(..., description="Work queue item ID")
    action: Literal["assign", "review", "escalate", "complete", "follow_up"] = Field(..., description="Action to perform")
    action_params: Optional[Dict[str, Any]] = Field(None, description="Action-specific parameters")


class BulkOperationIn(BaseSchema):
    """Schema for bulk operations on work queue items."""
    items: List[BulkOperationItem] = Field(..., min_items=1, max_items=100, description="Items to process")
    skip_failures: bool = Field(default=False, description="Whether to continue on individual item failures")


class BulkOperationResultItem(BaseSchema):
    """Result for a single item in a bulk operation."""
    item_id: str = Field(..., description="Work queue item ID")
    success: bool = Field(..., description="Whether the operation succeeded")
    error: Optional[str] = Field(None, description="Error message if failed")
    updated_status: Optional[str] = Field(None, description="Updated status if successful")


class BulkOperationOut(BaseSchema):
    """Output schema for bulk operations."""
    total_items: int = Field(..., description="Total items attempted")
    successful_items: int = Field(..., description="Number of successful operations")
    failed_items: int = Field(..., description="Number of failed operations")
    results: List[BulkOperationResultItem] = Field(..., description="Detailed results per item")


# Update forward references for proper type resolution
WorkQueueListResponse.update_forward_refs()