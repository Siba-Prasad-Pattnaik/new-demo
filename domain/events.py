"""
Domain Events
Events emitted during process lifecycle for audit, notifications, and integration.
"""

from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from uuid import UUID


@dataclass
class DomainEvent:
    """Base class for all domain events."""
    event_id: UUID = field(default_factory=UUID)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    aggregate_id: Optional[UUID] = None
    event_type: str = "domain_event"
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert event to dictionary representation."""
        return {
            "event_id": str(self.event_id),
            "event_type": self.event_type,
            "timestamp": self.timestamp.isoformat(),
            "aggregate_id": str(self.aggregate_id) if self.aggregate_id else None,
            "metadata": self.metadata
        }


@dataclass
class StageCompleted(DomainEvent):
    """Event emitted when a process stage is marked as complete."""
    process_id: Optional[UUID] = None
    version_id: Optional[UUID] = None
    stage_type: str = ""  # plan, bind, test, release
    completed_at: Optional[datetime] = None
    completed_by: Optional[UUID] = None
    stage_config: Optional[Dict[str, Any]] = None
    
    def __post_init__(self):
        self.event_type = "stage_completed"
        self.aggregate_id = self.version_id
        
    def to_dict(self) -> Dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            "process_id": str(self.process_id) if self.process_id else None,
            "version_id": str(self.version_id) if self.version_id else None,
            "stage_type": self.stage_type,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "completed_by": str(self.completed_by) if self.completed_by else None,
            "has_stage_config": bool(self.stage_config)
        })
        return base_dict


@dataclass
class ProcessPublished(DomainEvent):
    """Event emitted when a process version is published."""
    process_id: Optional[UUID] = None
    version_id: Optional[UUID] = None
    version_number: int = 1
    published_at: Optional[datetime] = None
    published_by: Optional[UUID] = None
    release_notes: Optional[str] = None
    
    def __post_init__(self):
        self.event_type = "process_published"
        self.aggregate_id = self.version_id
        
    def to_dict(self) -> Dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            "process_id": str(self.process_id) if self.process_id else None,
            "version_id": str(self.version_id) if self.version_id else None,
            "version_number": self.version_number,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "published_by": str(self.published_by) if self.published_by else None,
            "release_notes": self.release_notes
        })
        return base_dict


@dataclass
class ProcessArchived(DomainEvent):
    """Event emitted when a process is archived (soft deleted)."""
    process_id: Optional[UUID] = None
    archived_at: Optional[datetime] = None
    archived_by: Optional[UUID] = None
    
    def __post_init__(self):
        self.event_type = "process_archived"
        self.aggregate_id = self.process_id
        
    def to_dict(self) -> Dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            "process_id": str(self.process_id) if self.process_id else None,
            "archived_at": self.archived_at.isoformat() if self.archived_at else None,
            "archived_by": str(self.archived_by) if self.archived_by else None
        })
        return base_dict


@dataclass
class VersionCreated(DomainEvent):
    """Event emitted when a new process version is created."""
    process_id: Optional[UUID] = None
    version_id: Optional[UUID] = None
    version_number: int = 1
    source_version_id: Optional[UUID] = None  # If copied from another version
    created_by: Optional[UUID] = None
    
    def __post_init__(self):
        self.event_type = "version_created"
        self.aggregate_id = self.version_id
        
    def to_dict(self) -> Dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            "process_id": str(self.process_id) if self.process_id else None,
            "version_id": str(self.version_id) if self.version_id else None,
            "version_number": self.version_number,
            "source_version_id": str(self.source_version_id) if self.source_version_id else None,
            "created_by": str(self.created_by) if self.created_by else None
        })
        return base_dict


@dataclass
class TemplateInstantiated(DomainEvent):
    """Event emitted when a template is instantiated to create a process."""
    template_id: Optional[UUID] = None
    template_name: str = ""
    process_id: Optional[UUID] = None
    version_id: Optional[UUID] = None
    instantiated_by: Optional[UUID] = None
    
    def __post_init__(self):
        self.event_type = "template_instantiated"
        self.aggregate_id = self.process_id
        
    def to_dict(self) -> Dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            "template_id": str(self.template_id) if self.template_id else None,
            "template_name": self.template_name,
            "process_id": str(self.process_id) if self.process_id else None,
            "version_id": str(self.version_id) if self.version_id else None,
            "instantiated_by": str(self.instantiated_by) if self.instantiated_by else None
        })
        return base_dict


@dataclass
class IntegrationTestExecuted(DomainEvent):
    """Event emitted when integration tests are executed."""
    version_id: Optional[UUID] = None
    test_scenarios_count: int = 0
    passed_scenarios_count: int = 0
    failed_scenarios_count: int = 0
    execution_time_ms: int = 0
    executed_by: Optional[UUID] = None
    
    def __post_init__(self):
        self.event_type = "integration_test_executed"
        self.aggregate_id = self.version_id
        
    def to_dict(self) -> Dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            "version_id": str(self.version_id) if self.version_id else None,
            "test_scenarios_count": self.test_scenarios_count,
            "passed_scenarios_count": self.passed_scenarios_count,
            "failed_scenarios_count": self.failed_scenarios_count,
            "execution_time_ms": self.execution_time_ms,
            "executed_by": str(self.executed_by) if self.executed_by else None
        })
        return base_dict


@dataclass
class TemplateStatusChanged(DomainEvent):
    """Event emitted when a template status changes."""
    template_id: Optional[UUID] = None
    old_status: str = ""
    new_status: str = ""
    changed_by: Optional[UUID] = None
    
    def __post_init__(self):
        self.event_type = "template_status_changed"
        self.aggregate_id = self.template_id
        
    def to_dict(self) -> Dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            "template_id": str(self.template_id) if self.template_id else None,
            "old_status": self.old_status,
            "new_status": self.new_status,
            "changed_by": str(self.changed_by) if self.changed_by else None
        })
        return base_dict


# Event factory function
def create_event(
    event_type: str,
    aggregate_id: Optional[UUID] = None,
    **kwargs
) -> DomainEvent:
    """Create a domain event by type."""
    event_classes = {
        "stage_completed": StageCompleted,
        "process_published": ProcessPublished,
        "process_archived": ProcessArchived,
        "version_created": VersionCreated,
        "template_instantiated": TemplateInstantiated,
        "integration_test_executed": IntegrationTestExecuted,
        "template_status_changed": TemplateStatusChanged,
    }
    
    if event_type not in event_classes:
        raise ValueError(f"Unknown event type: {event_type}")
    
    event_class = event_classes[event_type]
    kwargs["aggregate_id"] = aggregate_id
    return event_class(**kwargs)
