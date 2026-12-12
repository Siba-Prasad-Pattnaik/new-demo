"""
Intake API endpoints for multi-channel intake (email, upload, direct).
"""
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from src.automation.models.intake import (
    DirectIntakeRequest,
    DirectIntakeResponse,
    EmailIntakeRequest,
    EmailIntakeResponse,
    UploadIntakeRequest,
    UploadIntakeResponse,
)
from src.automation.services.intake_service import IntakeService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/intake", tags=["intake"])


def get_intake_service() -> IntakeService:
    """Dependency injection for intake service."""
    # In a real implementation, this would load configuration and create service
    # For now, create a simple instance
    return IntakeService()


def verify_shared_secret(authorization: Optional[str] = None) -> bool:
    """
    Verify the shared secret for unauthenticated email intake.
    
    In production, this would check against a configured secret or signature.
    For development, we accept a placeholder value.
    """
    if not authorization:
        return False
    
    # Extract the secret from Authorization header (e.g., "Bearer SECRET123")
    try:
        scheme, secret = authorization.split(" ", 1)
        if scheme.lower() != "secret":
            return False
        
        # In production, compare against environment variable
        # For now, accept a placeholder
        return secret == "development-secret-placeholder"
    except (ValueError, AttributeError):
        return False


@router.post("/email", response_model=EmailIntakeResponse)
async def receive_email(
    request: EmailIntakeRequest,
    authorization: Optional[str] = None,
    intake_service: IntakeService = Depends(get_intake_service),
) -> EmailIntakeResponse:
    """
    Receive email intake.
    
    This endpoint is protected by a shared secret rather than user authentication.
    The authorization header should contain: "Secret <shared-secret>"
    """
    # Verify shared secret
    if not verify_shared_secret(authorization):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing shared secret",
        )
    
    try:
        result = await intake_service.process_email_intake(request)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Error processing email intake")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/upload", response_model=UploadIntakeResponse)
async def receive_upload(
    file: UploadFile = File(...),
    metadata: Optional[str] = Form(None),
    intake_service: IntakeService = Depends(get_intake_service),
) -> UploadIntakeResponse:
    """
    Receive file upload intake.
    
    Validates MIME type and file size.
    Metadata can be provided as JSON string.
    """
    # Validate MIME type
    allowed_mime_types = {
        "application/pdf",
        "image/jpeg",
        "image/png",
        "image/tiff",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    
    if file.content_type not in allowed_mime_types:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}. Allowed: {', '.join(allowed_mime_types)}",
        )
    
    # Validate file size (10MB limit)
    file_size = 0
    try:
        # Read chunk to check size
        chunk = await file.read(1024 * 1024 * 11)  # Read up to 11MB
        file_size = len(chunk)
        if file_size > 10 * 1024 * 1024:  # 10MB
            raise HTTPException(
                status_code=400,
                detail="File too large. Maximum size is 10MB",
            )
        
        # Reset file pointer for processing
        await file.seek(0)
        
    except Exception as e:
        logger.exception("Error reading upload file")
        raise HTTPException(status_code=400, detail="Error reading file")
    
    # Parse metadata if provided
    metadata_dict = {}
    if metadata:
        import json
        try:
            metadata_dict = json.loads(metadata)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid metadata JSON")
    
    # Create upload request
    upload_request = UploadIntakeRequest(
        filename=file.filename,
        content_type=file.content_type,
        file_size=file_size,
        metadata=metadata_dict,
    )
    
    try:
        # In a real implementation, we'd save the file and process it
        # For now, simulate processing
        result = await intake_service.process_upload_intake(upload_request, file)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Error processing upload intake")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/direct", response_model=DirectIntakeResponse)
async def receive_direct(
    request: DirectIntakeRequest,
    intake_service: IntakeService = Depends(get_intake_service),
) -> DirectIntakeResponse:
    """
    Receive direct intake (API integration).
    
    Returns a routing decision based on the request content.
    """
    try:
        result = await intake_service.process_direct_intake(request)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Error processing direct intake")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/channels")
async def list_channels() -> Dict[str, Any]:
    """
    List available intake channels and their configurations.
    """
    return {
        "channels": [
            {
                "id": "email",
                "name": "Email Intake",
                "description": "Receive emails with attachments",
                "auth_required": True,
                "auth_type": "shared_secret",
                "max_file_size": "25MB",
            },
            {
                "id": "upload",
                "name": "File Upload",
                "description": "Direct file upload via web interface",
                "auth_required": False,
                "auth_type": "none",
                "max_file_size": "10MB",
            },
            {
                "id": "direct",
                "name": "Direct API",
                "description": "Programmatic API integration",
                "auth_required": True,
                "auth_type": "jwt",
                "max_file_size": "N/A",
            },
        ]
    }