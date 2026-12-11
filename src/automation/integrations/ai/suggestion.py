"""
Template suggestion service with ranked matches using AI.
"""

import logging
from datetime import datetime
from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, validator

from src.automation.integrations.ai.langchain_client import get_ai_service

logger = logging.getLogger(__name__)


class SuggestionConfidence(str, Enum):
    """Confidence levels for template suggestions."""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TemplateMatch(BaseModel):
    """Individual template match result."""
    template_id: str = Field(description="Unique identifier of the template")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score from 0.0 to 1.0")
    confidence_level: SuggestionConfidence = Field(description="Confidence category")
    description: str = Field(description="Human-readable description of why this template matches")
    relevance_score: float = Field(ge=0.0, description="Composite relevance score")
    matched_keywords: List[str] = Field(default_factory=list, description="Keywords that matched")
    category: Optional[str] = Field(default=None, description="Template category")
    
    @validator("confidence_level")
    def assign_confidence_level(cls, v, values):
        """Assign confidence level based on numeric score."""
        if "confidence" in values:
            score = values["confidence"]
            if score >= 0.8:
                return SuggestionConfidence.HIGH
            elif score >= 0.6:
                return SuggestionConfidence.MEDIUM
            else:
                return SuggestionConfidence.LOW
        return v


class SuggestionResult(BaseModel):
    """Result of template suggestion request."""
    query: str = Field(description="Original query text")
    suggestions: List[TemplateMatch] = Field(description="Ranked template matches")
    total_suggestions: int = Field(description="Total number of suggestions returned")
    processing_time_ms: float = Field(description="Processing time in milliseconds")
    prompt_version: str = Field(description="Version of the prompt used")


class TemplateCatalogue:
    """Active template catalogue for matching."""
    
    def __init__(self, templates: List[Dict[str, Any]]):
        self.templates = templates
        self._indexed = self._build_index()
    
    def _build_index(self) -> Dict[str, Dict[str, Any]]:
        """Build index of templates by ID."""
        return {template["id"]: template for template in self.templates}
    
    def get_template(self, template_id: str) -> Optional[Dict[str, Any]]:
        """Get template by ID."""
        return self._indexed.get(template_id)
    
    def get_all_templates(self) -> List[Dict[str, Any]]:
        """Get all templates."""
        return self.templates
    
    def get_templates_by_category(self, category: str) -> List[Dict[str, Any]]:
        """Get templates by category."""
        return [t for t in self.templates if t.get("category") == category]


