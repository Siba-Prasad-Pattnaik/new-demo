"""
Template reference models for process automation.

This module defines reference data models used across the automation system:
- InsuranceSegment: Categories of insurance (auto, property, liability, health)
- BusinessArea: Organizational business units (claims, underwriting, customer service)
- FlowType: Types of workflows (intake, adjudication, settlement, appeal)
- ComplexityLevel: Complexity tiers with ordering (basic, standard, complex, advanced)
- ProcessTemplate: Reusable process templates with configuration schemas
"""

from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, DateTime, Text, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from .base import BaseModel
from .process import Process


class InsuranceSegment(BaseModel):
    """
    Reference table for insurance segments/categories.
    
    Attributes:
        id: Primary key UUID
        name: Name of the insurance segment (e.g., 'Auto', 'Property', 'Liability')
        description: Detailed description of the segment
        is_active: Whether this segment is active/enabled
        created_at: Timestamp when the record was created
        updated_at: Timestamp when the record was last updated
    """
    __tablename__ = "insurance_segments"

    name = Column(String(100), nullable=False, unique=True, index=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    
    # Relationships
    process_templates = relationship("ProcessTemplate", back_populates="insurance_segment")


class BusinessArea(BaseModel):
    """
    Reference table for business areas/organizational units.
    
    Attributes:
        id: Primary key UUID
        name: Name of the business area (e.g., 'Claims', 'Underwriting', 'Customer Service')
        description: Detailed description of the business area
        is_active: Whether this business area is active/enabled
        created_at: Timestamp when the record was created
        updated_at: Timestamp when the record was last updated
    """
    __tablename__ = "business_areas"

    name = Column(String(100), nullable=False, unique=True, index=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    
    # Relationships
    process_templates = relationship("ProcessTemplate", back_populates="business_area")


class FlowType(BaseModel):
    """
    Reference table for workflow/process flow types.
    
    Attributes:
        id: Primary key UUID
        name: Name of the flow type (e.g., 'Intake', 'Adjudication', 'Settlement', 'Appeal')
        description: Detailed description of the flow type
        is_active: Whether this flow type is active/enabled
        created_at: Timestamp when the record was created
        updated_at: Timestamp when the record was last updated
    """
    __tablename__ = "flow_types"

    name = Column(String(100), nullable=False, unique=True, index=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    
    # Relationships
    process_templates = relationship("ProcessTemplate", back_populates="flow_type")


class ComplexityLevel(BaseModel):
    """
    Reference table for process complexity levels with ordering.
    
    Attributes:
        id: Primary key UUID
        name: Name of the complexity level (e.g., 'Basic', 'Standard', 'Complex', 'Advanced')
        description: Detailed description of the complexity level
        level_order: Integer indicating order/priority (lower = simpler/basic, higher = more complex)
        is_active: Whether this complexity level is active/enabled
        created_at: Timestamp when the record was created
        updated_at: Timestamp when the record was last updated
    """
    __tablename__ = "complexity_levels"
    
    name = Column(String(100), nullable=False, unique=True, index=True)
    description = Column(Text, nullable=True)
    level_order = Column(Integer, nullable=False, index=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    
    # Relationships
    process_templates = relationship("ProcessTemplate", back_populates="complexity_level")
    
    # Check constraint for level_order
    __table_args__ = (
        CheckConstraint('level_order >= 0', name='ck_complexity_level_order_non_negative'),
    )


class ProcessTemplate(BaseModel):
    """
    Reusable process templates with configuration schemas.
    
    Attributes:
        id: Primary key UUID
        name: Name of the template
        description: Detailed description of the template
        insurance_segment_id: Foreign key to InsuranceSegment
        business_area_id: Foreign key to BusinessArea
        flow_type_id: Foreign key to FlowType
        complexity_level_id: Foreign key to ComplexityLevel
        configuration_schema: JSON schema defining template configuration structure
        is_active: Whether this template is active/enabled
        version: Template version number
        created_by_user_id: UUID of user who created the template
        created_at: Timestamp when the template was created
        updated_at: Timestamp when the template was last updated
    """
    __tablename__ = "process_templates"

    name = Column(String(200), nullable=False, index=True)
    description = Column(Text, nullable=True)
    
    # Foreign keys to reference tables
    insurance_segment_id = Column(String(36), ForeignKey("insurance_segments.id", ondelete="RESTRICT"), nullable=False)
    business_area_id = Column(String(36), ForeignKey("business_areas.id", ondelete="RESTRICT"), nullable=False)
    flow_type_id = Column(String(36), ForeignKey("flow_types.id", ondelete="RESTRICT"), nullable=False)
    complexity_level_id = Column(String(36), ForeignKey("complexity_levels.id", ondelete="RESTRICT"), nullable=False)
    
    # Template configuration
    configuration_schema = Column(JSONB, nullable=True)  # JSON schema for template configuration
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    version = Column(Integer, nullable=False, default=1)
    
    # Relationships
    insurance_segment = relationship("InsuranceSegment", back_populates="process_templates")
    business_area = relationship("BusinessArea", back_populates="process_templates")
    flow_type = relationship("FlowType", back_populates="process_templates")
    complexity_level = relationship("ComplexityLevel", back_populates="process_templates")
    
    # Processes using this template (optional)
    processes = relationship("Process", back_populates="template")