"""
AI Suggestion Service for template matching and ranking.

This service integrates with the AI abstraction layer to provide
template suggestions based on document content with confidence scoring.
"""

import logging
from typing import List, Optional, Dict, Any
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field, validator
from src.automation.integrations.ai.suggestion import (
    SuggestionService,
    get_suggestion_service,
    TemplateMatch,
    SuggestionResult,
    SuggestionConfidence
)
from src.automation.integrations.ai.classification import (
    ClassificationService,
    get_classification_service,
    ClassificationResult
)
from src.automation.integrations.ai.extraction import (
    ExtractionService,
    get_extraction_service,
    ExtractionResult
)
from src.automation.core.config import settings

logger = logging.getLogger(__name__)


class TemplateSuggestion(BaseModel):
    """Suggestion for a template based on document analysis."""
    template_id: str = Field(..., description="ID of the suggested template")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score (0-1)")
    description: str = Field(..., description="Human-readable description of match")
    matched_fields: List[str] = Field(default_factory=list, description="Fields that contributed to match")
    reasoning: Optional[str] = Field(None, description="AI's reasoning for the suggestion")
    content_similarity: Optional[float] = Field(None, ge=0.0, le=1.0, description="Cosine similarity score")
    structural_similarity: Optional[float] = Field(None, ge=0.0, le=1.0, description="Structural similarity score")

    @validator("confidence")
    def round_confidence(cls, v):
        """Round confidence to 3 decimal places."""
        return round(v, 3)


class DocumentAnalysis(BaseModel):
    """Complete document analysis including classification, extraction, and suggestions."""
    document_id: str
    classification: ClassificationResult
    extraction: ExtractionResult
    suggestions: List[TemplateSuggestion]
    analysis_timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)


