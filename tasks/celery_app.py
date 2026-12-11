"""
Celery application configuration for the Automation module.
Provides task routing, queues, and worker configuration with Redis fallback to SQLite.
"""
import os
import random
import time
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

def get_exponential_backoff_seconds(retries: int) -> float:
    """
    Calculate exponential backoff with jitter.
    Formula: (2^retries) + random.uniform(0, 1)
    """
    base_wait = 2 ** retries
    jitter = random.uniform(0, 1)
    return base_wait + jitter

def create_celery_app() -> Celery:
    """
    Create and configure the Celery application with exponential backoff,
    jitter, and dead-letter queue configuration.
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
    
    # Task routing configuration with dead-letter queue routing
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
        # Dead-letter queue for terminal failures
        "tasks.worker.*_dead_letter": {"queue": "dead_letter"},
    }
    
    # Default queue configuration
    app.conf.task_default_queue = "default"
    app.conf.task_default_exchange = "automation"
    app.conf.task_default_routing_key = "default"
    
    # Exponential backoff retry settings with jitter
    app.conf.task_publish_retry = True
    app.conf.task_publish_retry_policy = {
        'max_retries': 3,
        'interval_start': 0,
        'interval_step': 0.2,
        'interval_max': 0.5,
        'exponential_backoff': True,
    }
    
    # Task retry configuration
    app.conf.task_default_retry_delay = 3  # Initial delay in seconds
    app.conf.task_default_max_retries = 5  # Maximum retries
    app.conf.task_default_retry_backoff = True  # Enable exponential backoff
    app.conf.task_default_retry_backoff_max = 600  # Max 10 minutes
    app.conf.task_default_retry_jitter = True  # Enable jitter
    
    # Timeout and retry settings
    app.conf.task_time_limit = 600  # 10 minutes max per task
    app.conf.task_soft_time_limit = 540  # 9 minutes soft limit
    app.conf.task_acks_late = True  # Ack after task completion
    app.conf.task_reject_on_worker_lost = True  # Reject if worker dies
    
    # Dead-letter queue configuration
    app.conf.task_default_dead_letter_queue = "dead_letter"
    app.conf.task_default_dead_letter_exchange = "automation.dead"
    app.conf.task_default_dead_letter_routing_key = "dead_letter"
    
    # Queue declarations with dead-letter routing
    app.conf.task_queues = {
        'default': {
            'exchange': 'automation',
            'routing_key': 'default',
        },
        'document_processing': {
            'exchange': 'automation',
            'routing_key': 'document_processing',
            'queue_arguments': {
                'x-dead-letter-exchange': 'automation.dead',
                'x-dead-letter-routing-key': 'dead_letter',
                'x-message-ttl': 86400000,  # 24 hours in milliseconds
            }
        },
        'ai_processing': {
            'exchange': 'automation',
            'routing_key': 'ai_processing',
            'queue_arguments': {
                'x-dead-letter-exchange': 'automation.dead',
                'x-dead-letter-routing-key': 'dead_letter',
                'x-message-ttl': 86400000,
            }
        },
        'validation': {
            'exchange': 'automation',
            'routing_key': 'validation',
            'queue_arguments': {
                'x-dead-letter-exchange': 'automation.dead',
                'x-dead-letter-routing-key': 'dead_letter',
                'x-message-ttl': 86400000,
            }
        },
        'notifications': {
            'exchange': 'automation',
            'routing_key': 'notifications',
            'queue_arguments': {
                'x-dead-letter-exchange': 'automation.dead',
                'x-dead-letter-routing-key': 'dead_letter',
                'x-message-ttl': 86400000,
            }
        },
        'dead_letter': {
            'exchange': 'automation.dead',
            'routing_key': 'dead_letter',
        }
    }
    
    # Custom exponential backoff retry policy
    @app.task(bind=True, max_retries=5, default_retry_delay=3)
    def exponential_backoff_retry(self, func, *args, **kwargs):
        """
        Wrapper task that implements exponential backoff with jitter.
        """
        try:
            return func(*args, **kwargs)
        except Exception as exc:
            # Calculate exponential backoff with jitter
            wait_time = get_exponential_backoff_seconds(self.request.retries)
            logger.warning(
                "Task %s failed (attempt %d). Retrying in %.2f seconds: %s",
                self.request.id,
                self.request.retries,
                wait_time,
                str(exc)
            )
            raise self.retry(exc=exc, countdown=wait_time, max_retries=5)
    
    # Concurrency settings
    app.conf.worker_prefetch_multiplier = 1  # Fair dispatch
    app.conf.worker_max_tasks_per_child = 1000  # Restart after 1000 tasks
    app.conf.worker_max_memory_per_child = 200000  # 200MB
    
    # Custom retry decorator for tasks
    def task_with_exponential_backoff(*args, **kwargs):
        """
        Decorator to apply exponential backoff with jitter to tasks.
        """
        def decorator(func):
            def wrapper(*args, **kwargs):
                return exponential_backoff_retry.apply_async(
                    args=[func] + list(args),
                    kwargs=kwargs,
                    retry=True,
                    retry_policy={
                        'max_retries': kwargs.get('max_retries', 5),
                        'interval_start': 0,
                        'interval_step': 0.2,
                        'interval_max': 0.5,
                        'exponential_backoff': True,
                    }
                )
            return wrapper
        return decorator
    
    logger.info("Celery app configured with broker: %s", broker_url)
    logger.info("Exponential backoff with jitter and dead-letter queue configured")
    return app

# Global celery application instance
celery_app = create_celery_app()

if __name__ == "__main__":
    celery_app.start()