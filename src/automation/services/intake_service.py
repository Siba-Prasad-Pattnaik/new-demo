import logging
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from src.automation.models.email_thread import EmailThread
from src.automation.models.evidence_record import EvidenceRecord
from src.automation.repositories.interfaces import (
    EmailThreadRepository,
    EvidenceRecordRepository,
    WorkQueueItemRepository,
)
from src.automation.schemas.intake import (
    DirectIntakeRequest,
    EmailIntakeRequest,
    UploadIntakeRequest,
)


logger = logging.getLogger(__name__)


class IntakeService:
    """Service for handling multi-channel intake (email, upload, direct)."""

    def __init__(
        self,
        email_thread_repo: EmailThreadRepository,
        evidence_record_repo: EvidenceRecordRepository,
        work_queue_repo: WorkQueueItemRepository,
        shared_secret: str,
        max_upload_size_mb: int = 50,
    ):
        self.email_thread_repo = email_thread_repo
        self.evidence_record_repo = evidence_record_repo
        self.work_queue_repo = work_queue_repo
        self.shared_secret = shared_secret
        self.max_upload_size_bytes = max_upload_size_mb * 1024 * 1024

    def _generate_reference_number(self) -> str:
        """Generate unique REF-YYYY-NNNNNN reference number."""
        year = datetime.now().year
        # In a real implementation, this would query the database for the last sequence
        # For now, use a UUID-based approach
        sequence = str(uuid4().int)[:6].zfill(6)
        return f"REF-{year}-{sequence}"

    def _validate_email_request(self, request: EmailIntakeRequest) -> bool:
        """Validate email intake request with shared secret."""
        # Implement signature verification logic
        # For now, simple secret check
        if request.signature != self.shared_secret:
            logger.warning("Invalid signature for email intake")
            return False
        return True

    def _validate_upload_request(self, request: UploadIntakeRequest) -> Tuple[bool, Optional[str]]:
        """Validate upload intake request for MIME type and size."""
        if request.file_size_bytes > self.max_upload_size_bytes:
            return False, f"File size exceeds limit of {self.max_upload_size_bytes/1024/1024}MB"
        
        # Validate MIME type
        allowed_mime_types = [
            "application/pdf",
            "image/jpeg",
            "image/png",
            "image/gif",
            "text/plain",
            "application/msword",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ]
        
        if request.mime_type not in allowed_mime_types:
            return False, f"Unsupported MIME type: {request.mime_type}"
        
        return True, None

    async def process_email_intake(
        self, db: Session, request: EmailIntakeRequest
    ) -> Tuple[Optional[EmailThread], Optional[str]]:
        """Process email channel intake."""
        if not self._validate_email_request(request):
            return None, "Invalid signature or authentication"

        reference_number = self._generate_reference_number()
        
        # Create email thread
        email_thread = EmailThread(
            id=uuid4(),
            reference_number=reference_number,
            subject=request.subject,
            sender_email=request.sender_email,
            receiver_email=request.receiver_email,
            body=request.body,
            received_at=datetime.now(),
            message_id=request.message_id,
            thread_id=request.thread_id,
            has_attachments=bool(request.attachments),
            priority=request.priority or "normal",
        )
        
        db.add(email_thread)
        db.commit()
        
        # Process attachments if any
        if request.attachments:
            for attachment in request.attachments:
                evidence_record = EvidenceRecord(
                    id=uuid4(),
                    reference_number=reference_number,
                    evidence_type="email_attachment",
                    original_filename=attachment.filename,
                    mime_type=attachment.mime_type,
                    file_size_bytes=attachment.size,
                    storage_path=attachment.storage_path,
                    uploaded_by="email_intake",
                    uploaded_at=datetime.now(),
                    metadata=attachment.metadata,
                )
                db.add(evidence_record)
        
        db.commit()
        
        # Trigger document pipeline (placeholder - would call async task)
        logger.info(f"Triggering document pipeline for reference: {reference_number}")
        
        # Create work queue item
        work_queue_item = self.work_queue_repo.create_work_queue_item(
            db,
            reference_number=reference_number,
            status="new",
            channel="email",
            priority=request.priority or "normal",
            received_at=datetime.now(),
        )
        
        return email_thread, None

    async def process_upload_intake(
        self, db: Session, request: UploadIntakeRequest
    ) -> Tuple[Optional[EvidenceRecord], Optional[str]]:
        """Process upload channel intake."""
        is_valid, error = self._validate_upload_request(request)
        if not is_valid:
            return None, error
        
        reference_number = self._generate_reference_number()
        
        # Create evidence record
        evidence_record = EvidenceRecord(
            id=uuid4(),
            reference_number=reference_number,
            evidence_type="upload",
            original_filename=request.filename,
            mime_type=request.mime_type,
            file_size_bytes=request.file_size_bytes,
            storage_path=request.storage_path,
            uploaded_by=request.uploaded_by,
            uploaded_at=datetime.now(),
            metadata=request.metadata,
        )
        
        db.add(evidence_record)
        db.commit()
        
        # Create work queue item
        work_queue_item = self.work_queue_repo.create_work_queue_item(
            db,
            reference_number=reference_number,
            status="new",
            channel="upload",
            priority="normal",
            received_at=datetime.now(),
        )
        
        return evidence_record, None

    async def process_direct_intake(
        self, db: Session, request: DirectIntakeRequest
    ) -> Dict[str, any]:
        """Process direct channel intake (e.g., API call)."""
        reference_number = self._generate_reference_number()
        
        # Create evidence record if document provided
        evidence_record = None
        if request.document:
            evidence_record = EvidenceRecord(
                id=uuid4(),
                reference_number=reference_number,
                evidence_type="direct",
                original_filename=request.document.filename,
                mime_type=request.document.mime_type,
                file_size_bytes=request.document.size,
                storage_path=request.document.storage_path,
                uploaded_by=request.uploaded_by,
                uploaded_at=datetime.now(),
                metadata=request.document.metadata,
            )
            db.add(evidence_record)
        
        # Create work queue item
        work_queue_item = self.work_queue_repo.create_work_queue_item(
            db,
            reference_number=reference_number,
            status="new",
            channel="direct",
            priority=request.priority or "normal",
            received_at=datetime.now(),
            routing_suggestion=request.routing_suggestion,
        )
        
        db.commit()
        
        # Determine routing decision based on configured rules
        # For now, return basic routing decision
        routing_decision = {
            "reference_number": reference_number,
            "channel": "direct",
            "priority": request.priority or "normal",
            "routing_target": "default_queue",
            "estimated_processing_time_minutes": 30,
            "requires_review": True,
            "suggested_actions": ["validate_document", "extract_metadata"],
        }
        
        return routing_decision

    def get_intake_statistics(self, db: Session, days: int = 7) -> Dict[str, any]:
        """Get intake statistics for the given period."""
        end_date = datetime.now()
        start_date = datetime(end_date.year, end_date.month, end_date.day - days)
        
        # Get email intake stats
        email_count = db.query(EmailThread).filter(
            EmailThread.received_at >= start_date
        ).count()
        
        # Get upload intake stats
        upload_count = db.query(EvidenceRecord).filter(
            EvidenceRecord.evidence_type == "upload",
            EvidenceRecord.uploaded_at >= start_date
        ).count()
        
        # Get direct intake stats
        direct_count = db.query(EvidenceRecord).filter(
            EvidenceRecord.evidence_type == "direct",
            EvidenceRecord.uploaded_at >= start_date
        ).count()
        
        return {
            "period_days": days,
            "email_count": email_count,
            "upload_count": upload_count,
            "direct_count": direct_count,
            "total_count": email_count + upload_count + direct_count,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }