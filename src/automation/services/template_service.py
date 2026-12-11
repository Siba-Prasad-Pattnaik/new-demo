"""
Template Service
Handles template management with four-dimension filtering and instantiation.
"""

from typing import Optional, Dict, Any, List
from datetime import datetime
from uuid import UUID
from enum import Enum

from core.exceptions import (
    NotFoundError,
    ValidationError,
    TemplateInactiveError
)


class TemplateCategory(str, Enum):
    """Template categories for filtering."""
    CLAIMS_PROCESSING = "claims_processing"
    UNDERWRITING = "underwriting"
    CLAIMS_INTAKE = "claims_intake"
    RISK_ASSESSMENT = "risk_assessment"
    CUSTOM = "custom"


class TemplateComplexity(str, Enum):
    """Template complexity levels."""
    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"
    ENTERPRISE = "enterprise"


class TemplateUseCase(str, Enum):
    """Template use cases."""
    NEW_POLICY = "new_policy"
    POLICY_RENEWAL = "policy_renewal"
    CLAIM_SUBMISSION = "claim_submission"
    CLAIM_ADJUDICATION = "claim_adjudication"
    RISK_EVALUATION = "risk_evaluation"


class TemplateStatus(str, Enum):
    """Template status."""
    DRAFT = "draft"
    ACTIVE = "active"
    INACTIVE = "inactive"
    ARCHIVED = "archived"


class ProcessTemplate:
    """Process template entity."""
    
    def __init__(
        self,
        id: UUID,
        name: str,
        description: str,
        category: TemplateCategory,
        complexity: TemplateComplexity,
        use_case: TemplateUseCase,
        industry: str,
        status: TemplateStatus = TemplateStatus.DRAFT,
        is_active: bool = True,
        default_config: Optional[Dict[str, Any]] = None,
        version: int = 1,
        created_by: Optional[UUID] = None,
        created_at: Optional[datetime] = None,
        updated_at: Optional[datetime] = None,
        metadata: Optional[Dict[str, Any]] = None
    ):
        self.id = id
        self.name = name
        self.description = description
        self.category = category
        self.complexity = complexity
        self.use_case = use_case
        self.industry = industry
        self.status = status
        self.is_active = is_active
        self.default_config = default_config or {}
        self.version = version
        self.created_by = created_by
        self.created_at = created_at or datetime.utcnow()
        self.updated_at = updated_at or datetime.utcnow()
        self.metadata = metadata or {}
    
    def activate(self) -> None:
        """Activate the template."""
        if self.status == TemplateStatus.ARCHIVED:
            raise ValidationError("Cannot activate an archived template")
        
        self.status = TemplateStatus.ACTIVE
        self.is_active = True
        self.updated_at = datetime.utcnow()
    
    def deactivate(self) -> None:
        """Deactivate the template."""
        self.status = TemplateStatus.INACTIVE
        self.is_active = False
        self.updated_at = datetime.utcnow()
    
    def archive(self) -> None:
        """Archive the template."""
        self.status = TemplateStatus.ARCHIVED
        self.is_active = False
        self.updated_at = datetime.utcnow()
    
    def update_default_config(self, config: Dict[str, Any]) -> None:
        """Update the default configuration."""
        self.default_config = config
        self.updated_at = datetime.utcnow()
    
    def increment_version(self) -> None:
        """Increment template version."""
        self.version += 1
        self.updated_at = datetime.utcnow()
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        return {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "category": self.category.value,
            "complexity": self.complexity.value,
            "use_case": self.use_case.value,
            "industry": self.industry,
            "status": self.status.value,
            "is_active": self.is_active,
            "version": self.version,
            "created_by": str(self.created_by) if self.created_by else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "has_default_config": len(self.default_config) > 0 if self.default_config else False
        }


