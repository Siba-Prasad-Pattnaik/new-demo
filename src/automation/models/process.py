"""Process and ProcessVersion ORM models."""
import uuid
from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import Column, String, Boolean, ForeignKey, Integer, DateTime, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import BaseModel


class ReleaseMode(PyEnum):
    """Process release mode."""
    PRIVATE = "private"
    SHARED = "shared"


class ProcessVersionStatus(PyEnum):
    """Process version status."""
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class Process(BaseModel):
    """Process model representing an automation workflow."""
    __tablename__ = "processes"
    
    # Existing fields
    name = Column(String(255), nullable=False)
    description = Column(String(1000), nullable=True)
    
    # New fields as per BRD schema gaps
    natural_language_description = Column(String(2000), nullable=True)
    release_mode = Column(String(20), nullable=False, default=ReleaseMode.PRIVATE.value)
    current_version_id = Column(String(36), ForeignKey("process_versions.id", ondelete="SET NULL"), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    
    # Foreign keys
    created_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=False)
    
    # Relationships
    versions = relationship("ProcessVersion", back_populates="process", cascade="all, delete-orphan")
    current_version = relationship("ProcessVersion", foreign_keys=[current_version_id])
    
    # Constraints
    __table_args__ = (
        CheckConstraint(
            f"release_mode IN ('{ReleaseMode.PRIVATE.value}', '{ReleaseMode.SHARED.value}')",
            name="ck_process_release_mode"
        ),
    )


class ProcessVersion(BaseModel):
    """Process version model representing specific versions of a process."""
    __tablename__ = "process_versions"
    
    # New fields as per BRD schema gaps
    version_number = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default=ProcessVersionStatus.DRAFT.value)
    published_at = Column(DateTime(timezone=True), nullable=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    
    # Foreign keys
    process_id = Column(String(36), ForeignKey("processes.id", ondelete="CASCADE"), nullable=False)
    created_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=False)
    
    # Relationships
    process = relationship("Process", back_populates="versions")
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("process_id", "version_number", name="uq_process_version"),
        CheckConstraint(
            f"status IN ('{ProcessVersionStatus.DRAFT.value}', '{ProcessVersionStatus.PUBLISHED.value}', '{ProcessVersionStatus.ARCHIVED.value}')",
            name="ck_process_version_status"
        ),
    )