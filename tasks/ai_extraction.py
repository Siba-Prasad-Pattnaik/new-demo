"""
AI Extraction Task Module

This module provides Celery tasks for AI-powered document extraction with confidence threshold
validation and review flagging based on BRD requirements.
"""

import logging
import traceback
from typing import Dict, List, Any, Optional
from decimal import Decimal
from datetime import datetime

from celery import Task
from celery.exceptions import MaxRetriesExceededError
import httpx

from src.automation.services.extraction_service import (
    ExtractionService,
    ExtractionResult,
    ExtractedField,
    FieldType
)
from src.automation.services.validation_service import ValidationService
from src.automation.services.document_service import DocumentService
from src.automation.models import EvidenceRecord
from src.automation.repositories.evidence_repository import EvidenceRepository
from src.automation.config import settings

logger = logging.getLogger(__name__)


class AIExtractionTask(Task):
    """
    Base class for AI extraction tasks with exponential backoff and jitter.
    
    Implements the retry logic with exponential backoff and jitter as per BRD requirements.
    """
    
    max_retries = 5
    default_retry_delay = 30  # seconds
    rate_limit = '10/m'  # 10 tasks per minute
    
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """
        Failure handler that logs errors and ensures terminal failures are properly handled.
        """
        logger.error(
            f"AI Extraction task {task_id} failed: {exc}\n"
            f"Args: {args}\n"
            f"Traceback: {traceback.format_exc()}"
        )
        
        # Update evidence record status
        try:
            evidence_id = kwargs.get('evidence_id') or (args[0] if args else None)
            if evidence_id:
                repo = EvidenceRepository()
                evidence = repo.get_by_id(evidence_id)
                if evidence:
                    evidence.processing_status = "extraction_failed"
                    evidence.extraction_error = str(exc)
                    evidence.processing_end_time = datetime.utcnow()
                    repo.update(evidence)
                    logger.info(f"Updated evidence {evidence_id} status to extraction_failed")
        except Exception as update_error:
            logger.error(f"Failed to update evidence status: {update_error}")
        
        super().on_failure(exc, task_id, args, kwargs, einfo)