class SuggestionService:
    """Service for generating ranked template suggestions using AI."""
    
    def __init__(self, cache_ttl: int = 3600):
        self.ai_service = get_ai_service()
        self.cache_ttl = cache_ttl
        self.prompt_version = "v1.0.0"  # Versioned prompt
    
    async def suggest_templates(
        self,
        query: str,
        template_catalogue: TemplateCatalogue,
        max_suggestions: int = 5,
        min_confidence: float = 0.3
    ) -> SuggestionResult:
        """
        Generate ranked template suggestions for a given query.
        
        Args:
            query: User query or document text
            template_catalogue: Active template catalogue
            max_suggestions: Maximum number of suggestions to return
            min_confidence: Minimum confidence threshold
        
        Returns:
            SuggestionResult with ranked template matches
        """
        start_time = time.time()
        
        # Prepare prompt with template catalogue
        templates_json = json.dumps(template_catalogue.get_all_templates(), indent=2)
        
        prompt = f"""
        You are a template matching assistant for an insurance claims automation system.
        
        QUERY: "{query}"
        
        AVAILABLE TEMPLATES (JSON format):
        {templates_json}
        
        Your task is to analyze the query and match it to the most relevant templates.
        For each template, provide:
        1. A relevance score from 0.0 to 1.0 (higher is more relevant)
        2. Confidence level (high/medium/low)
        3. A brief description of why this template matches
        4. Keywords from the query that match template features
        
        Return your analysis as a JSON array of template matches, each with:
        - template_id: string (from the templates list)
        - confidence: float (0-1)
        - description: string
        - matched_keywords: array of strings
        - category: string (if available)
        
        Only include templates with confidence >= {min_confidence}.
        Sort by confidence descending.
        Return at most {max_suggestions} matches.
        """
        
        try:
            # Call AI service
            response, _ = await self.ai_service.call_with_prompt(
                prompt=prompt,
                system_prompt="""You are a precise template matching assistant. 
                Return only valid JSON, no additional commentary.
                Validate that template IDs exist in the provided catalogue.
                Be conservative with confidence scores.""",
                prompt_version=self.prompt_version,
                temperature=0.1,
                max_tokens=2000
            )
            
            # Parse and validate response
            suggestions_data = self._parse_and_validate_response(response, template_catalogue)
            
            # Calculate relevance scores
            ranked_suggestions = self._rank_suggestions(suggestions_data, query)
            
            # Filter by minimum confidence
            filtered_suggestions = [
                suggestion for suggestion in ranked_suggestions 
                if suggestion["confidence"] >= min_confidence
            ][:max_suggestions]
            
            # Convert to TemplateMatch objects
            suggestions = []
            for suggestion_data in filtered_suggestions:
                suggestion = TemplateMatch(
                    template_id=suggestion_data["template_id"],
                    confidence=suggestion_data["confidence"],
                    description=suggestion_data["description"],
                    relevance_score=suggestion_data.get("relevance_score", suggestion_data["confidence"]),
                    matched_keywords=suggestion_data.get("matched_keywords", []),
                    category=suggestion_data.get("category")
                )
                suggestions.append(suggestion)
            
            processing_time_ms = (time.time() - start_time) * 1000
            
            return SuggestionResult(
                query=query,
                suggestions=suggestions,
                total_suggestions=len(suggestions),
                processing_time_ms=processing_time_ms,
                prompt_version=self.prompt_version
            )
            
        except Exception as e:
            logger.error(f"Template suggestion failed: {e}")
            # Return empty result on failure
            return SuggestionResult(
                query=query,
                suggestions=[],
                total_suggestions=0,
                processing_time_ms=0,
                prompt_version=self.prompt_version
            )
    
    def _parse_and_validate_response(
        self, 
        response: str, 
        template_catalogue: TemplateCatalogue
    ) -> List[Dict[str, Any]]:
        """
        Parse AI response and validate against template catalogue.
        
        Args:
            response: Raw AI response
            template_catalogue: Template catalogue for validation
        
        Returns:
            List of validated suggestion data
        
        Raises:
            ValueError: If response is invalid or contains non-existent template IDs
        """
        try:
            suggestions = json.loads(response)
            if not isinstance(suggestions, list):
                raise ValueError("Response is not a JSON array")
            
            validated_suggestions = []
            for suggestion in suggestions:
                # Validate required fields
                if not all(key in suggestion for key in ["template_id", "confidence", "description"]):
                    logger.warning(f"Suggestion missing required fields: {suggestion}")
                    continue
                
                # Validate template ID exists
                template = template_catalogue.get_template(suggestion["template_id"])
                if not template:
                    logger.warning(f"Template ID {suggestion['template_id']} not found in catalogue")
                    continue
                
                # Validate confidence range
                confidence = float(suggestion["confidence"])
                if confidence < 0.0 or confidence > 1.0:
                    logger.warning(f"Confidence {confidence} out of range for template {suggestion['template_id']}")
                    continue
                
                # Add template category if available
                if "category" not in suggestion and "category" in template:
                    suggestion["category"] = template["category"]
                
                validated_suggestions.append(suggestion)
            
            return validated_suggestions
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse AI response as JSON: {e}")
            raise ValueError(f"Invalid JSON response: {e}")
    
    def _rank_suggestions(
        self, 
        suggestions: List[Dict[str, Any]], 
        query: str
    ) -> List[Dict[str, Any]]:
        """
        Rank suggestions by composite relevance score.
        
        Args:
            Suggestions: List of validated suggestion data
            query: Original query text
        
        Returns:
            Suggestions ranked by relevance score descending
        """
        # Simple ranking - could be enhanced with keyword matching, semantic similarity, etc.
        for suggestion in suggestions:
            base_score = suggestion["confidence"]
            # Simple boost for longer descriptions (more detailed matching)
            description_boost = min(len(suggestion["description"]) / 100, 0.1)
            # Boost for keyword matches
            keyword_boost = min(len(suggestion.get("matched_keywords", [])) * 0.05, 0.15)
            
            relevance_score = base_score + description_boost + keyword_boost
            suggestion["relevance_score"] = min(relevance_score, 1.0)
        
        return sorted(suggestions, key=lambda x: x["relevance_score"], reverse=True)


# Import time module here since we need it above
import time
import json


def get_suggestion_service() -> SuggestionService:
    """Factory function to get suggestion service instance."""
    from src.automation.core.config import settings
    
    return SuggestionService(
        cache_ttl=settings.AI_CACHE_TTL or 3600
    )