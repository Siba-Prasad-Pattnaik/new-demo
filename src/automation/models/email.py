"""
Email Thread and Communication Models
"""

import enum
from datetime import datetime
from typing import Optional, Dict, Any, List

from sqlalchemy import (
    Column, Integer, String, DateTime, Boolean, Numeric, ForeignKey,
    Enum, Text, JSON, CheckConstraint, Index, Text
)
from sqlalchemy.orm import relationship, validates
from sqlalchemy.sql import func

from .base import BaseModel


class EmailProcessingStatus(str, enum.Enum):
    """Processing status for email threads."""
    RECEIVED = "received"           # Email received, not yet processed
    PROCESSING = "processing"       # Currently being processed
    CLASSIFIED = "classified"       # Email classified, awaiting extraction
    EXTRACTING = "extracting"       # Data extraction in progress
    VALIDATING = "validating"       # Validation in progress
    READY_FOR_REVIEW = "ready_for_review"  # Ready for manual review
    REVIEW_IN_PROGRESS = "review_in_progress"  # Under manual review
    COMPLETED = "completed"         # Processing complete
    FAILED = "failed"               # Processing failed
    ARCHIVED = "archived"           # Archived for retention


class EmailDirection(str, enum.Enum):
    """Direction of email communication."""
    INBOUND = "inbound"       # Email received from external parties
    OUTBOUND = "outbound"     # Email sent to external parties
    INTERNAL = "internal"     # Internal communication between team members


class EmailPriority(str, enum.Enum):
    """Email priority levels."""
    URGENT = "urgent"         # Requires immediate attention
    HIGH = "high"             # High priority
    NORMAL = "normal"         # Normal priority
    LOW = "low"               # Low priority


