"""
Celery application configuration for the Automation module.
Provides task routing, queues, and worker configuration with Redis fallback to SQLite.
"""
import os
from celery import Celery
from typing import Optional
import logging

from src.automation.config import settings

logger = logging.getLogger(__name__)

# Determine broker URL based on environment
def get_broker_url() -> str:
    """
    Get Celery broker URL with fallback logic.
    Priority: REDIS_URL -> SQLite in-memory -> SQLite file
    """
    if settings.REDIS_URL:
        logger.info("Using Redis broker at %s", settings.REDIS_URL)
        return settings.REDIS_URL
    
    # Fallback to SQLite broker for preview/dev mode
    if settings.is_preview_mode():
        logger.info("Using SQLite in-memory broker (preview mode)")
        return "sqla+sqlite:///:memory:"
    
    # Default SQLite file broker
    db_path = os.path.join(os.path.dirname(__file__), "..", "celery_broker.db")
    logger.info("Using SQLite file broker at %s", db_path)
    return f"sqla+sqlite:///{db_path}"

def create_celery_app() -> Celery:
    """
    Create and configure the Celery application.
    """
    broker_url = get_broker_url()
    result_backend = broker_url  # Use same backend as broker for simplicity
    
    app = Celery(
        "automation_tasks",
        broker=broker_url,
        backend=result_backend,
        include=["tasks.worker", "tasks.scheduled"],
    )
    
    # Configuration from celeryconfig module
    app.config_from_object("celeryconfig")
    
    # Task routing configuration
    app.conf.task_routes = {
        "tasks.worker.process_document_async": {"queue": "document_processing"},
        "tasks.worker.extract_entities_async": {"queue": "ai_processing"},
        "tasks.worker.validate_evidence_async": {"queue": "validation"},
        "tasks.worker.send_notification_async": {"queue": "notifications"},
        "tasks.worker.sync_crm_data_async": {"queue": "crm_integration"},
        "tasks.worker.generate_report_async": {"queue": "reports"},
        "tasks.scheduled.cleanup_expired_sessions": {"queue": "maintenance"},
        "tasks.scheduled.update_performance_metrics": {"queue": "metrics"},
        "tasks.scheduled.retry_failed_tasks": {"queue": "retry"},
    }
    
    # Default queue configuration
    app.conf.task_default_queue = "default"
    app.conf.task_default_exchange = "automation"
    app.conf.task_default_routing_key = "default"
    
    # Timeout and retry settings
    app.conf.task_time_limit = 600  # 10 minutes max per task
    app.conf.task_soft_time_limit = 540  # 9 minutes soft limit
    app.conf.task_acks_late = True  # Ack after task completion
    app.conf.task_reject_on_worker_lost = True  # Reject if worker dies
    
    # Concurrency settings
    app.conf.worker_prefetch_multiplier = 1  # Fair dispatch
    app.conf.worker_max_tasks_per_child = 1000  # Restart after 1000 tasks
    app.conf.worker_max_memory_per_child = 200000  # 200MB
    
    logger.info("Celery app configured with broker: %s", broker_url)
    return app

# Global celery application instance
celery_app = create_celery_app()

if __name__ == "__main__":
    celery_app.start()