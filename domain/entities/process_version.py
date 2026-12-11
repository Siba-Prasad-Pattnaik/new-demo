"""
Process Version Entity
Represents a version of a process with automatic version numbering and lifecycle management.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from enum import Enum
from dataclasses import dataclass, field
from uuid import UUID, uuid4


class ProcessVersionStatus(str, Enum):
    """Status of a process version."""
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


@dataclass
class StageConfiguration:
    """Configuration for a specific stage in the process version."""
    stage_type: str
    config: Dict[str, Any]
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    is_complete: bool = False


@dataclass
class ProcessVersion:
    """A version of a process with automatic version numbering."""
    id: UUID = field(default_factory=uuid4)
    process_id: UUID = None
    version_number: int = 1
    status: ProcessVersionStatus = ProcessVersionStatus.DRAFT
    description: Optional[str] = None
    release_notes: Optional[str] = None
    
    # Stage configurations
    plan_config: Optional[StageConfiguration] = None
    bind_config: Optional[StageConfiguration] = None
    test_config: Optional[StageConfiguration] = None
    release_config: Optional[StageConfiguration] = None
    
    # Audit and timeline
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    published_at: Optional[datetime] = None
    published_by: Optional[UUID] = None
    
    # Test results
    test_results: Optional[List[Dict[str, Any]]] = field(default_factory=list)
    test_passed: bool = False
    
    # Immutability flag post-publication
    is_immutable: bool = False
    
    # Metadata
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @classmethod
    def create_new_version(cls, process_id: UUID, base_version: Optional['ProcessVersion'] = None) -> 'ProcessVersion':
        """Create a new version, incrementing version number from base version."""
        version_number = 1
        if base_version:
            version_number = base_version.version_number + 1
        
        new_version = cls(
            process_id=process_id,
            version_number=version_number,
            status=ProcessVersionStatus.DRAFT,
        )
        
        # Copy configurations from base version if provided
        if base_version:
            new_version.plan_config = base_version.plan_config
            new_version.bind_config = base_version.bind_config
            new_version.test_config = base_version.test_config
            new_version.release_config = base_version.release_config
            new_version.description = base_version.description
            new_version.metadata = base_version.metadata.copy()
        
        return new_version
    
    def mark_stage_complete(self, stage_type: str, config: Dict[str, Any], completed_at: datetime = None) -> None:
        """Mark a stage as complete with its configuration."""
        if self.is_immutable:
            raise ValueError("Cannot modify an immutable (published) version")
        
        stage_config = StageConfiguration(
            stage_type=stage_type,
            config=config,
            completed_at=completed_at or datetime.utcnow(),
            is_complete=True
        )
        
        if stage_type == "plan":
            self.plan_config = stage_config
        elif stage_type == "bind":
            self.bind_config = stage_config
        elif stage_type == "test":
            self.test_config = stage_config
        elif stage_type == "release":
            self.release_config = stage_config
        else:
            raise ValueError(f"Unknown stage type: {stage_type}")
        
        self.updated_at = datetime.utcnow()
    
    def publish(self, user_id: UUID, release_notes: Optional[str] = None) -> None:
        """Publish this version, making it immutable."""
        if self.status == ProcessVersionStatus.PUBLISHED:
            raise ValueError("Version is already published")
        
        if self.status == ProcessVersionStatus.ARCHIVED:
            raise ValueError("Cannot publish an archived version")
        
        # Validate that all required stages are complete
        required_stages = ["plan", "bind", "test", "release"]
        stage_configs = [self.plan_config, self.bind_config, self.test_config, self.release_config]
        
        for stage_type, stage_config in zip(required_stages, stage_configs):
            if not stage_config or not stage_config.is_complete:
                raise ValueError(f"Stage '{stage_type}' is not complete")
        
        # Ensure test passed
        if not self.test_passed:
            raise ValueError("Cannot publish version that failed tests")
        
        self.status = ProcessVersionStatus.PUBLISHED
        self.published_at = datetime.utcnow()
        self.published_by = user_id
        self.release_notes = release_notes
        self.is_immutable = True
        self.updated_at = datetime.utcnow()
    
    def archive(self) -> None:
        """Archive this version."""
        if self.status == ProcessVersionStatus.PUBLISHED and self.is_immutable:
            raise ValueError("Cannot archive an immutable published version")
        
        self.status = ProcessVersionStatus.ARCHIVED
        self.updated_at = datetime.utcnow()
    
    def add_test_result(self, test_result: Dict[str, Any]) -> None:
        """Add a test result and update test status."""
        self.test_results.append(test_result)
        
        # Update test_passed flag if all tests in this result passed
        if test_result.get("status") == "passed":
            # Check if any test results have failed
            failed_tests = [tr for tr in self.test_results if tr.get("status") == "failed"]
            self.test_passed = len(failed_tests) == 0
        else:
            self.test_passed = False
        
        self.updated_at = datetime.utcnow()
    
    def get_stage_sequence(self) -> List[str]:
        """Get the sequence of stages in order."""
        return ["plan", "bind", "test", "release"]
    
    def get_next_incomplete_stage(self) -> Optional[str]:
        """Get the next incomplete stage in sequence."""
        stages = self.get_stage_sequence()
        stage_configs = [self.plan_config, self.bind_config, self.test_config, self.release_config]
        
        for stage_type, stage_config in zip(stages, stage_configs):
            if not stage_config or not stage_config.is_complete:
                return stage_type
        
        return None  # All stages complete
    
    def get_completed_stages(self) -> List[str]:
        """Get list of completed stage types."""
        completed = []
        stages = self.get_stage_sequence()
        stage_configs = [self.plan_config, self.bind_config, self.test_config, self.release_config]
        
        for stage_type, stage_config in zip(stages, stage_configs):
            if stage_config and stage_config.is_complete:
                completed.append(stage_type)
        
        return completed
    
    def is_stage_complete(self, stage_type: str) -> bool:
        """Check if a specific stage is complete."""
        stage_config = self.get_stage_config(stage_type)
        return stage_config.is_complete if stage_config else False
    
    def get_stage_config(self, stage_type: str) -> Optional[StageConfiguration]:
        """Get configuration for a specific stage."""
        if stage_type == "plan":
            return self.plan_config
        elif stage_type == "bind":
            return self.bind_config
        elif stage_type == "test":
            return self.test_config
        elif stage_type == "release":
            return self.release_config
        return None
    
    def validate_stage_order(self, target_stage: str) -> bool:
        """Validate that target stage can be completed given current progress."""
        stages = self.get_stage_sequence()
        target_index = stages.index(target_stage)
        
        # Check all previous stages are complete
        for i in range(target_index):
            previous_stage = stages[i]
            if not self.is_stage_complete(previous_stage):
                return False
        
        return True
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        return {
            "id": str(self.id),
            "process_id": str(self.process_id) if self.process_id else None,
            "version_number": self.version_number,
            "status": self.status.value,
            "description": self.description,
            "release_notes": self.release_notes,
            "is_immutable": self.is_immutable,
            "test_passed": self.test_passed,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "published_by": str(self.published_by) if self.published_by else None,
            "completed_stages": self.get_completed_stages(),
            "next_incomplete_stage": self.get_next_incomplete_stage(),
        }