class EmailThread(BaseModel):
    """
    Email thread tracking for multi-channel intake.
    
    Maps to `email_threads` table.
    """
    __tablename__ = "email_threads"
    
    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Thread identification
    thread_id = Column(
        String(100),
        nullable=False,
        unique=True,
        index=True,
        comment="Unique thread identifier (usually email message ID)"
    )
    subject = Column(
        String(500),
        nullable=False,
        comment="Email subject line"
    )
    original_sender = Column(
        String(255),
        nullable=False,
        comment="Original sender email address"
    )
    recipient = Column(
        String(255),
        nullable=False,
        comment="Primary recipient email address"
    )
    
    # Processing status and flow
    processing_status = Column(
        Enum(EmailProcessingStatus),
        nullable=False,
        default=EmailProcessingStatus.RECEIVED,
        index=True,
        comment="Current processing status of the email thread"
    )
    processing_flow = Column(
        String(100),
        nullable=False,
        default="standard",
        comment="Processing flow/pipeline to use (standard/expedited/legal)"
    )
    is_automated_response_sent = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether automated acknowledgment response was sent"
    )
    
    # Classification and routing
    classification_result = Column(
        String(100),
        nullable=True,
        index=True,
        comment="Email classification (WC/non-WC/inquiry/complaint/etc)"
    )
    classification_confidence = Column(
        Numeric(5, 4),
        nullable=True,
        comment="Confidence score for classification (0-1)"
    )
    requires_review = Column(
        Boolean,
        default=False,
        nullable=False,
        index=True,
        comment="Flag indicating if email requires manual review"
    )
    
    # Priority and attention
    priority = Column(
        Enum(EmailPriority),
        nullable=False,
        default=EmailPriority.NORMAL,
        index=True,
        comment="Priority level for processing"
    )
    attention_reason = Column(
        String(255),
        nullable=True,
        comment="Reason requiring special attention"
    )
    attention_rank = Column(
        Integer,
        nullable=True,
        comment="Rank/score for attention prioritization"
    )
    
    # Timing and SLA
    received_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True,
        comment="Timestamp when email was received"
    )
    processing_started_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when processing began"
    )
    processing_completed_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when processing completed"
    )
    sla_deadline = Column(
        DateTime,
        nullable=True,
        index=True,
        comment="SLA deadline for processing completion"
    )
    sla_breached = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Flag indicating SLA was breached"
    )
    
    # Channel and source tracking
    email_direction = Column(
        Enum(EmailDirection),
        nullable=False,
        default=EmailDirection.INBOUND,
        comment="Direction of email communication"
    )
    channel_source = Column(
        String(100),
        nullable=False,
        default="email_gateway",
        comment="Source channel (email_gateway/forwarded/manual_upload)"
    )
    original_message_id = Column(
        String(500),
        nullable=False,
        comment="Original email message ID header"
    )
    
    # Metadata and content
    body_preview = Column(
        Text,
        nullable=True,
        comment="Preview/snippet of email body"
    )
    attachment_count = Column(
        Integer,
        default=0,
        nullable=False,
        comment="Number of attachments in the email"
    )
    has_embedded_images = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether email contains embedded images"
    )
    language_code = Column(
        String(10),
        nullable=True,
        default="en",
        comment="Detected language code"
    )
    
    # Evidence and case linkage
    evidence_id = Column(
        Integer,
        ForeignKey("evidence_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Linked evidence record if applicable"
    )
    work_queue_item_id = Column(
        Integer,
        ForeignKey("work_queue_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Linked work queue item if applicable"
    )
    reference_number = Column(
        String(50),
        nullable=True,
        index=True,
        comment="Assigned reference number (REF-YYYY-NNNNNN)"
    )
    
    # Processing metadata
    processed_by_system = Column(
        String(100),
        nullable=True,
        comment="System/service that processed this email"
    )
    error_message = Column(
        Text,
        nullable=True,
        comment="Error message if processing failed"
    )
    retry_count = Column(
        Integer,
        default=0,
        nullable=False,
        comment="Number of retry attempts"
    )
    
    # Relationships
    evidence_record = relationship(
        "EvidenceRecord",
        back_populates="email_threads"
    )
    work_queue_item = relationship(
        "WorkQueueItem",
        back_populates="email_threads"
    )
    individual_emails = relationship(
        "IndividualEmail",
        back_populates="thread",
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
        # Classification confidence must be between 0 and 1
        CheckConstraint(
            "classification_confidence IS NULL OR (classification_confidence >= 0 AND classification_confidence <= 1)",
            name="ck_email_classification_confidence_range"
        ),
        # Attention rank must be positive if present
        CheckConstraint(
            "attention_rank IS NULL OR attention_rank > 0",
            name="ck_email_attention_rank_positive"
        ),
        # Retry count must be non-negative
        CheckConstraint(
            "retry_count >= 0",
            name="ck_email_retry_count_non_negative"
        ),
        # Index for processing and SLA management
        Index("idx_email_processing_status", "processing_status", "priority", "received_at"),
        Index("idx_email_sla_tracking", "sla_deadline", "processing_status"),
        Index("idx_email_reference", "reference_number", "original_sender"),
    )
    
    @validates("classification_confidence")
    def validate_classification_confidence(self, key, value):
        """Validate classification confidence is within 0-1 range."""
        if value is not None:
            if not (0 <= float(value) <= 1):
                raise ValueError("Classification confidence must be between 0 and 1")
        return value
    
    @property
    def is_urgent(self) -> bool:
        """Check if email is marked as urgent priority."""
        return self.priority == EmailPriority.URGENT
    
    @property
    def processing_duration_seconds(self) -> Optional[float]:
        """Calculate processing duration in seconds."""
        if self.processing_started_at and self.processing_completed_at:
            return (self.processing_completed_at - self.processing_started_at).total_seconds()
        return None
    
    @property
    def time_to_first_response_seconds(self) -> Optional[float]:
        """Calculate time to first response in seconds."""
        if self.received_at and self.processing_started_at:
            return (self.processing_started_at - self.received_at).total_seconds()
        return None
    
    def mark_processing_started(self):
        """Mark processing as started."""
        self.processing_started_at = datetime.utcnow()
        self.processing_status = EmailProcessingStatus.PROCESSING
    
    def mark_processing_completed(self, status: EmailProcessingStatus = EmailProcessingStatus.COMPLETED):
        """Mark processing as completed."""
        self.processing_completed_at = datetime.utcnow()
        self.processing_status = status
        if status == EmailProcessingStatus.FAILED:
            self.retry_count += 1


class IndividualEmail(BaseModel):
    """
    Individual email message within a thread.
    
    Maps to `individual_emails` table.
    """
    __tablename__ = "individual_emails"
    
    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Thread reference
    thread_id = Column(
        Integer,
        ForeignKey("email_threads.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    # Email identification
    message_id = Column(
        String(500),
        nullable=False,
        unique=True,
        index=True,
        comment="Unique email message ID"
    )
    in_reply_to = Column(
        String(500),
        nullable=True,
        comment="Message ID this email is replying to"
    )
    
    # Sender and recipient info
    from_address = Column(
        String(255),
        nullable=False,
        comment="Sender email address"
    )
    to_addresses = Column(
        JSON,
        nullable=False,
        default=list,
        comment="List of recipient email addresses"
    )
    cc_addresses = Column(
        JSON,
        nullable=True,
        default=list,
        comment="List of CC recipient email addresses"
    )
    bcc_addresses = Column(
        JSON,
        nullable=True,
        default=list,
        comment="List of BCC recipient email addresses"
    )
    
    # Email content
    subject = Column(
        String(500),
        nullable=False,
        comment="Email subject"
    )
    body_text = Column(
        Text,
        nullable=True,
        comment="Plain text body"
    )
    body_html = Column(
        Text,
        nullable=True,
        comment="HTML body"
    )
    body_preview = Column(
        String(500),
        nullable=True,
        comment="Preview/snippet of body"
    )
    
    # Timing
    sent_at = Column(
        DateTime,
        nullable=False,
        index=True,
        comment="Timestamp when email was sent"
    )
    received_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True,
        comment="Timestamp when email was received"
    )
    
    # Metadata
    email_direction = Column(
        Enum(EmailDirection),
        nullable=False,
        comment="Direction of this individual email"
    )
    headers = Column(
        JSON,
        nullable=True,
        comment="Full email headers"
    )
    size_bytes = Column(
        Integer,
        nullable=True,
        comment="Email size in bytes"
    )
    
    # Processing flags
    has_been_processed = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether this email has been processed"
    )
    processing_notes = Column(
        Text,
        nullable=True,
        comment="Processing notes"
    )
    
    # Relationships
    thread = relationship("EmailThread", back_populates="individual_emails")
    attachments = relationship(
        "EmailAttachment",
        back_populates="email",
        cascade="all, delete-orphan"
    )
    
    # Timestamps
    created_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )
    
    __table_args__ = (
        Index("idx_email_sent_received", "sent_at", "received_at"),
    )
    
    @property
    def is_inbound(self) -> bool:
        """Check if email is inbound."""
        return self.email_direction == EmailDirection.INBOUND
    
    @property
    def is_outbound(self) -> bool:
        """Check if email is outbound."""
        return self.email_direction == EmailDirection.OUTBOUND


class EmailAttachment(BaseModel):
    """
    Email attachment tracking.
    
    Maps to `email_attachments` table.
    """
    __tablename__ = "email_attachments"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Email reference
    email_id = Column(
        Integer,
        ForeignKey("individual_emails.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    # Attachment identification
    filename = Column(
        String(500),
        nullable=False,
        comment="Original attachment filename"
    )
    content_id = Column(
        String(500),
        nullable=True,
        comment="Content-ID for embedded attachments"
    )
    
    # Storage and access
    storage_path = Column(
        String(1000),
        nullable=False,
        comment="Path to stored attachment file"
    )
    mime_type = Column(
        String(100),
        nullable=False,
        comment="MIME type of attachment"
    )
    file_size_bytes = Column(
        Integer,
        nullable=False,
        comment="File size in bytes"
    )
    
    # Processing status
    has_been_extracted = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether attachment content has been extracted"
    )
    extraction_status = Column(
        String(50),
        nullable=True,
        default="pending",
        comment="Extraction status (pending/processing/success/failed)"
    )
    extraction_error = Column(
        Text,
        nullable=True,
        comment="Error message if extraction failed"
    )
    
    # Document linkage
    document_id = Column(
        Integer,
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Linked document if successfully processed"
    )
    
    # Security and validation
    is_malicious = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Flagged as malicious by security scan"
    )
    virus_scan_result = Column(
        String(50),
        nullable=True,
        comment="Virus scan result"
    )
    
    # Relationships
    email = relationship("IndividualEmail", back_populates="attachments")
    document = relationship("Document", foreign_keys=[document_id])
    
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
            "file_size_bytes >= 0",
            name="ck_email_attachment_size_non_negative"
        ),
        Index("idx_attachment_extraction", "has_been_extracted", "extraction_status"),
    )
    
    @property
    def is_embedded_image(self) -> bool:
        """Check if attachment is an embedded image."""
        return bool(self.content_id) and self.mime_type.startswith('image/')


# Add relationships back to other models (if needed)
# EvidenceRecord.email_threads = relationship("EmailThread", back_populates="evidence_record")
# WorkQueueItem.email_threads = relationship("EmailThread", back_populates="work_queue_item")