"""
Follow-Up Service
Handles detection of missing essential fields from extraction results and generates follow-up requests.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set
from dataclasses import dataclass

from sqlalchemy.orm import Session

from src.automation.models.evidence import EvidenceRecord
from src.automation.models.extraction import ExtractionResult
from src.automation.models.follow_up import FollowUp, FollowUpStatus
from src.automation.models.work_queue import WorkQueueItem, WorkQueueItemStatus
from src.automation.repositories.evidence_repository import EvidenceRepository
from src.automation.repositories.extraction_repository import ExtractionRepository
from src.automation.repositories.follow_up_repository import FollowUpRepository
from src.automation.repositories.work_queue_repository import WorkQueueRepository


logger = logging.getLogger(__name__)


@dataclass
class MissingField:
    """Represents a missing essential field."""
    field_name: str
    field_label: str
    required_for: str  # e.g., "WC_claim", "non_WC_claim", "both"


class FollowUpService:
    """Service for detecting missing essential fields and generating follow-up requests."""
    
    # Essential fields for Workers' Compensation claims
    WC_ESSENTIAL_FIELDS = {
        "injured_worker_name": MissingField("injured_worker_name", "Injured Worker Name", "WC_claim"),
        "date_of_birth": MissingField("date_of_birth", "Date of Birth", "WC_claim"),
        "date_of_injury": MissingField("date_of_injury", "Date of Injury", "WC_claim"),
        "employer": MissingField("employer", "Employer", "WC_claim"),
        "nature_of_injury": MissingField("nature_of_injury", "Nature of Injury", "WC_claim"),
        "body_part": MissingField("body_part", "Body Part Affected", "WC_claim"),
        "physician_name": MissingField("physician_name", "Treating Physician Name", "WC_claim"),
    }
    
    # Essential fields for non-Workers' Compensation claims
    NON_WC_ESSENTIAL_FIELDS = {
        "claimant_name": MissingField("claimant_name", "Claimant Name", "non_WC_claim"),
        "date_of_loss": MissingField("date_of_loss", "Date of Loss", "non_WC_claim"),
        "policy_number": MissingField("policy_number", "Policy Number", "non_WC_claim"),
        "insured_name": MissingField("insured_name", "Insured Name", "non_WC_claim"),
        "loss_description": MissingField("loss_description", "Loss Description", "non_WC_claim"),
        "claim_amount": MissingField("claim_amount", "Claim Amount", "non_WC_claim"),
    }
    
    def __init__(
        self,
        db: Session,
        evidence_repo: Optional[EvidenceRepository] = None,
        extraction_repo: Optional[ExtractionRepository] = None,
        follow_up_repo: Optional[FollowUpRepository] = None,
        work_queue_repo: Optional[WorkQueueRepository] = None
    ):
        self.db = db
        self.evidence_repo = evidence_repo or EvidenceRepository(db)
        self.extraction_repo = extraction_repo or ExtractionRepository(db)
        self.follow_up_repo = follow_up_repo or FollowUpRepository(db)
        self.work_queue_repo = work_queue_repo or WorkQueueRepository(db)
    
    def is_workers_compensation_claim(self, extraction_results: List[ExtractionResult]) -> bool:
        """
        Determine if the claim appears to be a Workers' Compensation claim.
        
        Args:
            extraction_results: List of extraction results
            
        Returns:
            True if likely WC claim, False otherwise
        """
        # Check for WC-specific fields
        wc_indicators = {"employer", "workers_comp", "wc_claim", "industrial_commission"}
        extracted_fields = {result.field_name.lower() for result in extraction_results if result.field_name}
        
        # Look for WC indicator fields
        for indicator in wc_indicators:
            if any(indicator in field for field in extracted_fields):
                return True
        
        # Check field values
        for result in extraction_results:
            if result.field_value:
                value_lower = result.field_value.lower()
                if any(indicator in value_lower for indicator in wc_indicators):
                    return True
        
        # Default to non-WC if no clear indicators
        return False
    
    def get_missing_essential_fields(
        self,
        extraction_results: List[ExtractionResult],
        is_wc_claim: bool
    ) -> List[MissingField]:
        """
        Identify missing essential fields from extraction results.
        
        Args:
            extraction_results: List of extraction results
            is_wc_claim: Whether this is a Workers' Compensation claim
            
        Returns:
            List of missing essential fields
        """
        # Get extracted field names
        extracted_fields = {result.field_name for result in extraction_results if result.field_name}
        
        # Determine which essential fields to check
        essential_fields = {}
        if is_wc_claim:
            essential_fields = self.WC_ESSENTIAL_FIELDS
        else:
            essential_fields = self.NON_WC_ESSENTIAL_FIELDS
        
        # Identify missing fields
        missing_fields = []
        for field_name, field_info in essential_fields.items():
            if field_name not in extracted_fields:
                # Also check for alternative field names
                alternatives = self._get_field_alternatives(field_name)
                if not any(alt in extracted_fields for alt in alternatives):
                    missing_fields.append(field_info)
        
        return missing_fields
    
    def _get_field_alternatives(self, field_name: str) -> List[str]:
        """
        Get alternative field names for common variations.
        
        Args:
            field_name: Base field name
            
        Returns:
            List of alternative field names
        """
        alternatives_map = {
            "injured_worker_name": ["claimant_name", "employee_name", "injured_name"],
            "date_of_birth": ["dob", "birth_date", "date_birth"],
            "date_of_injury": ["injury_date", "accident_date", "incident_date"],
            "employer": ["employer_name", "company_name", "employer_company"],
            "nature_of_injury": ["injury_nature", "injury_type", "accident_type"],
            "body_part": ["injured_body_part", "affected_body_part", "body_part_affected"],
            "physician_name": ["doctor_name", "treating_physician", "physician"],
            "claimant_name": ["injured_worker_name", "claimant", "claimant_full_name"],
            "date_of_loss": ["loss_date", "incident_date", "accident_date"],
            "policy_number": ["policy_no", "policy_num", "policy_ref"],
            "insured_name": ["policyholder_name", "insured_party", "insured"],
            "loss_description": ["description_of_loss", "incident_description", "loss_details"],
            "claim_amount": ["amount_claimed", "claim_value", "monetary_claim"],
        }
        
        return alternatives_map.get(field_name, [])
    
    def calculate_response_due_date(self, sent_at: datetime) -> datetime:
        """
        Calculate response due date (>= 2 business days from sent_at).
        
        Args:
            sent_at: When the follow-up was sent
            
        Returns:
            Response due date
        """
        # Start with the sent date
        current_date = sent_at.date()
        business_days_added = 0
        
        while business_days_added < 2:
            # Move to next day
            current_date += timedelta(days=1)
            
            # Check if it's a business day (Monday-Friday, not a holiday)
            if current_date.weekday() < 5:  # Monday=0, Friday=4
                business_days_added += 1
        
        # Convert back to datetime at end of business day (5 PM)
        due_datetime = datetime.combine(
            current_date,
            datetime.strptime("17:00:00", "%H:%M:%S").time()
        )
        
        return due_datetime
    
    def render_message_template(
        self,
        missing_fields: List[MissingField],
        evidence_reference: str,
        template_type: str = "standard"
    ) -> str:
        """
        Render message template for follow-up request.
        
        Args:
            missing_fields: List of missing essential fields
            evidence_reference: Reference number or identifier for the evidence
            template_type: Type of template to use
            
        Returns:
            Rendered message
        """
        if template_type == "urgent":
            subject = f"URGENT: Additional Information Required for Claim {evidence_reference}"
            urgency_note = "Your immediate attention is required."
        else:
            subject = f"Additional Information Required for Claim {evidence_reference}"
            urgency_note = ""
        
        # Build list of missing fields
        missing_items = []
        for field in missing_fields:
            missing_items.append(f"- {field.field_label}")
        
        missing_fields_list = "\n".join(missing_items)
        
        template = f"""Subject: {subject}

