"""
Duplicate Claim Detection Service
Detects duplicate claims by injured worker information and handles duplicate processing.
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

from sqlalchemy.orm import Session

from src.automation.models.work_queue import WorkQueueItem, WorkQueueItemStatus
from src.automation.models.evidence import EvidenceRecord
from src.automation.models.extraction import ExtractionResult
from src.automation.models.case_action import CaseAction, CaseActionType
from src.automation.repositories.work_queue_repository import WorkQueueRepository
from src.automation.repositories.evidence_repository import EvidenceRepository
from src.automation.repositories.extraction_repository import ExtractionRepository
from src.automation.repositories.case_action_repository import CaseActionRepository
from src.automation.integrations.clients.claims_client import ClaimsClient


logger = logging.getLogger(__name__)


@dataclass
class InjuredWorkerInfo:
    """Normalized injured worker information for duplicate detection."""
    normalized_name: str
    date_of_birth: Optional[str] = None
    ssn_last4: Optional[str] = None
    employer: Optional[str] = None
    
    def to_match_keys(self) -> List[Tuple[str, str]]:
        """Generate match keys for duplicate detection."""
        keys = []
        if self.normalized_name:
            keys.append(("normalized_name", self.normalized_name))
        if self.date_of_birth:
            keys.append(("date_of_birth", self.date_of_birth))
        if self.ssn_last4 and self.employer:
            keys.append(("ssn_last4_employer", f"{self.ssn_last4}_{self.employer}"))
        return keys


class DuplicateDetectionService:
    """Service for detecting duplicate claims by injured worker."""
    
    def __init__(
        self,
        db: Session,
        evidence_repo: Optional[EvidenceRepository] = None,
        extraction_repo: Optional[ExtractionRepository] = None,
        work_queue_repo: Optional[WorkQueueRepository] = None,
        case_action_repo: Optional[CaseActionRepository] = None,
        claims_client: Optional[ClaimsClient] = None
    ):
        self.db = db
        self.evidence_repo = evidence_repo or EvidenceRepository(db)
        self.extraction_repo = extraction_repo or ExtractionRepository(db)
        self.work_queue_repo = work_queue_repo or WorkQueueRepository(db)
        self.case_action_repo = case_action_repo or CaseActionRepository(db)
        self.claims_client = claims_client
        
    def normalize_name(self, name: str) -> str:
        """Normalize name for comparison."""
        if not name:
            return ""
        # Remove extra whitespace, convert to uppercase, remove non-alphabetic chars
        normalized = name.strip().upper()
        # Remove special characters and extra spaces
        import re
        normalized = re.sub(r'[^A-Z\s]', '', normalized)
        normalized = re.sub(r'\s+', ' ', normalized)
        return normalized
    
    def extract_injured_worker_info(self, evidence_id: int) -> Optional[InjuredWorkerInfo]:
        """
        Extract injured worker information from evidence and extraction results.
        
        Args:
            evidence_id: ID of the evidence record
            
        Returns:
            InjuredWorkerInfo if information can be extracted, None otherwise
        """
        try:
            # Get evidence record
            evidence = self.evidence_repo.get_by_id(evidence_id)
            if not evidence:
                logger.warning(f"Evidence record {evidence_id} not found")
                return None
            
            # Get extraction results for this evidence
            extraction_results = self.extraction_repo.get_by_evidence_id(evidence_id)
            if not extraction_results:
                logger.debug(f"No extraction results for evidence {evidence_id}")
                return None
            
            # Look for injured worker fields in extraction results
            injured_worker_data = {}
            for result in extraction_results:
                # Check common field names for injured worker info
                if result.field_name in ["injured_worker_name", "claimant_name", "employee_name"]:
                    injured_worker_data["name"] = result.field_value
                elif result.field_name in ["date_of_birth", "dob", "birth_date"]:
                    injured_worker_data["dob"] = result.field_value
                elif result.field_name in ["ssn", "social_security_number", "ssn_last4"]:
                    injured_worker_data["ssn"] = result.field_value
                elif result.field_name in ["employer", "employer_name"]:
                    injured_worker_data["employer"] = result.field_value
            
            # If name not found in extraction, check evidence metadata
            if "name" not in injured_worker_data and evidence.metadata:
                metadata = evidence.metadata
                if isinstance(metadata, dict):
                    if "injured_worker_name" in metadata:
                        injured_worker_data["name"] = metadata["injured_worker_name"]
                    elif "claimant_name" in metadata:
                        injured_worker_data["name"] = metadata["claimant_name"]
            
            if not injured_worker_data.get("name"):
                logger.debug(f"Injured worker name not found for evidence {evidence_id}")
                return None
            
            # Normalize name
            normalized_name = self.normalize_name(injured_worker_data["name"])
            
            return InjuredWorkerInfo(
                normalized_name=normalized_name,
                date_of_birth=injured_worker_data.get("dob"),
                ssn_last4=injured_worker_data.get("ssn")[-4:] if injured_worker_data.get("ssn") else None,
                employer=injured_worker_data.get("employer")
            )
            
        except Exception as e:
            logger.error(f"Error extracting injured worker info from evidence {evidence_id}: {str(e)}")
            return None
    
    def find_duplicate_claims(
        self,
        injured_worker_info: InjuredWorkerInfo,
        exclude_evidence_id: Optional[int] = None
    ) -> List[EvidenceRecord]:
        """
        Find duplicate claims by injured worker information.
        
        Args:
            injured_worker_info: Normalized injured worker information
            exclude_evidence_id: Evidence ID to exclude from search (current claim)
            
        Returns:
            List of duplicate evidence records
        """
        duplicates = []
        
        try:
            # Search by normalized name first
            if injured_worker_info.normalized_name:
                name_matches = self.evidence_repo.search_by_injured_worker_name(
                    injured_worker_info.normalized_name,
                    exclude_id=exclude_evidence_id
                )
                duplicates.extend(name_matches)
            
            # Search by date of birth if available
            if injured_worker_info.date_of_birth:
                dob_matches = self.evidence_repo.search_by_date_of_birth(
                    injured_worker_info.date_of_birth,
                    exclude_id=exclude_evidence_id
                )
                # Add only new duplicates not already found
                for match in dob_matches:
                    if match.id not in [d.id for d in duplicates]:
                        duplicates.append(match)
            
            # Search by SSN+employer combination if available
            if injured_worker_info.ssn_last4 and injured_worker_info.employer:
                ssn_employer_matches = self.evidence_repo.search_by_ssn_and_employer(
                    injured_worker_info.ssn_last4,
                    injured_worker_info.employer,
                    exclude_id=exclude_evidence_id
                )
                # Add only new duplicates not already found
                for match in ssn_employer_matches:
                    if match.id not in [d.id for d in duplicates]:
                        duplicates.append(match)
            
            # Check external claims system if configured
            if self.claims_client:
                try:
                    external_duplicates = self.claims_client.find_duplicate_claims(injured_worker_info)
                    # Map external results to evidence records if possible
                    # For now, we'll log them
                    if external_duplicates:
                        logger.info(f"Found {len(external_duplicates)} duplicate(s) in external claims system")
                except Exception as e:
                    logger.warning(f"Error checking external claims system: {str(e)}")
            
        except Exception as e:
            logger.error(f"Error finding duplicate claims: {str(e)}")
        
        return duplicates
    
    def process_duplicate(
        self,
        evidence_id: int,
        duplicate_evidence_ids: List[int],
        attention_reason: str = "Duplicate claim detected"
    ) -> Tuple[bool, Optional[WorkQueueItem], Optional[CaseAction]]:
        """
        Process a duplicate claim by setting attention reason and routing to work queue.
        
        Args:
            evidence_id: ID of the current evidence record
            duplicate_evidence_ids: IDs of duplicate evidence records found
            attention_reason: Reason for duplicate attention
            
        Returns:
            Tuple of (success, work_queue_item, case_action)
        """
        try:
            # Get the evidence record
            evidence = self.evidence_repo.get_by_id(evidence_id)
            if not evidence:
                logger.error(f"Evidence record {evidence_id} not found")
                return False, None, None
            
            # Update evidence record with duplicate attention reason
            update_data = {
                "attention_reason": attention_reason,
                "is_duplicate": True,
                "duplicate_of_ids": duplicate_evidence_ids,
                "updated_at": datetime.utcnow()
            }
            
            updated_evidence = self.evidence_repo.update(evidence_id, update_data)
            if not updated_evidence:
                logger.error(f"Failed to update evidence record {evidence_id}")
                return False, None, None
            
            # Create or update work queue item
            work_queue_item = self.work_queue_repo.get_by_evidence_id(evidence_id)
            if work_queue_item:
                # Update existing work queue item
                update_data = {
                    "status": WorkQueueItemStatus.NEEDS_REVIEW.value,
                    "priority": "high",  # Duplicates get high priority
                    "attention_reason": attention_reason,
                    "updated_at": datetime.utcnow()
                }
                work_queue_item = self.work_queue_repo.update(work_queue_item.id, update_data)
            else:
                # Create new work queue item
                work_queue_data = {
                    "evidence_id": evidence_id,
                    "reference_number": evidence.reference_number or f"REF-{datetime.now().year}-{evidence_id:06d}",
                    "status": WorkQueueItemStatus.NEEDS_REVIEW.value,
                    "priority": "high",
                    "attention_reason": attention_reason,
                    "queue_type": "duplicate_review",
                    "assigned_to": None,
                    "created_at": datetime.utcnow(),
                    "updated_at": datetime.utcnow()
                }
                work_queue_item = self.work_queue_repo.create(work_queue_data)
            
            # Create case action record
            case_action_data = {
                "evidence_id": evidence_id,
                "action_type": CaseActionType.DUPLICATE_DETECTED.value,
                "action_details": {
                    "duplicate_evidence_ids": duplicate_evidence_ids,
                    "attention_reason": attention_reason,
                    "detected_at": datetime.utcnow().isoformat()
                },
                "performed_by": None,  # System action
                "performed_at": datetime.utcnow()
            }
            
            case_action = self.case_action_repo.create(case_action_data)
            
            logger.info(
                f"Processed duplicate for evidence {evidence_id}. "
                f"Found {len(duplicate_evidence_ids)} duplicate(s). "
                f"Work queue item: {work_queue_item.id if work_queue_item else 'none'}. "
                f"Case action: {case_action.id if case_action else 'none'}."
            )
            
            return True, work_queue_item, case_action
            
        except Exception as e:
            logger.error(f"Error processing duplicate for evidence {evidence_id}: {str(e)}")
            return False, None, None
    
    def detect_and_process_duplicate(self, evidence_id: int) -> Dict:
        """
        Detect and process duplicate claims for given evidence.
        
        Args:
            evidence_id: ID of the evidence record to check
            
        Returns:
            Dictionary with detection results
        """
        logger.info(f"Starting duplicate detection for evidence {evidence_id}")
        
        # Extract injured worker information
        injured_worker_info = self.extract_injured_worker_info(evidence_id)
        if not injured_worker_info:
            logger.info(f"No injured worker info extracted for evidence {evidence_id}")
            return {
                "success": False,
                "message": "No injured worker information found",
                "is_duplicate": False,
                "duplicate_count": 0
            }
        
        # Find duplicate claims
        duplicates = self.find_duplicate_claims(injured_worker_info, exclude_evidence_id=evidence_id)
        
        if not duplicates:
            logger.info(f"No duplicates found for evidence {evidence_id}")
            return {
                "success": True,
                "message": "No duplicates found",
                "is_duplicate": False,
                "duplicate_count": 0,
                "injured_worker_info": {
                    "normalized_name": injured_worker_info.normalized_name,
                    "has_dob": injured_worker_info.date_of_birth is not None,
                    "has_ssn_last4": injured_worker_info.ssn_last4 is not None,
                    "has_employer": injured_worker_info.employer is not None
                }
            }
        
        # Process duplicate
        duplicate_ids = [dup.id for dup in duplicates]
        success, work_queue_item, case_action = self.process_duplicate(
            evidence_id,
            duplicate_ids,
            attention_reason=f"Duplicate claim detected. Matches with evidence IDs: {', '.join(map(str, duplicate_ids))}"
        )
        
        if success:
            logger.info(f"Successfully processed duplicate for evidence {evidence_id}. Found {len(duplicates)} duplicate(s).")
            return {
                "success": True,
                "message": f"Duplicate detected and processed",
                "is_duplicate": True,
                "duplicate_count": len(duplicates),
                "duplicate_evidence_ids": duplicate_ids,
                "work_queue_item_id": work_queue_item.id if work_queue_item else None,
                "case_action_id": case_action.id if case_action else None,
                "injured_worker_info": {
                    "normalized_name": injured_worker_info.normalized_name,
                    "has_dob": injured_worker_info.date_of_birth is not None,
                    "has_ssn_last4": injured_worker_info.ssn_last4 is not None,
                    "has_employer": injured_worker_info.employer is not None
                }
            }
        else:
            logger.error(f"Failed to process duplicate for evidence {evidence_id}")
            return {
                "success": False,
                "message": "Failed to process duplicate",
                "is_duplicate": True,
                "duplicate_count": len(duplicates),
                "duplicate_evidence_ids": duplicate_ids
            }