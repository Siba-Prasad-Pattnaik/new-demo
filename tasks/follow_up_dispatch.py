"""
Follow-up Dispatch Task
Handles scheduled email dispatch for follow-up requests with idempotency and PII protection.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

from sqlalchemy.orm import Session
from celery import Task

from src.automation.services.follow_up_service import FollowUpService
from src.automation.integrations.clients.email_client import EmailClient, EmailMessage
from src.automation.models.follow_up import FollowUp, FollowUpStatus
from src.automation.repositories.follow_up_repository import FollowUpRepository
from src.automation.db.database import get_db_session

from .celery_app import create_celery_app

logger = logging.getLogger(__name__)


@dataclass
class MaskedRecipient:
    """Recipient information with PII masked for logging."""
    email: str
    masked_name: str
    
    @classmethod
    def from_full_name(cls, email: str, full_name: str) -> 'MaskedRecipient':
        """Create masked recipient from full name."""
        if not full_name:
            return cls(email=email, masked_name="[REDACTED]")
        
        parts = full_name.strip().split()
        if len(parts) < 2:
            masked_name = f"{parts[0][0]}******" if len(parts[0]) > 1 else "[REDACTED]"
        else:
            first_initial = parts[0][0]
            last_masked = f"{parts[-1][0]}******" if len(parts[-1]) > 1 else "[REDACTED]"
            masked_name = f"{first_initial}. {last_masked}"
        
        return cls(email=email, masked_name=masked_name)


def mask_pii_in_logs(data: Dict[str, Any]) -> Dict[str, Any]:
    """Mask PII fields in log data."""
    masked_data = data.copy()
    
    # Mask email addresses (keep domain)
    if 'email' in masked_data and masked_data['email']:
        email = masked_data['email']
        if '@' in email:
            local_part, domain = email.split('@', 1)
            masked_local = local_part[0] + '***' + local_part[-1] if len(local_part) > 2 else '***'
            masked_data['email'] = f"{masked_local}@{domain}"
        else:
            masked_data['email'] = '***@***.***'
    
    # Mask names
    for field in ['name', 'full_name', 'first_name', 'last_name', 'recipient_name']:
        if field in masked_data and masked_data[field]:
            name = masked_data[field]
            if len(name) > 3:
                masked_data[field] = name[0] + '***' + name[-1]
            else:
                masked_data[field] = '***'
    
    # Mask SSN/ID numbers
    for field in ['ssn', 'social_security_number', 'id_number', 'account_number']:
        if field in masked_data and masked_data[field]:
            val = str(masked_data[field])
            if len(val) > 4:
                masked_data[field] = '***-**-' + val[-4:]
            else:
                masked_data[field] = '***'
    
    # Mask phone numbers
    if 'phone' in masked_data and masked_data['phone']:
        phone = str(masked_data['phone']).replace(' ', '').replace('-', '').replace('(', '').replace(')', '')
        if len(phone) >= 10:
            masked_data['phone'] = f"***-***-{phone[-4:]}"
        else:
            masked_data['phone'] = '***-***-****'
    
    return masked_data


class FollowUpDispatchTask(Task):
    """Celery task for dispatching follow-up emails."""
    
    name = "tasks.follow_up_dispatch.dispatch_follow_up_emails"
    
    def __init__(self):
        self.email_client = EmailClient()
        
    def run(self, follow_up_id: int) -> Dict[str, Any]:
        """
        Dispatch a follow-up email with idempotency.
        
        Args:
            follow_up_id: ID of the follow-up record to dispatch
            
        Returns:
            Dictionary with dispatch results
        """
        # Create database session
        db = next(get_db_session())
        
        try:
            logger.info(f"Starting follow-up dispatch for ID: {follow_up_id}")
            
            # Get follow-up record
            follow_up_repo = FollowUpRepository(db)
            follow_up = follow_up_repo.get_by_id(follow_up_id)
            
            if not follow_up:
                logger.error(f"Follow-up record {follow_up_id} not found")
                return {
                    "success": False,
                    "error": "Follow-up record not found",
                    "follow_up_id": follow_up_id
                }
            
            # Check if already sent (idempotency)
            if follow_up.status == FollowUpStatus.SENT:
                logger.info(f"Follow-up {follow_up_id} already sent, skipping")
                return {
                    "success": True,
                    "skipped": True,
                    "message": "Follow-up already sent",
                    "follow_up_id": follow_up_id,
                    "status": followUp.status.value
                }
            
            # Check if cancelled
            if follow_up.status == FollowUpStatus.CANCELLED:
                logger.info(f"Follow-up {follow_up_id} cancelled, skipping")
                return {
                    "success": True,
                    "skipped": True,
                    "message": "Follow-up cancelled",
                    "follow_up_id": follow_up_id,
                    "status": followUp.status.value
                }
            
            # Get required information
            evidence_id = follow_up.evidence_id
            if not evidence_id:
                logger.error(f"Follow-up {follow_up_id} has no associated evidence")
                return {
                    "success": False,
                    "error": "No associated evidence",
                    "follow_up_id": follow_up_id
                }
            
            # Use FollowUpService to prepare email
            follow_up_service = FollowUpService(db)
            email_data = follow_up_service.prepare_follow_up_email(follow_up_id)
            
            if not email_data:
                logger.error(f"Could not prepare email for follow-up {follow_up_id}")
                return {
                    "success": False,
                    "error": "Email preparation failed",
                    "follow_up_id": follow_up_id
                }
            
            # Create email message
            email_message = EmailMessage(
                recipient_email=email_data['recipient_email'],
                recipient_name=email_data.get('recipient_name'),
                subject=email_data['subject'],
                body=email_data['body'],
                body_html=email_data.get('body_html'),
                reply_to=email_data.get('reply_to'),
                cc=email_data.get('cc', []),
                bcc=email_data.get('bcc', []),
                attachments=email_data.get('attachments', []),
                metadata={
                    'follow_up_id': follow_up_id,
                    'evidence_id': evidence_id,
                    'template_id': follow_up.template_id,
                    'dispatch_attempt': 1
                }
            )
            
            # Send email
            logger.info(f"Sending follow-up email for follow-up ID: {follow_up_id}")
            masked_log_data = mask_pii_in_logs({
                'follow_up_id': follow_up_id,
                'recipient_email': email_message.recipient_email,
                'recipient_name': email_message.recipient_name,
                'subject': email_message.subject[:50] + '...' if len(email_message.subject) > 50 else email_message.subject
            })
            logger.info(f"Email dispatch details (PII masked): {masked_log_data}")
            
            send_result = self.email_client.send_email(email_message)
            
            if not send_result.success:
                logger.error(f"Failed to send follow-up email {follow_up_id}: {send_result.error}")
                
                # Update follow-up status to failed
                update_data = {
                    "status": FollowUpStatus.FAILED.value,
                    "sent_at": None,
                    "error_message": send_result.error[:500],  # Truncate if too long
                    "updated_at": datetime.utcnow()
                }
                follow_up_repo.update(follow_up_id, update_data)
                
                return {
                    "success": False,
                    "error": send_result.error,
                    "follow_up_id": follow_up_id,
                    "email_result": {
                        "message_id": send_result.message_id,
                        "provider": send_result.provider
                    }
                }
            
            # Update follow-up status to sent
            update_data = {
                "status": FollowUpStatus.SENT.value,
                "sent_at": datetime.utcnow(),
                "email_message_id": send_result.message_id,
                "email_provider": send_result.provider,
                "updated_at": datetime.utcnow()
            }
            updated_follow_up = follow_up_repo.update(follow_up_id, update_data)
            
            # Create case action for email sent
            try:
                from src.automation.repositories.case_action_repository import CaseActionRepository
                from src.automation.models.case_action import CaseActionType
                
                case_action_repo = CaseActionRepository(db)
                case_action_data = {
                    "evidence_id": evidence_id,
                    "action_type": CaseActionType.FOLLOW_UP_SENT.value,
                    "action_details": {
                        "follow_up_id": follow_up_id,
                        "email_message_id": send_result.message_id,
                        "recipient_email": email_message.recipient_email,
                        "subject": email_message.subject,
                        "sent_at": datetime.utcnow().isoformat()
                    },
                    "performed_by": None,  # System action
                    "performed_at": datetime.utcnow()
                }
                case_action_repo.create(case_action_data)
                logger.info(f"Created case action for follow-up dispatch {follow_up_id}")
            except Exception as e:
                logger.warning(f"Failed to create case action for follow-up dispatch {follow_up_id}: {str(e)}")
            
            # Log success with masked PII
            masked_success_data = mask_pii_in_logs({
                'follow_up_id': follow_up_id,
                'evidence_id': evidence_id,
                'recipient_email': email_message.recipient_email,
                'message_id': send_result.message_id,
                'provider': send_result.provider
            })
            logger.info(f"Successfully dispatched follow-up email: {masked_success_data}")
            
            return {
                "success": True,
                "follow_up_id": follow_up_id,
                "evidence_id": evidence_id,
                "email_result": {
                    "message_id": send_result.message_id,
                    "provider": send_result.provider,
                    "sent_at": datetime.utcnow().isoformat()
                },
                "updated_status": FollowUpStatus.SENT.value
            }
            
        except Exception as e:
            logger.error(f"Error dispatching follow-up {follow_up_id}: {str(e)}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "follow_up_id": follow_up_id
            }
        finally:
            db.close()


def dispatch_follow_up_emails() -> Dict[str, Any]:
    """
    Dispatch pending follow-up emails.
    
    Returns:
        Summary of dispatch operations
    """
    logger.info("Starting scheduled follow-up email dispatch")
    
    # Create database session
    db = next(get_db_session())
    
    try:
        follow_up_repo = FollowUpRepository(db)
        
        # Find pending follow-ups that are due
        now = datetime.utcnow()
        pending_follow_ups = follow_up_repo.get_pending_for_dispatch(before_time=now)
        
        if not pending_follow_ups:
            logger.info("No pending follow-ups for dispatch")
            return {
                "success": True,
                "message": "No pending follow-ups",
                "total": 0,
                "dispatched": 0,
                "failed": 0
            }
        
        logger.info(f"Found {len(pending_follow_ups)} pending follow-up(s) for dispatch")
        
        # Create task instance
        task = FollowUpDispatchTask()
        
        # Dispatch each follow-up
        results = []
        dispatched = 0
        failed = 0
        
        for follow_up in pending_follow_ups:
            try:
                result = task.run(follow_up.id)
                results.append(result)
                
                if result.get("success"):
                    dispatched += 1
                    if not result.get("skipped"):
                        logger.info(f"Successfully dispatched follow-up {follow_up.id}")
                else:
                    failed += 1
                    logger.error(f"Failed to dispatch follow-up {follow_up.id}: {result.get('error')}")
                    
            except Exception as e:
                failed += 1
                logger.error(f"Exception dispatching follow-up {follow_up.id}: {str(e)}")
                results.append({
                    "success": False,
                    "error": str(e),
                    "follow_up_id": follow_up.id
                })
        
        summary = {
            "success": True,
            "message": f"Dispatched {dispatched} of {len(pending_follow_ups)} follow-ups",
            "total": len(pending_follow_ups),
            "dispatched": dispatched,
            "failed": failed,
            "results": results
        }
        
        # Log summary with masked data
        masked_summary = mask_pii_in_logs(summary.copy())
        logger.info(f"Follow-up dispatch completed: {masked_summary}")
        
        return summary
        
    except Exception as e:
        logger.error(f"Error in scheduled follow-up dispatch: {str(e)}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
            "total": 0,
            "dispatched": 0,
            "failed": 0
        }
    finally:
        db.close()


# Register task with Celery
celery_app = create_celery_app()

@celery_app.task(bind=True, base=FollowUpDispatchTask, name="automation.dispatch_follow_up")
def dispatch_follow_up_task(self, follow_up_id: int) -> Dict[str, Any]:
    """Celery task wrapper for follow-up dispatch."""
    return self.run(follow_up_id)


@celery_app.task(name="automation.dispatch_scheduled_follow_ups")
def dispatch_scheduled_follow_ups_task() -> Dict[str, Any]:
    """Celery task for scheduled follow-up dispatch."""
    return dispatch_follow_up_emails()