"""AI suggestion API router."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from typing import Optional, Dict, Any, List

from api.deps import get_current_user, CurrentUser
from core.middleware import map_domain_exception
from automation.schemas.ai import AISuggestionRequest, AISuggestionResponse
from automation.services.ai_service import AISuggestionService

router = APIRouter()

@router.post(
    "/suggest-process",
    response_model=AISuggestionResponse,
    summary="Generate AI suggestions for process creation",
    tags=["AI Suggestions"]
)
def suggest_process(
    request: AISuggestionRequest,
    current_user: CurrentUser = Depends(get_current_user),
    ai_service: AISuggestionService = Depends(),
):
    """
    Generate AI-powered suggestions for creating a new process.
    
    This endpoint analyzes the input description and generates suggestions
    for process configuration, templates, and workflow steps.
    
    Args:
        request: The suggestion request containing the process description
        current_user: The authenticated user making the request
        ai_service: The AI suggestion service instance
        
    Returns:
        AISuggestionResponse containing AI-generated suggestions
        
    Raises:
        HTTPException: If the AI service fails or request is invalid
    """
    try:
        # Get organization ID from the current user
        organization_id = current_user.organization_id
        
        # Call the AI service to generate suggestions
        suggestions = ai_service.generate_suggestions(
            description=request.description,
            business_area=request.business_area,
            flow_type=request.flow_type,
            complexity=request.complexity,
            organization_id=organization_id,
            user_id=current_user.id
        )
        
        return suggestions
        
    except Exception as e:
        # Map domain exceptions to HTTP exceptions
        map_domain_exception(e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate AI suggestions: {str(e)}"
        )