def extract_with_ai_client(
    evidence_id: str,
    content: str,
    document_type: str,
    extraction_config: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Call external AI client for extraction with confidence threshold validation.
    
    Args:
        evidence_id: Evidence record ID
        content: Document content/text to extract from
        document_type: Type of document (e.g., 'wc_claim_form', 'medical_bill')
        extraction_config: Configuration for extraction including confidence thresholds
        
    Returns:
        Dictionary with extraction results and confidence scores
    """
    extraction_service = ExtractionService()
    
    # Extract fields using the extraction service
    extraction_result = extraction_service.extract_fields(
        content=content,
        document_type=document_type,
        extraction_config=extraction_config
    )
    
    # Check confidence thresholds as per BRD requirements
    # Overall confidence < 0.9 requires review
    # Any field confidence < 0.7 requires review
    requires_review = False
    review_reasons = []
    
    if extraction_result.overall_confidence < 0.9:
        requires_review = True
        review_reasons.append(f"Overall confidence {extraction_result.overall_confidence:.3f} < 0.9")
    
    low_confidence_fields = []
    for field in extraction_result.fields:
        if field.confidence < 0.7:
            requires_review = True
            low_confidence_fields.append(field.name)
    
    if low_confidence_fields:
        review_reasons.append(f"Low confidence fields: {', '.join(low_confidence_fields)}")
    
    # Normalize extracted data as per BRD requirements
    normalized_fields = []
    for field in extraction_result.fields:
        normalized_field = {
            'name': field.name,
            'value': field.value,
            'confidence': field.confidence,
            'type': field.field_type.value,
            'normalized_value': field.normalized_value,
            'validation_errors': field.validation_errors
        }
        
        # Add normalization details based on field type
        if field.field_type == FieldType.DATE:
            normalized_field['date_format'] = field.metadata.get('date_format', 'unknown')
            normalized_field['is_valid_calendar_date'] = field.metadata.get('is_valid_calendar_date', False)
        elif field.field_type == FieldType.PHONE:
            normalized_field['phone_format'] = field.metadata.get('phone_format', 'unknown')
            normalized_field['is_valid_us_phone'] = field.metadata.get('is_valid_us_phone', False)
        elif field.field_type == FieldType.CODE:
            normalized_field['code_type'] = field.metadata.get('code_type', 'unknown')
            normalized_field['code_standard'] = field.metadata.get('code_standard', 'unknown')
        
        normalized_fields.append(normalized_field)
    
    result = {
        'evidence_id': evidence_id,
        'extraction_success': extraction_result.success,
        'overall_confidence': extraction_result.overall_confidence,
        'fields': normalized_fields,
        'requires_review': requires_review,
        'review_reasons': review_reasons,
        'low_confidence_fields': low_confidence_fields,
        'extraction_metadata': extraction_result.metadata,
        'normalization_applied': extraction_result.normalization_applied,
        'validation_summary': extraction_result.validation_summary
    }
    
    return result


def update_evidence_with_extraction_result(
    evidence_id: str,
    extraction_result: Dict[str, Any]
) -> EvidenceRecord:
    """
    Update evidence record with extraction results and processing status.
    
    Args:
        evidence_id: Evidence record ID
        extraction_result: Extraction results from AI client
        
    Returns:
        Updated evidence record
    """
    repo = EvidenceRepository()
    evidence = repo.get_by_id(evidence_id)
    
    if not evidence:
        raise ValueError(f"Evidence record {evidence_id} not found")
    
    # Update evidence record with extraction results
    evidence.extraction_results = extraction_result
    evidence.extraction_confidence = extraction_result.get('overall_confidence', 0.0)
    
    # Set processing status based on review requirements
    if extraction_result.get('requires_review', False):
        evidence.processing_status = "awaiting_review"
        evidence.review_required_reason = ", ".join(extraction_result.get('review_reasons', []))
    else:
        evidence.processing_status = "extraction_completed"
    
    evidence.processing_end_time = datetime.utcnow()
    evidence = repo.update(evidence)
    
    # Create work queue item if review is required
    if extraction_result.get('requires_review', False):
        from src.automation.services.work_queue_service import WorkQueueService
        work_queue_service = WorkQueueService()
        
        work_queue_service.create_item(
            evidence_id=evidence_id,
            reference_number=evidence.reference_number,
            document_type=evidence.document_type,
            status="awaiting_review",
            priority="medium",
            review_reasons=extraction_result.get('review_reasons', []),
            assigned_to=None  # Will be assigned by routing logic
        )
    
    return evidence


@celery_app.task(
    base=AIExtractionTask,
    bind=True,
    max_retries=5,
    default_retry_delay=30,
    autoretry_for=(httpx.RequestError, TimeoutError, ConnectionError),
    retry_backoff=True,
    retry_backoff_max=600,  # Max 10 minutes
    retry_jitter=True,
    acks_late=True,
    reject_on_worker_lost=True
)
def extract_entities_async(
    self,
    evidence_id: str,
    content: str,
    document_type: str,
    extraction_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Celery task for AI extraction with confidence threshold validation.
    
    This task extracts entities from document content using AI services and enforces
    confidence thresholds as per BRD requirements:
    - Overall confidence < 0.9 requires review
    - Any field confidence < 0.7 requires review
    
    Args:
        evidence_id: Evidence record ID
        content: Document content/text to extract from
        document_type: Type of document (e.g., 'wc_claim_form', 'medical_bill')
        extraction_config: Optional configuration for extraction
        
    Returns:
        Dictionary with extraction results
    """
    logger.info(f"Starting AI extraction for evidence {evidence_id}")
    
    try:
        # Default extraction config if not provided
        if extraction_config is None:
            extraction_config = {
                'confidence_thresholds': {
                    'overall_review_threshold': 0.9,
                    'field_review_threshold': 0.7,
                    'field_reject_threshold': 0.5
                },
                'normalization_rules': {
                    'dates': True,
                    'phones': True,
                    'codes': True,
                    'currency': True
                },
                'validation_rules': {
                    'arithmetic_validation': True,
                    'format_validation': True
                }
            }
        
        # Call AI extraction client
        extraction_result = extract_with_ai_client(
            evidence_id=evidence_id,
            content=content,
            document_type=document_type,
            extraction_config=extraction_config
        )
        
        # Update evidence record with results
        evidence = update_evidence_with_extraction_result(
            evidence_id=evidence_id,
            extraction_result=extraction_result
        )
        
        logger.info(
            f"AI extraction completed for evidence {evidence_id}. "
            f"Overall confidence: {extraction_result.get('overall_confidence', 0.0):.3f}. "
            f"Requires review: {extraction_result.get('requires_review', False)}"
        )
        
        return {
            'task_id': self.request.id,
            'evidence_id': evidence_id,
            'extraction_result': extraction_result,
            'evidence_status': evidence.processing_status,
            'success': True
        }
        
    except Exception as exc:
        logger.error(f"AI extraction failed for evidence {evidence_id}: {exc}")
        
        # Retry with exponential backoff and jitter
        try:
            raise self.retry(
                exc=exc,
                countdown=int(self.default_retry_delay * (2 ** self.request.retries)),
                max_retries=self.max_retries
            )
        except MaxRetriesExceededError:
            # Terminal failure - update evidence record
            try:
                repo = EvidenceRepository()
                evidence = repo.get_by_id(evidence_id)
                if evidence:
                    evidence.processing_status = "extraction_failed"
                    evidence.extraction_error = f"Max retries exceeded: {exc}"
                    evidence.processing_end_time = datetime.utcnow()
                    repo.update(evidence)
                    
                    # Create work queue item for manual intervention
                    from src.automation.services.work_queue_service import WorkQueueService
                    work_queue_service = WorkQueueService()
                    
                    work_queue_service.create_item(
                        evidence_id=evidence_id,
                        reference_number=evidence.reference_number,
                        document_type=evidence.document_type,
                        status="error",
                        priority="high",
                        review_reasons=[f"Extraction failed: {exc}"],
                        assigned_to=None
                    )
            except Exception as update_error:
                logger.error(f"Failed to update evidence after terminal failure: {update_error}")
            
            return {
                'task_id': self.request.id,
                'evidence_id': evidence_id,
                'error': str(exc),
                'success': False,
                'terminal_failure': True
            }


@celery_app.task(
    base=AIExtractionTask,
    bind=True,
    max_retries=3,
    default_retry_delay=10,
    autoretry_for=(httpx.RequestError,),
    retry_backoff=True,
    retry_jitter=True,
    queue='ai_processing'
)
def extract_line_items_async(
    self,
    evidence_id: str,
    content: str,
    line_item_config: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Specialized task for extracting line items (e.g., medical bill line items).
    
    Includes arithmetic validation where child line items must sum to parent total.
    
    Args:
        evidence_id: Evidence record ID
        content: Document content containing line items
        line_item_config: Configuration for line item extraction
        
    Returns:
        Dictionary with line item extraction results
    """
    logger.info(f"Starting line item extraction for evidence {evidence_id}")
    
    try:
        extraction_service = ExtractionService()
        validation_service = ValidationService()
        
        # Extract line items
        extraction_result = extraction_service.extract_fields(
            content=content,
            document_type='line_items',
            extraction_config=line_item_config
        )
        
        # Perform arithmetic validation
        validation_result = validation_service.validate_arithmetic(
            extraction_result=extraction_result,
            validation_config=line_item_config.get('validation_rules', {})
        )
        
        # Check if arithmetic validation passed
        requires_review = False
        if not validation_result.is_valid:
            requires_review = True
        
        # Also check confidence thresholds
        if extraction_result.overall_confidence < 0.9:
            requires_review = True
        
        result = {
            'evidence_id': evidence_id,
            'extraction_success': extraction_result.success,
            'validation_success': validation_result.success,
            'overall_confidence': extraction_result.overall_confidence,
            'requires_review': requires_review,
            'line_items': [
                {
                    'description': field.value.get('description', ''),
                    'amount': float(field.value.get('amount', 0.0)),
                    'quantity': field.value.get('quantity', 1),
                    'total': float(field.value.get('total', 0.0)),
                    'confidence': field.confidence
                }
                for field in extraction_result.fields
                if field.field_type == FieldType.LINE_ITEM
            ],
            'arithmetic_validation': {
                'is_valid': validation_result.is_valid,
                'errors': validation_result.errors,
                'calculated_total': float(validation_result.metadata.get('calculated_total', 0.0)),
                'document_total': float(validation_result.metadata.get('document_total', 0.0)),
                'difference': float(validation_result.metadata.get('difference', 0.0))
            },
            'extraction_metadata': extraction_result.metadata
        }
        
        # Update evidence record
        repo = EvidenceRepository()
        evidence = repo.get_by_id(evidence_id)
        if evidence:
            evidence.line_item_results = result
            evidence.processing_status = "line_items_extracted"
            if requires_review:
                evidence.processing_status = "awaiting_review"
                evidence.review_required_reason = "Line item validation or confidence threshold"
            repo.update(evidence)
        
        return {
            'task_id': self.request.id,
            'evidence_id': evidence_id,
            'line_item_result': result,
            'success': True
        }
        
    except Exception as exc:
        logger.error(f"Line item extraction failed for evidence {evidence_id}: {exc}")
        
        try:
            raise self.retry(
                exc=exc,
                countdown=int(self.default_retry_delay * (2 ** self.request.retries)),
                max_retries=self.max_retries
            )
        except MaxRetriesExceededError:
            return {
                'task_id': self.request.id,
                'evidence_id': evidence_id,
                'error': str(exc),
                'success': False,
                'terminal_failure': True
            }


def get_ai_extraction_tasks() -> Dict[str, Any]:
    """
    Get configured AI extraction tasks with their retry and queue settings.
    
    Returns:
        Dictionary of task configurations
    """
    return {
        'extract_entities_async': {
            'task': 'tasks.ai_extraction.extract_entities_async',
            'queue': 'ai_processing',
            'routing_key': 'ai.extraction',
            'max_retries': 5,
            'default_retry_delay': 30,
            'rate_limit': '10/m'
        },
        'extract_line_items_async': {
            'task': 'tasks.ai_extraction.extract_line_items_async',
            'queue': 'ai_processing',
            'routing_key': 'ai.line_items',
            'max_retries': 3,
            'default_retry_delay': 10,
            'rate_limit': '5/m'
        }
    }


# Global celery application instance - imported from celery_app module
try:
    from tasks.celery_app import celery_app
except ImportError:
    # Create minimal celery app for testing
    from celery import Celery
    
    celery_app = Celery(
        'automation_tasks',
        broker='memory://',
        backend='cache+memory://'
    )
    
    celery_app.conf.task_default_queue = 'ai_processing'
    celery_app.conf.task_routes = {
        'tasks.ai_extraction.*': {'queue': 'ai_processing'}
    }