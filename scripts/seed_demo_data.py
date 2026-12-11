#!/usr/bin/env python3
"""
Seed demo data for automation module.
This script creates initial test data for development and testing.
"""
import sys
import os
import logging
from datetime import datetime, timedelta

# Add the parent directory to the path to import from src/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from src.automation.db.database import SessionLocal, engine
from src.automation.models.process import Process
from src.automation.models.process_version import ProcessVersion
from src.automation.models.work_queue import WorkQueueItem
from src.automation.models.evidence import EvidenceRecord
from src.automation.models.user import User
from src.automation.models.case_action import CaseAction
from src.automation.models.follow_up import FollowUp
from src.automation.models.email_thread import EmailThread
from src.automation.models.external_data_source import ExternalDataSource
from src.automation.models.dashboard import Dashboard

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def seed_users(db: Session):
    """Seed initial users."""
    users_data = [
        {
            "email": "admin@example.com",
            "full_name": "System Administrator",
            "role": "admin",
            "is_active": True
        },
        {
            "email": "analyst@example.com",
            "full_name": "Business Analyst",
            "role": "analyst",
            "is_active": True
        },
        {
            "email": "underwriter@example.com",
            "full_name": "Insurance Underwriter",
            "role": "underwriter",
            "is_active": True
        },
        {
            "email": "processor@example.com",
            "full_name": "Claims Processor",
            "role": "processor",
            "is_active": True
        }
    ]
    
    users = []
    for i, user_data in enumerate(users_data):
        try:
            user = User(
                email=user_data["email"],
                full_name=user_data["full_name"],
                role=user_data["role"],
                is_active=user_data["is_active"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(user)
            db.flush()
            users.append(user)
            logger.info(f"Created user: {user.email}")
        except IntegrityError:
            db.rollback()
            # User might already exist
            user = db.query(User).filter_by(email=user_data["email"]).first()
            if user:
                users.append(user)
                logger.info(f"User already exists: {user.email}")
    
    return users


def seed_processes(db: Session, users):
    """Seed initial processes."""
    processes_data = [
        {
            "name": "Worker's Compensation Claim Processing",
            "description": "End-to-end processing of worker's compensation claims",
            "created_by_id": users[0].id,
            "natural_language_description": "Automated workflow for handling worker's compensation claims from intake to settlement",
            "release_mode": "private",
            "template_based": True
        },
        {
            "name": "Medical Bill Review",
            "description": "Review and validation of medical bills for insurance claims",
            "created_by_id": users[1].id,
            "natural_language_description": "Streamlined process for reviewing medical bills to ensure accuracy and compliance",
            "release_mode": "team",
            "template_based": False
        },
        {
            "name": "Risk Assessment Workflow",
            "description": "Comprehensive risk assessment for insurance applications",
            "created_by_id": users[2].id,
            "natural_language_description": "Multi-stage risk evaluation workflow incorporating external data sources",
            "release_mode": "public",
            "template_based": True
        }
    ]
    
    processes = []
    for i, process_data in enumerate(processes_data):
        try:
            process = Process(
                name=process_data["name"],
                description=process_data["description"],
                created_by_id=process_data["created_by_id"],
                natural_language_description=process_data.get("natural_language_description"),
                release_mode=process_data.get("release_mode", "private"),
                template_based=process_data.get("template_based", False),
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(process)
            db.flush()
            processes.append(process)
            logger.info(f"Created process: {process.name}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"Process might already exist: {process_data['name']}")
    
    return processes


def seed_work_queue_items(db: Session, users):
    """Seed initial work queue items."""
    work_items_data = [
        {
            "name": "WC Claim REF-2024-00001",
            "description": "Worker's compensation claim for construction injury",
            "status": "new",
            "reference_number": "REF-2024-00001",
            "channel": "upload",
            "created_by_id": users[0].id
        },
        {
            "name": "Medical Bill Review REF-2024-00002",
            "description": "Medical bill review for outpatient surgery",
            "status": "processing",
            "reference_number": "REF-2024-00002",
            "channel": "email",
            "assignee_id": users[1].id,
            "processing_started_at": datetime.utcnow() - timedelta(hours=2)
        },
        {
            "name": "Risk Assessment REF-2024-00003",
            "description": "Risk assessment for commercial auto policy",
            "status": "awaiting_review",
            "reference_number": "REF-2024-00003",
            "channel": "api",
            "assignee_id": users[2].id,
            "processing_started_at": datetime.utcnow() - timedelta(hours=5),
            "sla_deadline": datetime.utcnow() + timedelta(days=1)
        }
    ]
    
    work_items = []
    for i, item_data in enumerate(work_items_data):
        try:
            work_item = WorkQueueItem(
                name=item_data["name"],
                description=item_data["description"],
                status=item_data.get("status", "new"),
                reference_number=item_data.get("reference_number"),
                channel=item_data.get("channel"),
                assignee_id=item_data.get("assignee_id"),
                processing_started_at=item_data.get("processing_started_at"),
                sla_deadline=item_data.get("sla_deadline"),
                created_by_id=item_data["created_by_id"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(work_item)
            db.flush()
            work_items.append(work_item)
            logger.info(f"Created work queue item: {work_item.name}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"Work queue item might already exist: {item_data['name']}")
    
    return work_items


def seed_evidence_records(db: Session, users, work_items):
    """Seed initial evidence records."""
    evidence_data = [
        {
            "name": "Incident Report",
            "description": "Official incident report from employer",
            "document_type": "incident_report",
            "reference_number": "EVD-2024-00001",
            "work_queue_item_id": work_items[0].id if work_items else None,
            "extraction_confidence": 0.92,
            "validation_status": "valid",
            "created_by_id": users[0].id
        },
        {
            "name": "Medical Records",
            "description": "Hospital medical records and bills",
            "document_type": "medical_records",
            "reference_number": "EVD-2024-00002",
            "work_queue_item_id": work_items[1].id if len(work_items) > 1 else None,
            "extraction_confidence": 0.85,
            "validation_status": "requires_review",
            "requires_review_reason": "Confidence below threshold",
            "created_by_id": users[1].id
        },
        {
            "name": "Driver History Report",
            "description": "DMV driver history report",
            "document_type": "driver_history",
            "reference_number": "EVD-2024-00003",
            "work_queue_item_id": work_items[2].id if len(work_items) > 2 else None,
            "extraction_confidence": 0.95,
            "validation_status": "pending",
            "created_by_id": users[2].id
        }
    ]
    
    evidence_records = []
    for i, evidence_item in enumerate(evidence_data):
        try:
            evidence = EvidenceRecord(
                name=evidence_item["name"],
                description=evidence_item["description"],
                document_type=evidence_item.get("document_type"),
                reference_number=evidence_item.get("reference_number"),
                work_queue_item_id=evidence_item.get("work_queue_item_id"),
                extraction_confidence=evidence_item.get("extraction_confidence"),
                validation_status=evidence_item.get("validation_status", "pending"),
                requires_review_reason=evidence_item.get("requires_review_reason"),
                created_by_id=evidence_item["created_by_id"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(evidence)
            db.flush()
            evidence_records.append(evidence)
            logger.info(f"Created evidence record: {evidence.name}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"Evidence record might already exist: {evidence_item['name']}")
    
    return evidence_records


def seed_case_actions(db: Session, users, work_items):
    """Seed initial case actions."""
    case_actions_data = [
        {
            "reference_number": "ACT-2024-00001",
            "action_type": "follow_up",
            "description": "Follow up with employer for additional documentation",
            "due_date": datetime.utcnow() + timedelta(days=3),
            "assigned_to_id": users[1].id,
            "created_by_id": users[0].id
        },
        {
            "reference_number": "ACT-2024-00002",
            "action_type": "escalation",
            "description": "Escalate to underwriter for risk assessment",
            "due_date": datetime.utcnow() + timedelta(days=1),
            "assigned_to_id": users[2].id,
            "created_by_id": users[1].id
        }
    ]
    
    case_actions = []
    for i, action_data in enumerate(case_actions_data):
        try:
            case_action = CaseAction(
                reference_number=action_data["reference_number"],
                action_type=action_data["action_type"],
                description=action_data["description"],
                due_date=action_data["due_date"],
                assigned_to_id=action_data.get("assigned_to_id"),
                created_by_id=action_data["created_by_id"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(case_action)
            db.flush()
            case_actions.append(case_action)
            logger.info(f"Created case action: {case_action.reference_number}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"Case action might already exist: {action_data['reference_number']}")
    
    return case_actions


def seed_follow_ups(db: Session, users, work_items):
    """Seed initial follow-ups."""
    follow_ups_data = [
        {
            "reference_number": "FUP-2024-00001",
            "follow_up_type": "email",
            "description": "Send email reminder to claimant",
            "due_date": datetime.utcnow() + timedelta(days=2),
            "assigned_to_id": users[1].id,
            "created_by_id": users[0].id,
            "recurring": True,
            "recurrence_interval": "weekly"
        }
    ]
    
    follow_ups = []
    for i, follow_up_data in enumerate(follow_ups_data):
        try:
            follow_up = FollowUp(
                reference_number=follow_up_data["reference_number"],
                follow_up_type=follow_up_data["follow_up_type"],
                description=follow_up_data["description"],
                due_date=follow_up_data["due_date"],
                assigned_to_id=follow_up_data.get("assigned_to_id"),
                created_by_id=follow_up_data["created_by_id"],
                recurring=follow_up_data.get("recurring", False),
                recurrence_interval=follow_up_data.get("recurrence_interval"),
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(follow_up)
            db.flush()
            follow_ups.append(follow_up)
            logger.info(f"Created follow-up: {follow_up.reference_number}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"Follow-up might already exist: {follow_up_data['reference_number']}")
    
    return follow_ups


def seed_external_data_sources(db: Session, users):
    """Seed initial external data sources."""
    data_sources = [
        {
            "name": "DMV Records API",
            "source_type": "dmv",
            "api_endpoint": "https://api.dmv.example.com/v1/records",
            "retry_count": 3,
            "timeout_seconds": 30,
            "circuit_breaker_enabled": True,
            "circuit_breaker_threshold": 5,
            "circuit_breaker_timeout": 60
        },
        {
            "name": "Credit Bureau API",
            "source_type": "credit",
            "api_endpoint": "https://api.credit.example.com/v1/scores",
            "retry_count": 3,
            "timeout_seconds": 45,
            "circuit_breaker_enabled": True,
            "circuit_breaker_threshold": 3,
            "circuit_breaker_timeout": 120
        },
        {
            "name": "Claims History Database",
            "source_type": "claims",
            "api_endpoint": "https://api.claims.example.com/v1/history",
            "retry_count": 2,
            "timeout_seconds": 60,
            "circuit_breaker_enabled": False
        }
    ]
    
    external_sources = []
    for i, source_data in enumerate(data_sources):
        try:
            source = ExternalDataSource(
                name=source_data["name"],
                source_type=source_data["source_type"],
                api_endpoint=source_data["api_endpoint"],
                retry_count=source_data.get("retry_count", 3),
                timeout_seconds=source_data.get("timeout_seconds", 30),
                circuit_breaker_enabled=source_data.get("circuit_breaker_enabled", True),
                circuit_breaker_threshold=source_data.get("circuit_breaker_threshold", 5),
                circuit_breaker_timeout=source_data.get("circuit_breaker_timeout", 60),
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(source)
            db.flush()
            external_sources.append(source)
            logger.info(f"Created external data source: {source.name}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"External data source might already exist: {source_data['name']}")
    
    return external_sources


def seed_dashboards(db: Session, users):
    """Seed initial dashboards."""
    dashboards_data = [
        {
            "name": "Performance Dashboard",
            "description": "Overview of system performance and KPIs",
            "dashboard_type": "performance",
            "config_json": {
                "widgets": ["throughput", "accuracy", "processing_time"],
                "time_range": "last_30_days",
                "refresh_interval": 300
            },
            "is_default": True,
            "created_by_id": users[0].id
        },
        {
            "name": "Work Queue Dashboard",
            "description": "Real-time view of work queue status and assignments",
            "dashboard_type": "queue",
            "config_json": {
                "widgets": ["pending_items", "assignee_load", "sla_compliance"],
                "filters": ["status", "channel", "assignee"],
                "auto_refresh": True
            },
            "is_default": False,
            "created_by_id": users[1].id
        }
    ]
    
    dashboards = []
    for i, dashboard_data in enumerate(dashboards_data):
        try:
            dashboard = Dashboard(
                name=dashboard_data["name"],
                description=dashboard_data.get("description"),
                dashboard_type=dashboard_data["dashboard_type"],
                config_json=dashboard_data["config_json"],
                is_default=dashboard_data.get("is_default", False),
                created_by_id=dashboard_data["created_by_id"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(dashboard)
            db.flush()
            dashboards.append(dashboard)
            logger.info(f"Created dashboard: {dashboard.name}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"Dashboard might already exist: {dashboard_data['name']}")
    
    return dashboards


def main():
    """Main seeding function."""
    db = SessionLocal()
    try:
        logger.info("Starting data seeding...")
        
        # Seed in order of dependencies
        users = seed_users(db)
        
        processes = seed_processes(db, users)
        
        work_items = seed_work_queue_items(db, users)
        
        evidence_records = seed_evidence_records(db, users, work_items)
        
        case_actions = seed_case_actions(db, users, work_items)
        
        follow_ups = seed_follow_ups(db, users, work_items)
        
        external_sources = seed_external_data_sources(db, users)
        
        dashboards = seed_dashboards(db, users)
        
        db.commit()
        
        logger.info(f"Seeding completed successfully:")
        logger.info(f"  - Users: {len(users)}")
        logger.info(f"  - Processes: {len(processes)}")
        logger.info(f"  - Work Queue Items: {len(work_items)}")
        logger.info(f"  - Evidence Records: {len(evidence_records)}")
        logger.info(f"  - Case Actions: {len(case_actions)}")
        logger.info(f"  - Follow-ups: {len(follow_ups)}")
        logger.info(f"  - External Data Sources: {len(external_sources)}")
        logger.info(f"  - Dashboards: {len(dashboards)}")
        
    except Exception as e:
        db.rollback()
        logger.error(f"Error during seeding: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()