class TemplateService:
    """Service for managing process templates with four-dimension filtering."""
    
    def __init__(self, template_repository):
        self.template_repo = template_repository
    
    def create_template(
        self,
        name: str,
        description: str,
        category: TemplateCategory,
        complexity: TemplateComplexity,
        use_case: TemplateUseCase,
        industry: str,
        created_by: Optional[UUID] = None,
        default_config: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> ProcessTemplate:
        """
        Create a new process template.
        
        Args:
            name: Template name
            description: Template description
            category: Template category
            complexity: Template complexity level
            use_case: Template use case
            industry: Industry/domain
            created_by: User ID creating the template
            default_config: Default configuration for processes created from this template
            metadata: Additional metadata
            
        Returns:
            Created template
            
        Raises:
            ValidationError: If input validation fails
        """
        # Validate inputs
        if not name or len(name.strip()) == 0:
            raise ValidationError("Template name is required")
        
        if not description or len(description.strip()) == 0:
            raise ValidationError("Template description is required")
        
        if not industry or len(industry.strip()) == 0:
            raise ValidationError("Industry/domain is required")
        
        # Create template
        template = ProcessTemplate(
            id=UUID(int=hash(f"{name}{description}{datetime.utcnow().timestamp()}")),
            name=name.strip(),
            description=description.strip(),
            category=category,
            complexity=complexity,
            use_case=use_case,
            industry=industry.strip(),
            status=TemplateStatus.DRAFT,
            is_active=False,  # Draft templates are inactive by default
            default_config=default_config or {},
            created_by=created_by,
            metadata=metadata or {}
        )
        
        saved_template = self.template_repo.save(template)
        return saved_template
    
    def get_template(self, template_id: UUID) -> Optional[ProcessTemplate]:
        """
        Get a template by ID.
        
        Args:
            template_id: Template ID
            
        Returns:
            Template if found, None otherwise
        """
        return self.template_repo.get_by_id(template_id)
    
    def filter_templates(
        self,
        category: Optional[TemplateCategory] = None,
        complexity: Optional[TemplateComplexity] = None,
        use_case: Optional[TemplateUseCase] = None,
        industry: Optional[str] = None,
        status: Optional[TemplateStatus] = None,
        is_active: Optional[bool] = None,
        search_query: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[ProcessTemplate]:
        """
        Filter templates using four-dimension filtering (category, complexity, use_case, industry).
        
        Args:
            category: Filter by category
            complexity: Filter by complexity
            use_case: Filter by use case
            industry: Filter by industry/domain
            status: Filter by status
            is_active: Filter by active status
            search_query: Search in name and description
            limit: Maximum number of results
            offset: Pagination offset
            
        Returns:
            List of matching templates
        """
        filters = {}
        
        if category:
            filters["category"] = category
        
        if complexity:
            filters["complexity"] = complexity
        
        if use_case:
            filters["use_case"] = use_case
        
        if industry:
            filters["industry"] = industry
        
        if status:
            filters["status"] = status
        
        if is_active is not None:
            filters["is_active"] = is_active
        
        return self.template_repo.find_all(
            filters=filters,
            limit=limit,
            offset=offset,
            order_by="name:asc"
        )
    
    def activate_template(self, template_id: UUID) -> ProcessTemplate:
        """
        Activate a template.
        
        Args:
            template_id: Template ID
            
        Returns:
            Activated template
            
        Raises:
            NotFoundError: If template not found
            ValidationError: If template cannot be activated
        """
        template = self.template_repo.get_by_id(template_id)
        if not template:
            raise NotFoundError(f"Template {template_id} not found")
        
        template.activate()
        saved_template = self.template_repo.save(template)
        return saved_template
    
    def deactivate_template(self, template_id: UUID) -> ProcessTemplate:
        """
        Deactivate a template.
        
        Args:
            template_id: Template ID
            
        Returns:
            Deactivated template
            
        Raises:
            NotFoundError: If template not found
        """
        template = self.template_repo.get_by_id(template_id)
        if not template:
            raise NotFoundError(f"Template {template_id} not found")
        
        template.deactivate()
        saved_template = self.template_repo.save(template)
        return saved_template
    
    def archive_template(self, template_id: UUID) -> ProcessTemplate:
        """
        Archive a template.
        
        Args:
            template_id: Template ID
            
        Returns:
            Archived template
            
        Raises:
            NotFoundError: If template not found
        """
        template = self.template_repo.get_by_id(template_id)
        if not template:
            raise NotFoundError(f"Template {template_id} not found")
        
        template.archive()
        saved_template = self.template_repo.save(template)
        return saved_template
    
    def update_template_config(
        self,
        template_id: UUID,
        config: Dict[str, Any]
    ) -> ProcessTemplate:
        """
        Update template default configuration.
        
        Args:
            template_id: Template ID
            config: New default configuration
            
        Returns:
            Updated template
            
        Raises:
            NotFoundError: If template not found
            ValidationError: If configuration is invalid
        """
        template = self.template_repo.get_by_id(template_id)
        if not template:
            raise NotFoundError(f"Template {template_id} not found")
        
        # Validate configuration
        if not isinstance(config, dict):
            raise ValidationError("Configuration must be a dictionary")
        
        template.update_default_config(config)
        template.increment_version()
        
        saved_template = self.template_repo.save(template)
        return saved_template
    
    def instantiate_template(
        self,
        template_id: UUID,
        customization_overrides: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Instantiate a template with optional customizations.
        
        Args:
            template_id: Template ID
            customization_overrides: Optional customization overrides
            
        Returns:
            Instantiated process configuration
            
        Raises:
            NotFoundError: If template not found
            TemplateInactiveError: If template is inactive
        """
        template = self.template_repo.get_by_id(template_id)
        if not template:
            raise NotFoundError(f"Template {template_id} not found")
        
        # Reject inactive templates
        if not template.is_active:
            raise TemplateInactiveError(f"Template {template_id} is inactive")
        
        # Start with default configuration
        instantiated_config = template.default_config.copy() if template.default_config else {}
        
        # Apply customizations if provided
        if customization_overrides:
            # Deep merge customization overrides
            self._deep_merge(instantiated_config, customization_overrides)
        
        # Add template metadata
        instantiated_config["template_metadata"] = {
            "template_id": str(template_id),
            "template_name": template.name,
            "template_version": template.version,
            "instantiated_at": datetime.utcnow().isoformat()
        }
        
        return instantiated_config
    
    def _deep_merge(self, target: Dict[str, Any], source: Dict[str, Any]) -> None:
        """Deep merge source dictionary into target dictionary."""
        for key, value in source.items():
            if key in target and isinstance(target[key], dict) and isinstance(value, dict):
                self._deep_merge(target[key], value)
            else:
                target[key] = value
    
    def get_template_statistics(self) -> Dict[str, Any]:
        """
        Get template usage statistics.
        
        Returns:
            Template statistics
        """
        all_templates = self.template_repo.find_all({}, limit=1000)
        
        stats = {
            "total_templates": len(all_templates),
            "by_category": {},
            "by_complexity": {},
            "by_status": {},
            "by_industry": {},
            "active_templates": 0,
            "inactive_templates": 0
        }
        
        for template in all_templates:
            # Category stats
            cat_key = template.category.value
            stats["by_category"][cat_key] = stats["by_category"].get(cat_key, 0) + 1
            
            # Complexity stats
            comp_key = template.complexity.value
            stats["by_complexity"][comp_key] = stats["by_complexity"].get(comp_key, 0) + 1
            
            # Status stats
            status_key = template.status.value
            stats["by_status"][status_key] = stats["by_status"].get(status_key, 0) + 1
            
            # Industry stats
            industry_key = template.industry
            stats["by_industry"][industry_key] = stats["by_industry"].get(industry_key, 0) + 1
            
            # Active/inactive counts
            if template.is_active:
                stats["active_templates"] += 1
            else:
                stats["inactive_templates"] += 1
        
        return stats