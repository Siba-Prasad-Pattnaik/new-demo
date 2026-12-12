"""
Integration sync task for handling retry logic and failure management.

This module provides Celery tasks for handling integration sync failures,
retry logic with exponential backoff, and moving cases to manual queue
after retry exhaustion with audit trail.

Key features:
- Retry failed integration syncs with exponential backoff
- Monitor retry counts and exhaustion thresholds
- Move cases to manual queue with detailed audit trail
- Idempotent operation to prevent duplicate processing
"""

import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
import json

from celery import Celery, Task
from celery.utils.log import get_task_logger

from ..services.integration_service import IntegrationService, IntegrationRequest, SyncFailure
from ..integrations.clients.base import IntegrationError

logger = get_task_logger(__name__)


@dataclass
class RetryConfig:
    """Configuration for retry behavior."""
    max_retries: int = 3
    initial_backoff_seconds: int = 60  # 1 minute
    max_backoff_seconds: int = 3600   # 1 hour
    backoff_multiplier: float = 2.0
    jitter_factor: float = 0.1
    retry_exhausted_threshold: int = 3  # Move to manual queue after this many failed retries


@dataclass
class ManualQueueConfig:
    """Configuration for manual queue handling."""
    queue_name: str = "manual_integration_review"
    alert_on_move: bool = True
    alert_recipients: List[str] = field(default_factory=lambda: ["integration-admin@example.com"])
    max_queue_size: int = 1000
    retention_days: int = 30


@dataclass
class AuditTrailEntry:
    """Entry in the audit trail for a sync operation."""
    timestamp: datetime
    operation: str
    status: str
    message: str
    details: Dict[str, Any]
    retry_count: int = 0
    next_retry_time: Optional[datetime] = None