Dear Claimant,

{urgency_note}

We are processing your claim ({evidence_reference}) and require additional information to proceed.

The following information is missing or incomplete:

{missing_fields_list}

Please provide this information by {{response_due_date}}.

You can submit the information:
1. By replying to this email with the requested details
2. Through our online portal at [PORTAL_URL]
3. By fax at [FAX_NUMBER]

If you have already submitted this information, please disregard this request.

Thank you for your cooperation.

Sincerely,
Claims Processing Team
[COMPANY_NAME]
[CONTACT_PHONE]
"""
        
        return template
    
    def create_follow_up_record(
        self,
        evidence_id: int,
        missing_fields: List[MissingField],
        sent_at: datetime,
        template_type: str = "standard"
    ) -> Optional[FollowUp]:
        """
        Create a FollowUp record for missing essential fields.
        
        Args:
            evidence_id: ID of the evidence record
            missing_fields: List of missing essential fields
            sent_at: When the follow-up was sent
            template_type: Type of template used
            
        Returns:
            FollowUp record if successful, None otherwise
        """
        try:
            # Get evidence record
            evidence = self.evidence_repo.get_by_id(evidence_id)
            if not evidence:
                logger.error(f"Evidence record {evidence_id} not found")
                return None
            
            # Calculate response due date (>= 2 business days)
            response_due_at = self.calculate_response_due_date(sent_at)
            
            # Render message template
            message_template = self.render_message_template(
                missing_fields,
                evidence.reference_number or f"Evidence-{evidence_id}",
                template_type
            )
            
            # Create follow-up data
            follow_up_data = {
                "evidence_id": evidence_id,
                "status": FollowUpStatus.PENDING.value,
                "missing_fields": [{
                    "field_name": field.field_name,
                    "field_label": field.field_label,
                    "required_for": field.required_for
                } for field in missing_fields],
                "message_template": message_template,
                "sent_at": sent_at,
                "response_due_at": response_due_at,
                "reminder_sent_at": None,
                "response_received_at": None,
                "response_details": None,
                "created_at": datetime.utcnow(),
                "updated_at": datetime.utcnow()
            }
            
            # Create follow-up record
            follow_up = self.follow_up_repo.create(follow_up_data)
            
            logger.info(
                f"Created follow-up record {follow_up.id} for evidence {evidence_id}. "
                f"Missing fields: {len(missing_fields)}. "
                f"Response due: {response_due_at}"
            )
            
            return follow_up
            
        except Exception as e:
            logger.error(f"Error creating follow-up record for evidence {evidence_id}: {str(e)}")
            return None
    
    def move_to_follow_up_sent_status(self, evidence_id: int) -> bool:
        """
        Move work queue item to follow_up_sent status after creating FollowUp record.
        
        Args:
            evidence_id: ID of the evidence record
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Get work queue item for this evidence
            work_queue_item = self.work_queue_repo.get_by_evidence_id(evidence_id)
            if not work_queue_item:
                logger.warning(f"No work queue item found for evidence {evidence_id}")
                return False
            
            # Update work queue item status
            update_data = {
                "status": WorkQueueItemStatus.FOLLOW_UP_SENT.value,
                "updated_at": datetime.utcnow()
            }
            
            updated_item = self.work_queue_repo.update(work_queue_item.id, update_data)
            
            if updated_item:
                logger.info(
                    f"Moved work queue item {work_queue_item.id} to FOLLOW_UP_SENT status "
                    f"for evidence {evidence_id}"
                )
                return True
            else:
                logger.error(f"Failed to update work queue item {work_queue_item.id}")
                return False
                
        except Exception as e:
            logger.error(f"Error moving to follow_up_sent status for evidence {evidence_id}: {str(e)}")
            return False
    
    def check_and_create_follow_up(self, evidence_id: int) -> Dict:
        """
        Check for missing essential fields and create follow-up request if needed.
        
        Args:
            evidence_id: ID of the evidence record to check
            
        Returns:
            Dictionary with detection results
        """
        logger.info(f"Starting follow-up check for evidence {evidence_id}")
        
        try:
            # Get extraction results
            extraction_results = self.extraction_repo.get_by_evidence_id(evidence_id)
            if not extraction_results:
                logger.info(f"No extraction results for evidence {evidence_id}")
                return {
                    "success": False,
                    "message": "No extraction results found",
                    "follow_up_created": False,
                    "missing_field_count": 0
                }
            
            # Determine if this is a WC claim
            is_wc_claim = self.is_workers_compensation_claim(extraction_results)
            
            # Get missing essential fields
            missing_fields = self.get_missing_essential_fields(extraction_results, is_wc_claim)
            
            if not missing_fields:
                logger.info(f"No missing essential fields for evidence {evidence_id}")
                return {
                    "success": True,
                    "message": "All essential fields present",
                    "follow_up_created": False,
                    "missing_field_count": 0,
                    "is_wc_claim": is_wc_claim
                }
            
            # Create follow-up record
            sent_at = datetime.utcnow()
            follow_up = self.create_follow_up_record(
                evidence_id,
                missing_fields,
                sent_at,
                template_type="urgent" if len(missing_fields) > 3 else "standard"
            )
            
            if not follow_up:
                logger.error(f"Failed to create follow-up record for evidence {evidence_id}")
                return {
                    "success": False,
                    "message": "Failed to create follow-up record",
                    "follow_up_created": False,
                    "missing_field_count": len(missing_fields),
                    "is_wc_claim": is_wc_claim
                }
            
            # Move to follow_up_sent status
            status_updated = self.move_to_follow_up_sent_status(evidence_id)
            
            if status_updated:
                logger.info(f"Successfully created follow-up {follow_up.id} for evidence {evidence_id}")
                return {
                    "success": True,
                    "message": f"Follow-up created with {len(missing_fields)} missing field(s)",
                    "follow_up_created": True,
                    "follow_up_id": follow_up.id,
                    "missing_field_count": len(missing_fields),
                    "missing_fields": [field.field_name for field in missing_fields],
                    "response_due_at": follow_up.response_due_at.isoformat(),
                    "is_wc_claim": is_wc_claim
                }
            else:
                logger.warning(f"Follow-up created but status update failed for evidence {evidence_id}")
                return {
                    "success": False,
                    "message": "Follow-up created but status update failed",
                    "follow_up_created": True,
                    "follow_up_id": follow_up.id,
                    "missing_field_count": len(missing_fields),
                    "response_due_at": follow_up.response_due_at.isoformat(),
                    "is_wc_claim": is_wc_claim
                }
                
        except Exception as e:
            logger.error(f"Error checking and creating follow-up for evidence {evidence_id}: {str(e)}")
            return {
                "success": False,
                "message": f"Error: {str(e)}",
                "follow_up_created": False,
                "missing_field_count": 0
            }