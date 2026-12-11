"""
Notification Models for User Alerts and Work Updates
"""

import enum
from datetime import datetime
from typing import Optional, Dict, Any, List

from sqlalchemy import (
    Column, Integer, String, DateTime, Boolean, Numeric, ForeignKey,
    Enum, Text, JSON, CheckConstraint, Index, Text
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from .base import BaseModel


class NotificationType(str, enum.Enum):
    """Types of notifications."""
    WORK_ITEM_ASSIGNED = "work_item_assigned"
    WORK_ITEM_COMPLETED = "work_item_completed"
    WORK_ITEM_ESCALATED = "work_item_escalated"
    SLA_BREACH = "sla_breach"
    REVIEW_REQUIRED = "review_required"
    DUPLICATE_DETECTED = "duplicate_detected"
    RISK_ASSESSMENT_COMPLETE = "risk_assessment_complete"
    EXTERNAL_DATA_UPDATE = "external_data_update"
    PROCESS_COMPLETE = "process_complete"
    SYSTEM_ALERT = "system_alert"
    USER_MENTION = "user_mention"


class NotificationChannel(str, enum.Enum):
    """Delivery channels for notifications."""
    IN_APP = "in_app"
    EMAIL = "email"
    SLACK = "slack"
    TEAMS = "teams"
    SMS = "sms"
    WEBHOOK = "webhook"


class NotificationPriority(str, enum.Enum):
    """Priority levels for notifications."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Notification(BaseModel):
    """
    User notifications for work items, alerts, and system updates.
    
    Maps to `notifications` table.
    """
    __tablename__ = "notifications"
    
    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Notification content
    notification_type = Column(
        Enum(NotificationType),
        nullable=False,
        index=True,
        comment="Type/category of notification"
    )
    title = Column(
        String(500),
        nullable=False,
        comment="Notification title"
    )
    message = Column(
        Text,
        nullable=False,
        comment="Detailed notification message"
    )
    
    # Recipient information
    recipient_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User receiving the notification"
    )
    
    # Delivery and read status
    is_read = Column(
        Boolean,
        default=False,
        nullable=False,
        index=True,
        comment="Whether notification has been read by recipient"
    )
    read_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when notification was read"
    )
    
    # Delivery configuration
    channels = Column(
        JSON,
        nullable=False,
        default=list,
        comment="Channels to deliver notification through"
    )
    priority = Column(
        Enum(NotificationPriority),
        nullable=False,
        default=NotificationPriority.MEDIUM,
        index=True,
        comment="Priority level"
    )
    acknowledged = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether notification has been acknowledged"
    )
    acknowledged_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when notification was acknowledged"
    )
    
    # Source and context
    source_entity_type = Column(
        String(100),
        nullable=True,
        comment="Type of entity triggering notification (work_queue_item/evidence/document)"
    )
    source_entity_id = Column(
        Integer,
        nullable=True,
        index=True,
        comment="ID of entity triggering notification"
    )
    action_url = Column(
        String(1000),
        nullable=True,
        comment="URL for user to take action"
    )
    action_label = Column(
        String(200),
        nullable=True,
        comment="Label for action button"
    )
    
    # Expiry and retry
    expires_at = Column(
        DateTime,
        nullable=True,
        index=True,
        comment="Expiry timestamp for notification"
    )
    delivery_attempts = Column(
        Integer,
        default=0,
        nullable=False,
        comment="Number of delivery attempts"
    )
    last_delivery_attempt = Column(
        DateTime,
        nullable=True,
        comment="Last delivery attempt timestamp"
    )
    delivery_error = Column(
        Text,
        nullable=True,
        comment="Error message from last failed delivery"
    )
    
    # Relationships
    recipient = relationship(
        "User",
        foreign_keys=[recipient_user_id],
        backref="notifications_received"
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
        # Read timestamp validation
        CheckConstraint(
            "(is_read = false AND read_at IS NULL) OR (is_read = true AND read_at IS NOT NULL)",
            name="ck_notification_read_consistency"
        ),
        # Acknowledged timestamp validation
        CheckConstraint(
            "(acknowledged = false AND acknowledged_at IS NULL) OR (acknowledged = true AND acknowledged_at IS NOT NULL)",
            name="ck_notification_acknowledged_consistency"
        ),
        # Delivery attempts must be non-negative
        CheckConstraint(
            "delivery_attempts >= 0",
            name="ck_notification_delivery_attempts_non_negative"
        ),
        # Index for unread notifications
        Index("idx_notification_unread", "recipient_user_id", "is_read", "priority", "created_at"),
        # Index for delivery management
        Index("idx_notification_delivery", "is_read", "delivery_attempts", "created_at"),
    )
    
    @property
    def is_expired(self) -> bool:
        """Check if notification has expired."""
        if not self.expires_at:
            return False
        return datetime.utcnow() > self.expires_at
    
    @property
    def requires_action(self) -> bool:
        """Check if notification requires user action."""
        return self.action_url is not None and self.is_read and not self.acknowledged
    
    def mark_read(self):
        """Mark notification as read."""
        self.is_read = True
        self.read_at = datetime.utcnow()
    
    def mark_acknowledged(self):
        """Mark notification as acknowledged."""
        self.acknowledged = True
        self.acknowledged_at = datetime.utcnow()


class NotificationPreference(BaseModel):
    """
    User preferences for notification delivery and filtering.
    
    Maps to `notification_preferences` table.
    """
    __tablename__ = "notification_preferences"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID for preferences"
    )
    
    # Channel preferences
    preferred_channels = Column(
        JSON,
        nullable=False,
        default=["in_app", "email"],
        comment="List of preferred notification channels"
    )
    email_notifications = Column(
        Boolean,
        default=True,
        nullable=False,
        comment="Enable email notifications"
    )
    slack_notifications = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Enable Slack notifications"
    )
    sms_notifications = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Enable SMS notifications"
    )
    
    # Notification type preferences
    enabled_notification_types = Column(
        JSON,
        nullable=False,
        default=list,
        comment="List of notification types user wants to receive"
    )
    muted_notification_types = Column(
        JSON,
        nullable=False,
        default=list,
        comment="List of notification types user has muted"
    )
    
    # Quiet hours
    quiet_hours_start = Column(
        String(5),
        nullable=True,
        comment="Quiet hours start time (HH:MM)"
    )
    quiet_hours_end = Column(
        String(5),
        nullable=True,
        comment="Quiet hours end time (HH:MM)"
    )
    respect_quiet_hours = Column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether to respect quiet hours"
    )
    
    # Thresholds
    minimum_priority = Column(
        Enum(NotificationPriority),
        nullable=True,
        comment="Minimum priority level to notify"
    )
    batch_notifications = Column(
        Boolean,
        default=True,
        nullable=False,
        comment="Batch non-urgent notifications"
    )
    batch_interval_minutes = Column(
        Integer,
        default=60,
        nullable=False,
        comment="Batch interval in minutes"
    )
    
    # Relationships
    user = relationship(
        "User",
        foreign_keys=[user_id],
        backref="notification_preferences"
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
            "batch_interval_minutes > 0",
            name="ck_notification_preference_batch_interval_positive"
        ),
    )


class NotificationDeliveryLog(BaseModel):
    """
    Log of notification delivery attempts and outcomes.
    
    Maps to `notification_delivery_logs` table.
    """
    __tablename__ = "notification_delivery_logs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    notification_id = Column(
        Integer,
        ForeignKey("notifications.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    # Delivery details
    channel = Column(
        Enum(NotificationChannel),
        nullable=False,
        index=True,
        comment="Delivery channel attempted"
    )
    delivery_status = Column(
        String(50),
        nullable=False,
        default="pending",
        index=True,
        comment="pending/success/failed/rate_limited"
    )
    delivery_attempt = Column(
        Integer,
        nullable=False,
        default=1,
        comment="Attempt number for this channel"
    )
    
    # Metadata
    provider_message_id = Column(
        String(500),
        nullable=True,
        comment="Message ID from delivery provider"
    )
    provider_response = Column(
        JSON,
        nullable=True,
        comment="Response from delivery provider"
    )
    error_message = Column(
        Text,
        nullable=True,
        comment="Error message if delivery failed"
    )
    
    # Timing
    sent_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when notification was sent"
    )
    delivered_at = Column(
        DateTime,
        nullable=True,
        comment="Timestamp when notification was delivered"
    )
    
    # Relationships
    notification = relationship(
        "Notification",
        backref="delivery_logs"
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
            "delivery_attempt > 0",
            name="ck_delivery_log_attempt_positive"
        ),
        Index("idx_delivery_status_channel", "delivery_status", "channel", "created_at"),
    )