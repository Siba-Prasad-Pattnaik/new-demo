#!/usr/bin/env python3
"""
AI classification module for WC vs non-WC classification.
"""

import json
import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, validator

from src.automation.integrations.ai.langchain_client import get_ai_service

logger = logging.getLogger(__name__)


class ClassificationResult(BaseModel):
    """Structured output for document classification."""
    
    document_type: str = Field(
        description="Type of document: 'WC' for workers compensation, 'NON_WC' for other"
    )
    classification_confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence score between 0 and 1"
    )
    requires_review: bool = Field(
        description="Whether the classification requires manual review"
    )
    reasoning: str = Field(
        description="Brief explanation for the classification decision",
        default=""
    )
    
    @validator('document_type')
    def validate_document_type(cls, v):
        """Validate document type is either WC or NON_WC."""
        v = v.upper()
        if v not in ['WC', 'NON_WC']:
            raise ValueError("document_type must be 'WC' or 'NON_WC'")
        return v
    
    @validator('classification_confidence')
    def validate_confidence(cls, v):
        """Ensure confidence is within bounds."""
        if not 0.0 <= v <= 1.0:
            raise ValueError("classification_confidence must be between 0.0 and 1.0")
        return round(v, 4)
    
    def model_post_init(self, __context):
        """Set requires_review based on confidence threshold."""
        self.requires_review = self.classification_confidence < 0.85


class ClassificationService:
    """Service for classifying documents as WC vs non-WC."""
    
    PROMPT_VERSION = "1.0.0"
    
    def __init__(self):
        self.ai_service = get_ai_service()
        
    async def classify_document(
        self,
        document_text: str,
        document_metadata: Optional[Dict[str, Any]] = None
    ) -> ClassificationResult:
        """
        Classify a document as WC (workers compensation) or NON_WC.
        
        Args:
            document_text: The text content of the document
            document_metadata: Optional metadata about the document
            
        Returns:
            ClassificationResult with classification details
        """
        try:
            # Build the classification prompt
            prompt = self._build_classification_prompt(document_text, document_metadata)
            
            # Get structured response from AI
            response_text = await self.ai_service.generate_structured(
                prompt=prompt,
                system_prompt=self._build_system_prompt(),
                output_schema=ClassificationResult,
                temperature=0.1,
                prompt_version=self.PROMPT_VERSION,
                task_type="classification"
            )
            
            # Parse and validate response
            result_dict = json.loads(response_text)
            classification_result = ClassificationResult(**result_dict)
            
            # Log classification
            logger.info(
                f"Document classified as {classification_result.document_type} "
                f"with confidence {classification_result.classification_confidence:.4f} "
                f"(review needed: {classification_result.requires_review})"
            )
            
            return classification_result
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse AI response as JSON: {e}")
            # Fallback to conservative classification
            return ClassificationResult(
                document_type="NON_WC",
                classification_confidence=0.0,
                requires_review=True,
                reasoning="Failed to parse AI response"
            )
        except Exception as e:
            logger.error(f"Classification failed: {e}")
            # Fallback to conservative classification
            return ClassificationResult(
                document_type="NON_WC",
                classification_confidence=0.0,
                requires_review=True,
                reasoning=f"Classification error: {str(e)}"
            )
    
    def _build_system_prompt(self) -> str:
        """Build the system prompt for classification."""
        return """You are an expert document classifier for insurance claims. 
Your task is to analyze the provided document text and determine if it is related 
to Workers Compensation (WC) claims or not.

Provide your response ONLY in the following JSON format:
{
    "document_type": "WC" or "NON_WC",
    "classification_confidence": 0.0 to 1.0,
    "reasoning": "Brief explanation of your decision"
}

The 'requires_review' field will be automatically set to true if confidence < 0.85.

Consider these indicators for WC claims:
- References to workplace injuries, occupational illnesses
- Mentions of employer, workers compensation, work-related
- Medical reports related to work injuries
- Lost time from work due to injury
- Insurance claims with WC codes
- State-specific workers compensation forms

If uncertain or the document doesn't clearly indicate WC, classify as NON_WC."""
    
    def _build_classification_prompt(
        self,
        document_text: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """Build the user prompt for classification."""
        metadata_str = ""
        if metadata:
            metadata_str = "\nMetadata: " + json.dumps(metadata, default=str)
        
        # Limit document text for prompt
        text_preview = document_text[:2000] + ("..." if len(document_text) > 2000 else "")
        
        return f"""Please classify this document:

Document Text:
{text_preview}{metadata_str}

Provide your classification in the required JSON format."""


def get_classification_service() -> ClassificationService:
    """Get singleton classification service instance."""
    return ClassificationService()
