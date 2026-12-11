"""
SQLAlchemy Template Repository Implementation
"""

import asyncio
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone

from sqlalchemy import select, and_, or_, func, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from ...models.template import Template
from ...schemas.template import TemplateCreate, TemplateUpdate
from ..interfaces import TemplateRepository


class SQLAlchemyTemplateRepository(TemplateRepository):
    """SQLAlchemy implementation of TemplateRepository"""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def create(self, template_data: TemplateCreate) -> Template:
        """Create a new template"""
        template = Template(**template_data.model_dump(exclude_unset=True))
        self.session.add(template)
        await self.session.commit()
        await self.session.refresh(template)
        return template
    
    async def get_by_id(self, template_id: int) -> Optional[Template]:
        """Get template by ID"""
        stmt = select(Template).where(Template.id == template_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_by_name(self, name: str) -> Optional[Template]:
        """Get template by name (case-insensitive)"""
        stmt = select(Template).where(func.lower(Template.name) == func.lower(name))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_by_slug(self, slug: str) -> Optional[Template]:
        """Get template by slug"""
        stmt = select(Template).where(Template.slug == slug)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def update(self, template_id: int, template_data: TemplateUpdate) -> Optional[Template]:
        """Update an existing template"""
        stmt = select(Template).where(Template.id == template_id)
        result = await self.session.execute(stmt)
        template = result.scalar_one_or_none()
        
        if not template:
            return None
        
        update_data = template_data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(template, field, value)
        
        template.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(template)
        return template
    
    async def delete(self, template_id: int) -> bool:
        """Delete a template"""
        stmt = select(Template).where(Template.id == template_id)
        result = await self.session.execute(stmt)
        template = result.scalar_one_or_none()
        
        if not template:
            return False
        
        await self.session.delete(template)
        await self.session.commit()
        return True
    
    async def list_all(self, include_inactive: bool = False) -> List[Template]:
        """List all templates"""
        stmt = select(Template)
        if not include_inactive:
            stmt = stmt.where(Template.is_active == True)
        stmt = stmt.order_by(Template.name)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
    
    async def list_by_filters(
        self,
        insurance_segment: Optional[str] = None,
        business_area: Optional[str] = None,
        flow_type: Optional[str] = None,
        complexity: Optional[str] = None,
        include_inactive: bool = False,
        offset: int = 0,
        limit: int = 100
    ) -> List[Template]:
        """
        List templates with four-dimension filtering
        
        Args:
            insurance_segment: Filter by insurance segment
            business_area: Filter by business area
            flow_type: Filter by flow type
            complexity: Filter by complexity level
            include_inactive: Include inactive templates
            offset: Pagination offset
            limit: Pagination limit
            
        Returns:
            List of templates matching filters
        """
        conditions = []
        
        if insurance_segment:
            conditions.append(Template.insurance_segment == insurance_segment)
        
        if business_area:
            conditions.append(Template.business_area == business_area)
        
        if flow_type:
            conditions.append(Template.flow_type == flow_type)
        
        if complexity:
            conditions.append(Template.complexity == complexity)
        
        if not include_inactive:
            conditions.append(Template.is_active == True)
        
        stmt = select(Template)
        if conditions:
            stmt = stmt.where(and_(*conditions))
        
        stmt = stmt.order_by(Template.name).offset(offset).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
    
    async def count_by_filters(
        self,
        insurance_segment: Optional[str] = None,
        business_area: Optional[str] = None,
        flow_type: Optional[str] = None,
        complexity: Optional[str] = None,
        include_inactive: bool = False
    ) -> int:
        """Count templates matching filter criteria"""
        conditions = []
        
        if insurance_segment:
            conditions.append(Template.insurance_segment == insurance_segment)
        
        if business_area:
            conditions.append(Template.business_area == business_area)
        
        if flow_type:
            conditions.append(Template.flow_type == flow_type)
        
        if complexity:
            conditions.append(Template.complexity == complexity)
        
        if not include_inactive:
            conditions.append(Template.is_active == True)
        
        stmt = select(func.count(Template.id))
        if conditions:
            stmt = stmt.where(and_(*conditions))
        
        result = await self.session.execute(stmt)
        return result.scalar_one()
    
    async def get_usage_stats(self, template_id: int) -> Dict[str, Any]:
        """Get usage statistics for a template"""
        # This would typically join with process tables to count usage
        # For now, returning placeholder stats
        return {
            "process_count": 0,
            "active_processes": 0,
            "last_used": None
        }
    
    async def bulk_update_status(self, template_ids: List[int], is_active: bool) -> int:
        """Bulk update template active status"""
        if not template_ids:
            return 0
        
        stmt = (
            Template.__table__
            .update()
            .where(Template.id.in_(template_ids))
            .values(is_active=is_active, updated_at=datetime.now(timezone.utc))
        )
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount