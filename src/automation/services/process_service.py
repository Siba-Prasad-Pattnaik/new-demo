"""
Process Service
Handles process lifecycle including creation from templates, version cloning, archiving, and comparison.
"""

from typing import Optional, Dict, Any, List
from datetime import datetime
from uuid import UUID

from core.exceptions import (
    NotFoundError,
    ValidationError,
    TemplateInactiveError
)
from domain.entities.process import Process, ProcessStatus
from domain.entities.process_version import ProcessVersion, ProcessVersionStatus


class ProcessService:
    """Service for managing processes and their versions."""

    def __init__(
        self, 
        process_repository,
        process_version_repository,
        template_service=None,
        process_config_service=None
    ):
        self.process_repo = process_repository
        self.process_version_repo = process_version_repository
        self.template_service = template_service
        self.process_config_service = process_config_service

    def create_from_template(
        self,
        template_id: UUID,
        name: str,
        description: Optional[str] = None,
        created_by: Optional[UUID] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Process:
        """
        Create a new process from a template.
        
        Args:
            template_id: ID of the template to use
            name: Name of the new process
            description: Optional description
            created_by: User ID creating the process
            metadata: Additional metadata
            
        Returns:
            Created process with initial version
            
        Raises:
            TemplateInactiveError: If template is inactive
            NotFoundError: If template not found
            ValidationError: If input validation fails
        """
        if not self.template_service:
            raise ValueError("Template service not configured")
        
        # Get template and validate it's active
        template = self.template_service.get_template(template_id)
        if not template:
            raise NotFoundError(f"Template {template_id} not found")
        
        if not template.is_active:
            raise TemplateInactiveError(f"Template {template_id} is inactive")
        
        # Create process
        process = Process(
            name=name,
            description=description,
            created_by=created_by,
            status=ProcessStatus.DRAFT,
            template_id=template_id,
            metadata=metadata or {}
        )
        
        # Create initial version from template
        initial_version = ProcessVersion.create_new_version(
            process_id=process.id,
            base_version=None
        )
        
        # Apply template configuration to version
        if hasattr(template, 'default_config'):
            initial_version.plan_config = template.default_config.get("plan")
            initial_version.bind_config = template.default_config.get("bind")
            initial_version.test_config = template.default_config.get("test")
            initial_version.release_config = template.default_config.get("release")
        
        # Save process and version
        saved_process = self.process_repo.save(process)
        saved_version = self.process_version_repo.save(initial_version)
        
        # Update process with version reference
        saved_process.current_version_id = saved_version.id
        saved_process = self.process_repo.save(saved_process)
        
        return saved_process

    def create_from_natural_language(
        self,
        natural_language_description: str,
        name: str,
        created_by: Optional[UUID] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Process:
        """
        Create a new process from natural language description using AI suggestions.
        
        Args:
            natural_language_description: Natural language description of the process
            name: Name of the new process
            created_by: User ID creating the process
            metadata: Additional metadata
            
        Returns:
            Created process with AI-suggested configuration
            
        Raises:
            ValidationError: If input validation fails
        """
        # Create process
        process = Process(
            name=name,
            description=f"Created from natural language: {natural_language_description[:100]}...",
            created_by=created_by,
            status=ProcessStatus.DRAFT,
            natural_language_description=natural_language_description,
            metadata=metadata or {}
        )
        
        # Create initial version
        initial_version = ProcessVersion.create_new_version(
            process_id=process.id,
            base_version=None
        )
        
        # TODO: Use AI service to generate initial configuration based on natural language
        # This would involve calling an AI suggestion service
        
        # Save process and version
        saved_process = self.process_repo.save(process)
        saved_version = self.process_version_repo.save(initial_version)
        
        # Update process with version reference
        saved_process.current_version_id = saved_version.id
        saved_process = self.process_repo.save(saved_process)
        
        return saved_process

    def copy_from_version(
        self,
        source_version_id: UUID,
        name: Optional[str] = None,
        description: Optional[str] = None,
        created_by: Optional[UUID] = None
    ) -> Process:
        """
        Create a new process by copying configuration from an existing version.
        
        Args:
            source_version_id: ID of the version to copy from
            name: Optional new name (uses source process name if not provided)
            description: Optional new description
            created_by: User ID creating the new process
            
        Returns:
            New process with copied configuration
            
        Raises:
            NotFoundError: If source version not found
            ValidationError: If source version cannot be copied
        """
        # Get source version
        source_version = self.process_version_repo.get_by_id(source_version_id)
        if not source_version:
            raise NotFoundError(f"Source version {source_version_id} not found")
        
        # Get source process
        source_process = self.process_repo.get_by_id(source_version.process_id)
        if not source_process:
            raise NotFoundError(f"Source process {source_version.process_id} not found")
        
        # Check if source version can be copied
        if source_version.status == ProcessVersionStatus.ARCHIVED:
            raise ValidationError("Cannot copy from archived version")
        
        # Create new process
        new_process = Process(
            name=name or f"{source_process.name} (Copy)",
            description=description or source_process.description,
            created_by=created_by,
            status=ProcessStatus.DRAFT,
            template_id=source_process.template_id,
            metadata=source_process.metadata.copy()
        )
        
        # Create new version by copying from source
        new_version = ProcessVersion.create_new_version(
            process_id=new_process.id,
            base_version=source_version
        )
        
        # Save process and version
        saved_process = self.process_repo.save(new_process)
        saved_version = self.process_version_repo.save(new_version)
        
        # Update process with version reference
        saved_process.current_version_id = saved_version.id
        saved_process = self.process_repo.save(saved_process)
        
        return saved_process

    def archive(
        self,
        process_id: UUID,
        archived_by: Optional[UUID] = None
    ) -> Process:
        """
        Archive a process (soft delete).
        
        Archived processes cannot have new evidence added but remain visible.
        
        Args:
            process_id: ID of the process to archive
            archived_by: User ID archiving the process
            
        Returns:
            Archived process
            
        Raises:
            NotFoundError: If process not found
            ValidationError: If process cannot be archived
        """
        process = self.process_repo.get_by_id(process_id)
        if not process:
            raise NotFoundError(f"Process {process_id} not found")
        
        # Check if process can be archived
        if process.status == ProcessStatus.ARCHIVED:
            raise ValidationError(f"Process {process_id} is already archived")
        
        # Archive process
        process.archive(archived_by)
        
        # Archive all versions of the process
        versions = self.process_version_repo.get_by_process_id(process_id)
        for version in versions:
            if version.status != ProcessVersionStatus.PUBLISHED:
                version.archive()
                self.process_version_repo.save(version)
        
        saved_process = self.process_repo.save(process)
        return saved_process

    def compare_versions(
        self,
        version_a_id: UUID,
        version_b_id: UUID,
        include_config_details: bool = False
    ) -> Dict[str, Any]:
        """
        Generate semantic diff between two process versions.
        
        Args:
            version_a_id: First version ID
            version_b_id: Second version ID
            include_config_details: Whether to include detailed configuration diffs
            
        Returns:
            Dictionary with comparison results
            
        Raises:
            NotFoundError: If either version not found
            ValidationError: If versions cannot be compared
        """
        version_a = self.process_version_repo.get_by_id(version_a_id)
        if not version_a:
            raise NotFoundError(f"Version {version_a_id} not found")
        
        version_b = self.process_version_repo.get_by_id(version_b_id)
        if not version_b:
            raise NotFoundError(f"Version {version_b_id} not found")
        
        # Check if versions belong to same process
        if version_a.process_id != version_b.process_id:
            raise ValidationError("Versions belong to different processes")
        
        comparison = {
            "version_a": {
                "id": str(version_a_id),
                "version_number": version_a.version_number,
                "status": version_a.status.value,
                "description": version_a.description
            },
            "version_b": {
                "id": str(version_b_id),
                "version_number": version_b.version_number,
                "status": version_b.status.value,
                "description": version_b.description
            },
            "differences": []
        }
        
        # Compare basic metadata
        if version_a.description != version_b.description:
            comparison["differences"].append({
                "field": "description",
                "type": "text_change",
                "old_value": version_a.description,
                "new_value": version_b.description
            })
        
        if version_a.release_notes != version_b.release_notes:
            comparison["differences"].append({
                "field": "release_notes",
                "type": "text_change",
                "old_value": version_a.release_notes,
                "new_value": version_b.release_notes
            })
        
        # Compare stage completion status
        stage_types = ["plan", "bind", "test", "release"]
        for stage_type in stage_types:
            stage_a_complete = version_a.is_stage_complete(stage_type)
            stage_b_complete = version_b.is_stage_complete(stage_type)
            
            if stage_a_complete != stage_b_complete:
                comparison["differences"].append({
                    "field": f"stage_{stage_type}_complete",
                    "type": "status_change",
                    "old_value": stage_a_complete,
                    "new_value": stage_b_complete
                })
        
        # Compare test results
        test_passed_diff = version_a.test_passed != version_b.test_passed
        test_count_diff = len(version_a.test_results) != len(version_b.test_results)
        
        if test_passed_diff or test_count_diff:
            comparison["differences"].append({
                "field": "test_results",
                "type": "test_results_change",
                "details": {
                    "test_passed_changed": test_passed_diff,
                    "test_count_changed": test_count_diff,
                    "version_a_test_count": len(version_a.test_results),
                    "version_b_test_count": len(version_b.test_results)
                }
            })
        
        # Include detailed configuration diffs if requested
        if include_config_details:
            config_diffs = []
            
            for stage_type in stage_types:
                config_a = version_a.get_stage_config(stage_type)
                config_b = version_b.get_stage_config(stage_type)
                
                if config_a and config_b:
                    # Compare configuration dictionaries
                    if config_a.config != config_b.config:
                        config_diffs.append({
                            "stage": stage_type,
                            "type": "config_change",
                            "differences": self._deep_compare_dicts(
                                config_a.config,
                                config_b.config
                            )
                        })
            
            if config_diffs:
                comparison["config_differences"] = config_diffs
        
        return comparison

    def _deep_compare_dicts(
        self,
        dict_a: Dict[str, Any],
        dict_b: Dict[str, Any],
        path: str = ""
    ) -> List[Dict[str, Any]]:
        """Recursively compare two dictionaries and return differences."""
        diffs = []
        all_keys = set(dict_a.keys()) | set(dict_b.keys())
        
        for key in sorted(all_keys):
            current_path = f"{path}.{key}" if path else key
            
            if key in dict_a and key in dict_b:
                val_a = dict_a[key]
                val_b = dict_b[key]
                
                if isinstance(val_a, dict) and isinstance(val_b, dict):
                    # Recurse for nested dictionaries
                    nested_diffs = self._deep_compare_dicts(val_a, val_b, current_path)
                    diffs.extend(nested_diffs)
                elif val_a != val_b:
                    diffs.append({
                        "path": current_path,
                        "type": "value_change",
                        "old_value": val_a,
                        "new_value": val_b
                    })
            elif key in dict_a:
                # Key removed in dict_b
                diffs.append({
                    "path": current_path,
                    "type": "removed",
                    "old_value": dict_a[key],
                    "new_value": None
                })
            else:
                # Key added in dict_b
                diffs.append({
                    "path": current_path,
                    "type": "added",
                    "old_value": None,
                    "new_value": dict_b[key]
                })
        
        return diffs

    def get_process_with_versions(
        self,
        process_id: UUID,
        include_archived: bool = False
    ) -> Dict[str, Any]:
        """
        Get a process with all its versions and summary information.
        
        Args:
            process_id: ID of the process
            include_archived: Whether to include archived versions
            
        Returns:
            Dictionary with process details and versions
            
        Raises:
            NotFoundError: If process not found
        """
        process = self.process_repo.get_by_id(process_id)
        if not process:
            raise NotFoundError(f"Process {process_id} not found")
        
        versions = self.process_version_repo.get_by_process_id(process_id)
        
        # Filter versions if needed
        if not include_archived:
            versions = [v for v in versions if v.status != ProcessVersionStatus.ARCHIVED]
        
        # Sort versions by version number
        versions.sort(key=lambda v: v.version_number, reverse=True)
        
        # Calculate metrics summary
        metrics_summary = self._calculate_process_metrics(process_id, versions)
        
        return {
            "process": process.to_dict(),
            "versions": [v.to_dict() for v in versions],
            "metrics_summary": metrics_summary,
            "current_version": process.current_version_id
        }

    def _calculate_process_metrics(
        self,
        process_id: UUID,
        versions: List[ProcessVersion]
    ) -> Dict[str, Any]:
        """Calculate metrics summary for a process."""
        total_versions = len(versions)
        published_versions = len([v for v in versions if v.status == ProcessVersionStatus.PUBLISHED])
        draft_versions = len([v for v in versions if v.status == ProcessVersionStatus.DRAFT])
        archived_versions = len([v for v in versions if v.status == ProcessVersionStatus.ARCHIVED])
        
        # Count completed stages across all versions
        total_stages_completed = 0
        for version in versions:
            total_stages_completed += len(version.get_completed_stages())
        
        # Calculate average stages per version
        avg_stages_per_version = (
            total_stages_completed / total_versions 
            if total_versions > 0 else 0
        )
        
        # Count successful tests
        successful_tests = sum(
            1 for v in versions 
            if v.test_passed and v.test_results
        )
        
        return {
            "total_versions": total_versions,
            "published_versions": published_versions,
            "draft_versions": draft_versions,
            "archived_versions": archived_versions,
            "total_stages_completed": total_stages_completed,
            "average_stages_per_version": round(avg_stages_per_version, 2),
            "successful_test_rate": round(successful_tests / total_versions, 2) if total_versions > 0 else 0
        }

    def list_processes(
        self,
        status_filter: Optional[ProcessStatus] = None,
        created_by: Optional[UUID] = None,
        template_id: Optional[UUID] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[Process]:
        """
        List processes with filtering options.
        
        Args:
            status_filter: Filter by process status
            created_by: Filter by creator
            template_id: Filter by template
            limit: Maximum number of results
            offset: Pagination offset
            
        Returns:
            List of processes
        """
        filters = {}
        
        if status_filter:
            filters["status"] = status_filter
        
        if created_by:
            filters["created_by"] = created_by
        
        if template_id:
            filters["template_id"] = template_id
        
        return self.process_repo.find_all(
            filters=filters,
            limit=limit,
            offset=offset,
            order_by="created_at:desc"
        )

    def update_process(
        self,
        process_id: UUID,
        updates: Dict[str, Any],
        updated_by: Optional[UUID] = None
    ) -> Process:
        """
        Update process metadata.
        
        Args:
            process_id: ID of the process to update
            updates: Dictionary of updates
            updated_by: User ID making the update
            
        Returns:
            Updated process
            
        Raises:
            NotFoundError: If process not found
            ValidationError: If updates are invalid
        """
        process = self.process_repo.get_by_id(process_id)
        if not process:
            raise NotFoundError(f"Process {process_id} not found")
        
        # Validate updates
        allowed_updates = {"name", "description", "metadata"}
        invalid_fields = set(updates.keys()) - allowed_updates
        
        if invalid_fields:
            raise ValidationError(
                f"Cannot update fields: {invalid_fields}. Allowed: {allowed_updates}"
            )
        
        # Apply updates
        if "name" in updates:
            process.name = updates["name"]
        
        if "description" in updates:
            process.description = updates["description"]
        
        if "metadata" in updates:
            # Merge metadata instead of replacing
            process.metadata.update(updates["metadata"])
        
        process.updated_at = datetime.utcnow()
        process.updated_by = updated_by
        
        saved_process = self.process_repo.save(process)
        return saved_process