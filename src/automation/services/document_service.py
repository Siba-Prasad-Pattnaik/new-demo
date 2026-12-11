"""
Document processing orchestration service.
Handles the full pipeline: classification → extraction → validation → routing.
"""
import logging
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Any, Tuple
from pydantic import BaseModel, Field

from src.automation.services.classification_service import (
    ClassificationService, ClassificationResult, ClassificationLabel
)
from src.automation.services.extraction_service import (
    ExtractionService, ExtractedField, ExtractionResult, FieldType
)
from src.automation.services.validation_service import (
    ValidationService, ValidationResult, ValidationRule
)
from integrations.clients.storage_client import StorageClient, StorageBackend

logger = logging.getLogger(__name__)


class ProcessingOptions(BaseModel):
    """Options for document processing pipeline."""
    skip_extraction: bool = False
    skip_validation: bool = False
    force_review: bool = False
    bypass_routing: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ProcessingStep(BaseModel):
    """Represents a step in the processing pipeline."""
    name: str
    status: str  # "pending", "running", "completed", "failed"
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    result: Optional[Any] = None


class DocumentProcessingResult(BaseModel):
    """Result of the document processing pipeline."""
    document_id: str
    reference_number: str
    processing_status: str  # "pending", "classifying", "extracting", "validating", "routing", "completed", "failed", "requires_review"
    steps: List[ProcessingStep]
    classification_result: Optional[ClassificationResult] = None
    extraction_result: Optional[ExtractionResult] = None
    validation_result: Optional[ValidationResult] = None
    routing_decision: Optional[str] = None
    work_queue_item_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class DocumentService:
    """Orchestrates the document processing pipeline."""
    
    def __init__(
        self,
        classification_service: Optional[ClassificationService] = None,
        extraction_service: Optional[ExtractionService] = None,
        validation_service: Optional[ValidationService] = None,
        storage_client: Optional[StorageClient] = None
    ):
        self.classification_service = classification_service or ClassificationService()
        self.extraction_service = extraction_service or ExtractionService()
        self.validation_service = validation_service or ValidationService()
        self.storage_client = storage_client or StorageClient()
        
        # Pipeline steps in order
        self.pipeline_steps = [
            "classification",
            "extraction",
            "validation",
            "routing"
        ]
    
    def generate_reference_number(self) -> str:
        """Generate unique reference number in format REF-YYYY-NNNNNN."""
        from datetime import datetime
        import random
        
        year = datetime.now().year
        sequence = random.randint(100000, 999999)
        return f"REF-{year}-{sequence}"
    
    def process_document(
        self,
        document_path: str,
        document_type: Optional[str] = None,
        document_name: Optional[str] = None,
        source_channel: str = "upload",
        options: Optional[ProcessingOptions] = None
    ) -> DocumentProcessingResult:
        """
        Process a document through the full pipeline.
        
        Args:
            document_path: Path to the document file
            document_type: Optional explicit document type (e.g., "pdf", "image")
            document_name: Optional document name for reference
            source_channel: Source channel ("email", "upload", "direct")
            options: Processing options
        
        Returns:
            DocumentProcessingResult with all processing results
        """
        opts = options or ProcessingOptions()
        
        # Generate IDs
        document_id = str(uuid.uuid4())
        reference_number = self.generate_reference_number()
        
        # Initialize result
        result = DocumentProcessingResult(
            document_id=document_id,
            reference_number=reference_number,
            processing_status="pending",
            steps=[ProcessingStep(name=step, status="pending") for step in self.pipeline_steps]
        )
        
        logger.info(
            "Starting document processing",
            extra={
                "document_id": document_id,
                "reference_number": reference_number,
                "document_path": document_path,
                "source_channel": source_channel
            }
        )
        
        try:
            # Step 1: Classification
            self._update_step_status(result, "classification", "running")
            result.processing_status = "classifying"
            
            classification_result = self.classification_service.classify_document(
                document_path=document_path,
                document_type=document_type,
                document_name=document_name
            )
            result.classification_result = classification_result
            self._update_step_status(result, "classification", "completed", classification_result)
            
            # Check if we need to route to non-WC queue
            if classification_result.label == ClassificationLabel.NON_WC:
                result.routing_decision = "non_wc_queue"
                result.processing_status = "requires_review"
                logger.info("Document classified as non-WC, routing to separate queue")
                return result
            
            # Step 2: Extraction (skip if requested)
            if not opts.skip_extraction:
                self._update_step_status(result, "extraction", "running")
                result.processing_status = "extracting"
                
                extraction_result = self.extraction_service.extract_fields(
                    document_path=document_path,
                    document_classification=classification_result.label,
                    reference_number=reference_number
                )
                result.extraction_result = extraction_result
                self._update_step_status(result, "extraction", "completed", extraction_result)
            else:
                self._update_step_status(result, "extraction", "skipped")
            
            # Step 3: Validation (skip if requested)
            if not opts.skip_validation and result.extraction_result:
                self._update_step_status(result, "validation", "running")
                result.processing_status = "validating"
                
                validation_result = self.validation_service.validate_extraction(
                    extraction_result=result.extraction_result,
                    document_classification=classification_result.label
                )
                result.validation_result = validation_result
                self._update_step_status(result, "validation", "completed", validation_result)
            else:
                self._update_step_status(result, "validation", "skipped")
            
            # Step 4: Routing decision
            self._update_step_status(result, "routing", "running")
            result.processing_status = "routing"
            
            routing_decision = self._determine_routing(
                classification_result=classification_result,
                extraction_result=result.extraction_result,
                validation_result=result.validation_result,
                force_review=opts.force_review
            )
            result.routing_decision = routing_decision
            
            # Update final status
            if routing_decision == "requires_review":
                result.processing_status = "requires_review"
                # Create WorkQueueItem for review (placeholder - would be implemented in work queue service)
                result.work_queue_item_id = str(uuid.uuid4())
                logger.info(f"Document requires review, created work queue item {result.work_queue_item_id}")
            elif routing_decision == "auto_processing":
                result.processing_status = "completed"
                logger.info("Document processed successfully without review")
            elif routing_decision == "failed":
                result.processing_status = "failed"
                logger.warning("Document processing failed")
            
            self._update_step_status(result, "routing", "completed", routing_decision)
            
            logger.info(
                "Document processing completed",
                extra={
                    "document_id": document_id,
                    "reference_number": reference_number,
                    "processing_status": result.processing_status,
                    "routing_decision": routing_decision
                }
            )
            
        except Exception as e:
            logger.error(
                "Document processing failed",
                extra={
                    "document_id": document_id,
                    "reference_number": reference_number,
                    "error": str(e)
                },
                exc_info=True
            )
            result.processing_status = "failed"
            # Mark all remaining steps as failed
            for step in result.steps:
                if step.status in ["pending", "running"]:
                    step.status = "failed"
                    step.error_message = f"Pipeline failed: {str(e)}"
        
        result.updated_at = datetime.now()
        return result
    
    def _update_step_status(
        self,
        result: DocumentProcessingResult,
        step_name: str,
        status: str,
        step_result: Optional[Any] = None,
        error_message: Optional[str] = None
    ) -> None:
        """Update the status of a specific processing step."""
        for step in result.steps:
            if step.name == step_name:
                step.status = status
                if status == "running":
                    step.started_at = datetime.now()
                elif status in ["completed", "failed", "skipped"]:
                    step.completed_at = datetime.now()
                
                if step_result:
                    step.result = step_result
                
                if error_message:
                    step.error_message = error_message
                break
    
    def _determine_routing(
        self,
        classification_result: ClassificationResult,
        extraction_result: Optional[ExtractionResult],
        validation_result: Optional[ValidationResult],
        force_review: bool = False
    ) -> str:
        """
        Determine routing decision based on processing results.
        
        Returns:
            "auto_processing": Can proceed automatically
            "requires_review": Needs human review
            "failed": Processing failed
        """
        # If classification requires review
        if classification_result.requires_review:
            return "requires_review"
        
        # If extraction requires review
        if extraction_result and extraction_result.requires_review:
            return "requires_review"
        
        # If validation failed
        if validation_result and not validation_result.is_valid:
            # Check if any validation errors are critical
            critical_errors = [
                error for error in validation_result.errors 
                if error.get("severity") == "critical"
            ]
            if critical_errors:
                return "requires_review"
        
        # Force review override
        if force_review:
            return "requires_review"
        
        # Default to auto processing
        return "auto_processing"
    
    def get_document_content(
        self,
        document_path: str,
        max_size_bytes: int = 10 * 1024 * 1024  # 10MB
    ) -> bytes:
        """
        Safely load document content with size limit.
        
        Args:
            document_path: Path to document
            max_size_bytes: Maximum size to load
        
        Returns:
            Document content as bytes
        
        Raises:
            ValueError: If document exceeds size limit
            IOError: If document cannot be read
        """
        import os
        
        # Check file size
        file_size = os.path.getsize(document_path)
        if file_size > max_size_bytes:
            raise ValueError(
                f"Document size {file_size} bytes exceeds limit of {max_size_bytes} bytes"
            )
        
        # Load content
        with open(document_path, "rb") as f:
            content = f.read()
        
        return content
    
    def create_evidence_summary(
        self,
        processing_result: DocumentProcessingResult
    ) -> Dict[str, Any]:
        """Create a summary of evidence for logging/auditing."""
        summary = {
            "document_id": processing_result.document_id,
            "reference_number": processing_result.reference_number,
            "processing_status": processing_result.processing_status,
            "created_at": processing_result.created_at.isoformat(),
            "updated_at": processing_result.updated_at.isoformat(),
            "steps": [
                {
                    "name": step.name,
                    "status": step.status,
                    "started_at": step.started_at.isoformat() if step.started_at else None,
                    "completed_at": step.completed_at.isoformat() if step.completed_at else None,
                    "has_error": step.error_message is not None
                }
                for step in processing_result.steps
            ],
            "classification": {
                "label": processing_result.classification_result.label.value 
                if processing_result.classification_result else None,
                "confidence": processing_result.classification_result.confidence 
                if processing_result.classification_result else None,
                "requires_review": processing_result.classification_result.requires_review 
                if processing_result.classification_result else None
            } if processing_result.classification_result else None,
            "extraction": {
                "total_fields": len(processing_result.extraction_result.fields) 
                if processing_result.extraction_result else None,
                "requires_review": processing_result.extraction_result.requires_review 
                if processing_result.extraction_result else None,
                "overall_confidence": processing_result.extraction_result.overall_confidence 
                if processing_result.extraction_result else None
            } if processing_result.extraction_result else None,
            "validation": {
                "is_valid": processing_result.validation_result.is_valid 
                if processing_result.validation_result else None,
                "total_errors": len(processing_result.validation_result.errors) 
                if processing_result.validation_result else None,
                "critical_errors": len([
                    error for error in processing_result.validation_result.errors 
                    if error.get("severity") == "critical"
                ]) if processing_result.validation_result else None
            } if processing_result.validation_result else None,
            "routing": {
                "decision": processing_result.routing_decision,
                "work_queue_item_id": processing_result.work_queue_item_id
            }
        }
        
        return summary


# Default instance
document_service = DocumentService()