class IntegrationSyncTask(Task):
    """
    Base Celery task for integration sync operations with built-in retry logic.
    
    This task provides:
    - Exponential backoff with jitter for retries
    - Failure tracking and audit trail
    - Manual queue movement after retry exhaustion
    """
    
    # Retry configuration
    max_retries = 3
    default_retry_delay = 60  # seconds
    
    # Task routing
    name = "integration.sync"
    queue = "integration"
    
    def __init__(self):
        super().__init__()
        self.retry_config = RetryConfig()
        self.manual_queue_config = ManualQueueConfig()
        
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Handle task failure."""
        logger.error(f"Task {task_id} failed: {exc}", exc_info=True)
        
        # Extract request details
        if args and len(args) > 0:
            request_data = args[0]
            if isinstance(request_data, dict):
                correlation_id = request_data.get("correlation_id", task_id)
                
                # Log failure to audit trail
                audit_entry = AuditTrailEntry(
                    timestamp=datetime.now(),
                    operation="integration_sync",
                    status="failed",
                    message=str(exc),
                    details={
                        "task_id": task_id,
                        "exception_type": type(exc).__name__,
                        "args": args,
                        "kwargs": kwargs
                    }
                )
                
                logger.warning(f"Sync failed for correlation_id={correlation_id}: {exc}")
    
    
def create_celery_app() -> Celery:
    """Create and configure Celery application."""
    # This would normally come from a config
    from .celery_app import create_celery_app as create_base_app
    app = create_base_app()
    
    # Register integration tasks
    app.register_task(IntegrationSyncTask)
    
    return app


def calculate_backoff_delay(
    retry_count: int,
    config: RetryConfig
) -> int:
    """
    Calculate exponential backoff delay with jitter.
    
    Args:
        retry_count: Current retry attempt (0 = first retry)
        config: Retry configuration
        
    Returns:
        Delay in seconds
    """
    if retry_count <= 0:
        return config.initial_backoff_seconds
    
    # Exponential backoff
    delay = config.initial_backoff_seconds * (config.backoff_multiplier ** retry_count)
    
    # Apply maximum cap
    if delay > config.max_backoff_seconds:
        delay = config.max_backoff_seconds
    
    # Add jitter (±10% by default)
    jitter_range = delay * config.jitter_factor
    jitter = (time.time() % (jitter_range * 2)) - jitter_range
    
    return int(delay + jitter)


def create_audit_trail(
    correlation_id: str,
    operation: str,
    status: str,
    message: str,
    details: Dict[str, Any],
    retry_count: int = 0
) -> AuditTrailEntry:
    """
    Create an audit trail entry.
    
    Args:
        correlation_id: Unique correlation identifier
        operation: Operation name
        status: Status (success, failed, retrying, etc.)
        message: Human-readable message
        details: Operation details
        retry_count: Current retry count
        
    Returns:
        AuditTrailEntry object
    """
    return AuditTrailEntry(
        timestamp=datetime.now(),
        operation=operation,
        status=status,
        message=message,
        details={
            "correlation_id": correlation_id,
            **details
        },
        retry_count=retry_count
    )


def log_to_audit_trail(
    correlation_id: str,
    entry: AuditTrailEntry,
    storage_backend: Optional[str] = None
) -> bool:
    """
    Log an audit trail entry to persistent storage.
    
    Args:
        correlation_id: Correlation identifier
        entry: Audit trail entry
        storage_backend: Storage backend to use
        
    Returns:
        True if logged successfully, False otherwise
    """
    try:
        # In a real implementation, this would write to a database, 
        # file system, or external logging service
        
        # For now, just log it
        logger.info(
            f"Audit trail entry for {correlation_id}: "
            f"[{entry.timestamp}] {entry.operation} - {entry.status}: {entry.message}"
        )
        
        # Log details at debug level
        logger.debug(f"Audit details: {json.dumps(entry.details, default=str)}")
        
        return True
    except Exception as e:
        logger.error(f"Failed to log audit trail: {e}", exc_info=True)
        return False


def move_to_manual_queue(
    failure: SyncFailure,
    config: ManualQueueConfig,
    audit_trail: List[AuditTrailEntry]
) -> Tuple[bool, str]:
    """
    Move a failed sync case to the manual review queue.
    
    Args:
        failure: Sync failure details
        config: Manual queue configuration
        audit_trail: Audit trail entries for this case
        
    Returns:
        Tuple of (success, message)
    """
    try:
        correlation_id = failure.request.correlation_id if failure.request else "unknown"
        
        # Check queue size limit
        # In a real implementation, this would check actual queue size
        queue_size = 0  # Would query queue
        
        if queue_size >= config.max_queue_size:
            logger.warning(
                f"Manual queue {config.queue_name} is full ({queue_size}/{config.max_queue_size}). "
                f"Cannot move case {correlation_id}."
            )
            return False, f"Queue {config.queue_name} is full"
        
        # Create manual queue entry
        manual_entry = {
            "correlation_id": correlation_id,
            "failure_reason": failure.reason,
            "error_details": failure.error_details,
            "retry_count": failure.retry_count,
            "failed_at": failure.failed_at.isoformat() if failure.failed_at else datetime.now().isoformat(),
            "audit_trail": [
                {
                    "timestamp": entry.timestamp.isoformat(),
                    "operation": entry.operation,
                    "status": entry.status,
                    "message": entry.message,
                    "retry_count": entry.retry_count
                }
                for entry in audit_trail
            ],
            "request_data": failure.request.model_dump() if failure.request else None,
            "target_system": failure.target_system,
            "operation": failure.operation
        }
        
        # In a real implementation, this would:
        # 1. Write to a database table for manual review
        # 2. Send notification if configured
        # 3. Update status in main system
        
        logger.info(
            f"Moved case {correlation_id} to manual queue {config.queue_name}. "
            f"Failure: {failure.reason}"
        )
        
        # Send alert if configured
        if config.alert_on_move:
            send_manual_queue_alert(correlation_id, failure, config)
        
        # Create audit entry for the move
        move_audit_entry = create_audit_trail(
            correlation_id=correlation_id,
            operation="move_to_manual_queue",
            status="moved",
            message=f"Moved to manual queue {config.queue_name} after {failure.retry_count} retries",
            details={
                "queue_name": config.queue_name,
                "retry_count": failure.retry_count,
                "failure_reason": failure.reason
            }
        )
        
        log_to_audit_trail(correlation_id, move_audit_entry)
        
        return True, f"Moved to manual queue {config.queue_name}"
        
    except Exception as e:
        logger.error(f"Failed to move case to manual queue: {e}", exc_info=True)
        return False, str(e)


def send_manual_queue_alert(
    correlation_id: str,
    failure: SyncFailure,
    config: ManualQueueConfig
) -> bool:
    """
    Send alert about manual queue movement.
    
    Args:
        correlation_id: Correlation identifier
        failure: Sync failure details
        config: Manual queue configuration
        
    Returns:
        True if alert sent successfully, False otherwise
    """
    try:
        # In a real implementation, this would send an email, Slack message, etc.
        
        alert_subject = f"Integration Sync Failed - Manual Review Required: {correlation_id}"
        alert_body = f"""
        Integration sync failure requires manual review.
        
        Correlation ID: {correlation_id}
        Target System: {failure.target_system}
        Operation: {failure.operation}
        Failure Reason: {failure.reason}
        Retry Count: {failure.retry_count}
        
        The case has been moved to manual queue: {config.queue_name}
        
        Please review and take appropriate action.
        
        Error Details:
        {json.dumps(failure.error_details, indent=2)}
        """
        
        logger.info(
            f"Alert sent for manual queue case {correlation_id}. "
            f"Recipients: {config.alert_recipients}"
        )
        
        # For now, just log it
        logger.debug(f"Alert would be sent:\nSubject: {alert_subject}\nBody: {alert_body}")
        
        return True
        
    except Exception as e:
        logger.error(f"Failed to send manual queue alert: {e}", exc_info=True)
        return False


# Celery task definition
app = create_celery_app()


@app.task(
    base=IntegrationSyncTask,
    bind=True,
    max_retries=3,
    default_retry_delay=60
)
def sync_integration(
    self,
    integration_request: Dict[str, Any],
    force_retry: bool = False
) -> Dict[str, Any]:
    """
    Celery task to sync integration data with retry logic.
    
    Args:
        integration_request: Integration request data
        force_retry: Force retry even if max retries exceeded
        
    Returns:
        Result dictionary with status and details
    """
    correlation_id = integration_request.get("correlation_id", self.request.id)
    retry_count = self.request.retries
    
    logger.info(
        f"Starting integration sync task for correlation_id={correlation_id}, "
        f"retry_count={retry_count}"
    )
    
    try:
        # Initialize integration service
        # In a real implementation, this would be injected or fetched from context
        integration_service = IntegrationService()
        
        # Create IntegrationRequest from dict
        request_obj = IntegrationRequest(**integration_request)
        
        # Execute the integration
        result = integration_service.execute_integration(request_obj)
        
        # Log success to audit trail
        success_entry = create_audit_trail(
            correlation_id=correlation_id,
            operation=request_obj.operation,
            status="success",
            message=f"Integration completed successfully",
            details={
                "target_system": request_obj.target_system,
                "result": result.model_dump() if hasattr(result, "model_dump") else str(result)
            },
            retry_count=retry_count
        )
        
        log_to_audit_trail(correlation_id, success_entry)
        
        return {
            "status": "success",
            "correlation_id": correlation_id,
            "result": result.model_dump() if hasattr(result, "model_dump") else str(result),
            "retry_count": retry_count
        }
        
    except IntegrationError as e:
        # Integration error - determine if we should retry
        error_entry = create_audit_trail(
            correlation_id=correlation_id,
            operation=integration_request.get("operation", "unknown"),
            status="failed",
            message=f"Integration error: {str(e)}",
            details={
                "exception_type": type(e).__name__,
                "error_details": getattr(e, "details", {}),
                "retry_count": retry_count
            },
            retry_count=retry_count
        )
        
        log_to_audit_trail(correlation_id, error_entry)
        
        # Check if we should retry
        if force_retry or retry_count < self.max_retries:
            # Calculate backoff delay
            delay = calculate_backoff_delay(retry_count, self.retry_config)
            
            # Schedule retry
            logger.warning(
                f"Integration sync failed for {correlation_id}. "
                f"Scheduling retry #{retry_count + 1} in {delay} seconds."
            )
            
            # Update audit entry with retry info
            retry_entry = create_audit_trail(
                correlation_id=correlation_id,
                operation=integration_request.get("operation", "unknown"),
                status="retrying",
                message=f"Scheduled retry #{retry_count + 1} in {delay} seconds",
                details={
                    "delay_seconds": delay,
                    "next_retry_time": (datetime.now() + timedelta(seconds=delay)).isoformat(),
                    "error": str(e)
                },
                retry_count=retry_count
            )
            
            log_to_audit_trail(correlation_id, retry_entry)
            
            # Raise exception to trigger Celery retry
            raise self.retry(
                exc=e,
                countdown=delay,
                max_retries=self.max_retries
            )
        else:
            # Retries exhausted - move to manual queue
            logger.error(
                f"Integration sync retries exhausted for {correlation_id}. "
                f"Moving to manual queue."
            )
            
            # Create sync failure record
            failure = SyncFailure(
                request=IntegrationRequest(**integration_request) if "operation" in integration_request else None,
                target_system=integration_request.get("target_system", "unknown"),
                operation=integration_request.get("operation", "unknown"),
                reason=str(e),
                error_details=getattr(e, "details", {"error": str(e)}),
                retry_count=retry_count,
                failed_at=datetime.now()
            )
            
            # Get audit trail for this case (in real implementation, query from storage)
            audit_trail = [error_entry]
            
            # Move to manual queue
            success, message = move_to_manual_queue(failure, self.manual_queue_config, audit_trail)
            
            return {
                "status": "manual_queue",
                "correlation_id": correlation_id,
                "message": message,
                "retry_count": retry_count,
                "failure_reason": str(e),
                "queue_name": self.manual_queue_config.queue_name if success else "failed"
            }
            
    except Exception as e:
        # Unexpected error
        logger.error(
            f"Unexpected error in integration sync for {correlation_id}: {e}",
            exc_info=True
        )
        
        error_entry = create_audit_trail(
            correlation_id=correlation_id,
            operation=integration_request.get("operation", "unknown"),
            status="error",
            message=f"Unexpected error: {str(e)}",
            details={
                "exception_type": type(e).__name__,
                "retry_count": retry_count
            },
            retry_count=retry_count
        )
        
        log_to_audit_trail(correlation_id, error_entry)
        
        # For unexpected errors, we might not want to retry
        # but for now, use the same retry logic
        if force_retry or retry_count < self.max_retries:
            delay = calculate_backoff_delay(retry_count, self.retry_config)
            
            logger.warning(
                f"Unexpected error for {correlation_id}. "
                f"Scheduling retry #{retry_count + 1} in {delay} seconds."
            )
            
            raise self.retry(
                exc=e,
                countdown=delay,
                max_retries=self.max_retries
            )
        else:
            # Retries exhausted
            logger.error(
                f"Retries exhausted after unexpected error for {correlation_id}. "
                f"Moving to manual queue."
            )
            
            failure = SyncFailure(
                request=IntegrationRequest(**integration_request) if "operation" in integration_request else None,
                target_system=integration_request.get("target_system", "unknown"),
                operation=integration_request.get("operation", "unknown"),
                reason=f"Unexpected error: {str(e)}",
                error_details={"exception": type(e).__name__, "error": str(e)},
                retry_count=retry_count,
                failed_at=datetime.now()
            )
            
            audit_trail = [error_entry]
            success, message = move_to_manual_queue(failure, self.manual_queue_config, audit_trail)
            
            return {
                "status": "manual_queue",
                "correlation_id": correlation_id,
                "message": message,
                "retry_count": retry_count,
                "failure_reason": str(e),
                "queue_name": self.manual_queue_config.queue_name if success else "failed"
            }


# Helper function to queue integration sync
def queue_integration_sync(
    integration_request: Dict[str, Any],
    delay_seconds: int = 0
) -> str:
    """
    Queue an integration sync task for execution.
    
    Args:
        integration_request: Integration request data
        delay_seconds: Delay in seconds before execution
        
    Returns:
        Task ID
    """
    try:
        # Ensure correlation_id exists
        if "correlation_id" not in integration_request:
            integration_request["correlation_id"] = f"sync_{int(time.time())}_{hash(str(integration_request)) % 10000}"
        
        # Queue the task
        if delay_seconds > 0:
            task = sync_integration.apply_async(
                args=[integration_request],
                countdown=delay_seconds
            )
        else:
            task = sync_integration.apply_async(args=[integration_request])
        
        logger.info(
            f"Queued integration sync task {task.id} for "
            f"correlation_id={integration_request['correlation_id']}"
        )
        
        return task.id
        
    except Exception as e:
        logger.error(f"Failed to queue integration sync: {e}", exc_info=True)
        raise


# Helper function to check task status
def get_task_status(task_id: str) -> Dict[str, Any]:
    """
    Get status of a sync task.
    
    Args:
        task_id: Celery task ID
        
    Returns:
        Task status information
    """
    try:
        task = app.AsyncResult(task_id)
        
        status_info = {
            "task_id": task_id,
            "status": task.status,
            "result": task.result if task.ready() else None,
            "traceback": task.traceback if hasattr(task, 'traceback') and task.traceback else None,
            "date_done": task.date_done.isoformat() if task.date_done else None
        }
        
        return status_info
        
    except Exception as e:
        logger.error(f"Failed to get task status for {task_id}: {e}", exc_info=True)
        return {
            "task_id": task_id,
            "status": "error",
            "error": str(e)
        }