@dataclass
class AISuggestionService:
    """Main service for AI-powered template suggestions."""
    
    def __init__(
        self,
        suggestion_service: Optional[SuggestionService] = None,
        classification_service: Optional[ClassificationService] = None,
        extraction_service: Optional[ExtractionService] = None
    ):
        """Initialize services."""
        self.suggestion_service = suggestion_service or get_suggestion_service()
        self.classification_service = classification_service or get_classification_service()
        self.extraction_service = extraction_service or get_extraction_service()
        
        logger.info("AISuggestionService initialized")
    
    async def analyze_document(
        self,
        document_text: str,
        document_title: Optional[str] = None,
        document_type: Optional[str] = None,
        template_catalogue_id: Optional[str] = None,
        user_context: Optional[Dict[str, Any]] = None
    ) -> DocumentAnalysis:
        """
        Perform comprehensive document analysis.
        
        Steps:
        1. Classify document (WC vs non-WC)
        2. Extract structured data from document
        3. Generate template suggestions based on content
        """
        logger.info(f"Starting document analysis for doc: {document_title or 'untitled'}")
        
        # Step 1: Classification
        classification_result = await self.classification_service.classify_document(
            document_text=document_text,
            document_title=document_title,
            user_context=user_context
        )
        
        logger.info(f"Classification complete: {classification_result.document_type} "
                   f"(confidence: {classification_result.confidence:.3f})")
        
        # Step 2: Extraction
        extraction_result = await self.extraction_service.extract_fields(
            document_text=document_text,
            classification_result=classification_result,
            user_context=user_context
        )
        
        logger.info(f"Extraction complete: {len(extraction_result.fields)} fields extracted")
        
        # Step 3: Suggestions
        suggestion_result = await self.suggestion_service.suggest_templates(
            document_text=document_text,
            extracted_fields=extraction_result.fields,
            classification_result=classification_result,
            template_catalogue_id=template_catalogue_id,
            user_context=user_context
        )
        
        logger.info(f"Suggestion complete: {len(suggestion_result.matches)} matches found")
        
        # Convert TemplateMatch to TemplateSuggestion
        suggestions = []
        for match in suggestion_result.matches:
            suggestion = TemplateSuggestion(
                template_id=match.template_id,
                confidence=match.confidence.value,
                description=self._generate_suggestion_description(match),
                matched_fields=match.matched_fields,
                reasoning=match.reasoning,
                content_similarity=match.content_similarity,
                structural_similarity=match.structural_similarity
            )
            suggestions.append(suggestion)
        
        # Sort by confidence (descending)
        suggestions.sort(key=lambda x: x.confidence, reverse=True)
        
        # Create document analysis result
        analysis = DocumentAnalysis(
            document_id=f"doc_{int(datetime.utcnow().timestamp())}",
            classification=classification_result,
            extraction=extraction_result,
            suggestions=suggestions,
            metadata={
                "document_title": document_title,
                "document_type": document_type,
                "template_catalogue_id": template_catalogue_id,
                "user_context_keys": list(user_context.keys()) if user_context else []
            }
        )
        
        logger.info(f"Document analysis complete with {len(suggestions)} suggestions")
        return analysis
    
    async def get_template_suggestions(
        self,
        document_text: str,
        template_catalogue_id: Optional[str] = None,
        max_suggestions: int = 5,
        min_confidence: float = 0.3
    ) -> List[TemplateSuggestion]:
        """
        Get template suggestions for a document.
        
        This is a simplified wrapper around analyze_document that
        returns only the suggestions portion.
        """
        try:
            analysis = await self.analyze_document(
                document_text=document_text,
                template_catalogue_id=template_catalogue_id
            )
            
            # Filter by minimum confidence and limit results
            filtered_suggestions = [
                s for s in analysis.suggestions 
                if s.confidence >= min_confidence
            ][:max_suggestions]
            
            return filtered_suggestions
            
        except Exception as e:
            logger.error(f"Error getting template suggestions: {e}")
            raise
    
    def _generate_suggestion_description(self, match: TemplateMatch) -> str:
        """Generate human-readable description for a template match."""
        confidence_level = match.confidence.name.lower().replace("_", " ")
        
        if match.confidence == SuggestionConfidence.HIGH:
            description = f"Strong match ({len(match.matched_fields)} key fields)"
        elif match.confidence == SuggestionConfidence.MEDIUM:
            description = f"Good match based on {len(match.matched_fields)} fields"
        elif match.confidence == SuggestionConfidence.LOW:
            description = f"Potential match ({len(match.matched_fields)} fields)"
        else:
            description = f"Possible match"
        
        return f"{confidence_level.title()} confidence: {description}"
    
    async def process_upload(
        self,
        file_content: str,
        filename: str,
        upload_source: str = "unknown",
        user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Process an uploaded document for intake workflow.
        
        This method is specifically designed for the intake/upload hook
        mentioned in the task requirements.
        """
        logger.info(f"Processing upload: {filename} from {upload_source}")
        
        try:
            # Perform comprehensive analysis
            analysis = await self.analyze_document(
                document_text=file_content,
                document_title=filename,
                user_context={
                    "upload_source": upload_source,
                    "user_id": user_id,
                    "filename": filename,
                    "timestamp": datetime.utcnow().isoformat()
                }
            )
            
            # Create simplified response for intake workflow
            top_suggestion = analysis.suggestions[0] if analysis.suggestions else None
            
            intake_result = {
                "document_id": analysis.document_id,
                "classification": {
                    "document_type": analysis.classification.document_type.value,
                    "confidence": analysis.classification.confidence,
                    "requires_review": analysis.classification.requires_review
                },
                "extraction_summary": {
                    "field_count": len(analysis.extraction.fields),
                    "high_confidence_fields": len([
                        f for f in analysis.extraction.fields 
                        if f.confidence >= 0.85
                    ]),
                    "extracted_entity_types": list(set(
                        f.field_type for f in analysis.extraction.fields
                    ))
                },
                "suggestions": [
                    {
                        "template_id": s.template_id,
                        "confidence": s.confidence,
                        "description": s.description
                    }
                    for s in analysis.suggestions[:3]  # Top 3 only
                ],
                "top_suggestion": {
                    "template_id": top_suggestion.template_id,
                    "confidence": top_suggestion.confidence,
                    "description": top_suggestion.description
                } if top_suggestion else None,
                "analysis_timestamp": analysis.analysis_timestamp.isoformat(),
                "metadata": analysis.metadata
            }
            
            logger.info(f"Upload processing complete for {filename}")
            return intake_result
            
        except Exception as e:
            logger.error(f"Error processing upload {filename}: {e}")
            raise


# Factory function for dependency injection
def get_ai_suggestion_service() -> AISuggestionService:
    """Get singleton instance of AI suggestion service."""
    _service_instance = None
    
    def create_service():
        return AISuggestionService()
    
    return create_service()