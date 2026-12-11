"""
Document classification service for WC vs non-WC claims.
Enforces confidence threshold 0.85 as per BRD.
"""
import logging
from dataclasses import dataclass
from typing import Literal, Optional, Dict, Any
from decimal import Decimal
from datetime import datetime

from src.automation.repositories.evidence_repository import EvidenceRepository
from src.automation.repositories.work_queue_repository import WorkQueueRepository
from src.automation.schemas.evidence import EvidenceRecord

logger = logging.getLogger(__name__)

ClassificationResult = Literal["WC", "NON_WC"]
REVIEW_THRESHOLD = Decimal("0.85")


@dataclass
class ClassificationResult:
    """Result of document classification."""
    classification: ClassificationResult
    confidence: Decimal
    requires_review: bool
    classification_reason: str = ""
    extracted_features: Dict[str, Any] = None


class ClassificationService:
    """Service for classifying documents as WC or non-WC."""
    
    def __init__(
        self,
        evidence_repository: EvidenceRepository,
        work_queue_repository: WorkQueueRepository,
    ):
        self.evidence_repository = evidence_repository
        self.work_queue_repository = work_queue_repository
    
    async def classify_document(
        self,
        evidence_id: int,
        document_text: str,
        document_metadata: Dict[str, Any],
    ) -> ClassificationResult:
        """
        Classify a document as WC (Workers Compensation) or NON_WC.
        
        Args:
            evidence_id: ID of the evidence record
            document_text: Extracted text from the document
            document_metadata: Document metadata including file type, size, etc.
            
        Returns:
            ClassificationResult with classification, confidence, and review flag
        """
        # Update evidence status to processing
        await self.evidence_repository.update_processing_status(
            evidence_id=evidence_id,
            processing_status="classification_in_progress",
        )
        
        try:
            # Analyze document for WC indicators
            confidence, classification, reason, features = await self._analyze_for_wc_indicators(
                document_text, document_metadata
            )
            
            # Determine if review is required
            requires_review = confidence < REVIEW_THRESHOLD
            
            result = ClassificationResult(
                classification=classification,
                confidence=confidence,
                requires_review=requires_review,
                classification_reason=reason,
                extracted_features=features,
            )
            
            # Update evidence record with classification results
            await self.evidence_repository.update_classification(
                evidence_id=evidence_id,
                classification=classification,
                classification_confidence=confidence,
                classification_reason=reason,
                requires_review=requires_review,
            )
            
            # Create work queue items for review if needed
            if requires_review:
                await self._create_review_queue_item(
                    evidence_id=evidence_id,
                    classification=classification,
                    confidence=confidence,
                    reason=f"Low confidence: {confidence:.3f} < {REVIEW_THRESHOLD}",
                )
            
            # Route non-WC to separate queue
            if classification == "NON_WC":
                await self._route_to_non_wc_queue(
                    evidence_id=evidence_id,
                    confidence=confidence,
                    reason=reason,
                )
            
            # Update processing status
            new_status = "classification_completed"
            await self.evidence_repository.update_processing_status(
                evidence_id=evidence_id,
                processing_status=new_status,
            )
            
            logger.info(
                f"Document {evidence_id} classified as {classification} "
                f"with confidence {confidence:.3f} "
                f"(requires_review={requires_review})"
            )
            
            return result
            
        except Exception as e:
            logger.error(f"Classification failed for evidence {evidence_id}: {e}")
            await self.evidence_repository.update_processing_status(
                evidence_id=evidence_id,
                processing_status="classification_failed",
                processing_error=str(e),
            )
            raise
    
    async def _analyze_for_wc_indicators(
        self,
        document_text: str,
        metadata: Dict[str, Any]
    ) -> tuple[Decimal, ClassificationResult, str, Dict[str, Any]]:
        """
        Analyze document for WC indicators and calculate confidence.
        
        This is a simplified implementation. In production, this would use
        more sophisticated NLP/ML models.
        """
        text = document_text.lower()
        features = {}
        
        # Define WC indicator keywords/phrases
        wc_indicators = [
            "workers compensation",
            "workers' compensation",
            "workplace injury",
            "occupational injury",
            "onsite accident",
            "work-related",
            "wcb",
            "wc claim",
            "comp claim",
            "employer liable",
            "industrial accident",
        ]
        
        non_wc_indicators = [
            "auto accident",
            "car accident",
            "motor vehicle",
            "mva",
            "slip and fall",
            "premises liability",
            "medical malpractice",
            "product liability",
            "general liability",
        ]
        
        # Count indicator matches
        wc_matches = sum(1 for indicator in wc_indicators if indicator in text)
        non_wc_matches = sum(1 for indicator in non_wc_indicators if indicator in text)
        
        # Calculate base confidence (0.5 = neutral)
        total_indicators = wc_matches + non_wc_matches
        if total_indicators > 0:
            wc_ratio = Decimal(str(wc_matches)) / Decimal(str(total_indicators))
            # Map ratio to 0.5-1.0 range for WC, 0.0-0.5 range for NON_WC
            if wc_matches > non_wc_matches:
                confidence = Decimal("0.5") + (wc_ratio * Decimal("0.5"))
                classification = "WC"
                reason = f"Found {wc_matches} WC indicators vs {non_wc_matches} non-WC indicators"
            else:
                confidence = Decimal("0.5") - (Decimal("1") - wc_ratio) * Decimal("0.5")
                classification = "NON_WC"
                reason = f"Found {non_wc_matches} non-WC indicators vs {wc_matches} WC indicators"
        else:
            # No clear indicators found
            confidence = Decimal("0.5")
            classification = "NON_WC"  # Default to non-WC when uncertain
            reason = "No clear WC or non-WC indicators found in document"
        
        # Adjust confidence based on document type if available
        doc_type = metadata.get("file_type", "").lower()
        if doc_type in ["pdf", "doc", "docx"]:
            # Standard document types get slight confidence boost
            confidence = min(Decimal("1"), confidence + Decimal("0.05"))
        elif doc_type in ["jpg", "png", "tiff"]:
            # Scanned images might have OCR errors
            confidence = max(Decimal("0"), confidence - Decimal("0.1"))
        
        features.update({
            "wc_indicators_found": wc_matches,
            "non_wc_indicators_found": non_wc_matches,
            "document_type": doc_type,
            "text_length": len(document_text),
        })
        
        return confidence, classification, reason, features
    
    async def _create_review_queue_item(
        self,
        evidence_id: int,
        classification: ClassificationResult,
        confidence: Decimal,
        reason: str,
    ) -> None:
        """Create a work queue item for manual review."""
        await self.work_queue_repository.create_item(
            reference_number=f"REF-{datetime.now().year}-{evidence_id:06d}",
            evidence_id=evidence_id,
            status="awaiting_review",
            classification=classification,
            confidence=confidence,
            review_reason=reason,
            priority="medium",
        )
        logger.info(f"Created review queue item for evidence {evidence_id}")
    
    async def _route_to_non_wc_queue(
        self,
        evidence_id: int,
        confidence: Decimal,
        reason: str,
    ) -> None:
        """Route non-WC claims to a separate processing queue."""
        await self.work_queue_repository.create_item(
            reference_number=f"REF-{datetime.now().year}-{evidence_id:06d}",
            evidence_id=evidence_id,
            status="queued_non_wc",
            classification="NON_WC",
            confidence=confidence,
            review_reason=reason,
            priority="low",
        )
        logger.info(f"Routed evidence {evidence_id} to non-WC queue")