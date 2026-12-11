"""
Core middleware for FastAPI application.

Provides global exception handling, request/response logging,
and correlation ID management.
"""
import uuid
import time
import logging
from typing import Any, Dict, Optional, Tuple
from fastapi import Request, Response, HTTPException
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .exceptions import (
    DomainException,
    UnauthorizedException,
    ForbiddenException,
    InvalidTokenException,
    ExpiredTokenException,
    InsufficientPermissionsException,
    ResourceNotFoundException,
    ValidationFailedException,
    create_error_response,
    ErrorCode
)
from .security import (
    get_current_user,
    get_organization_id,
    validate_token
)

logger = logging.getLogger(__name__)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Middleware that adds a correlation ID to each request.
    
    The correlation ID is used to trace requests through the system
    and appears in logs and error responses.
    """
    
    async def dispatch(self, request: Request, call_next):
        # Generate correlation ID if not present in headers
        correlation_id = request.headers.get("X-Correlation-Id")
        if not correlation_id:
            correlation_id = str(uuid.uuid4())
        
        # Add correlation ID to request state
        request.state.correlation_id = correlation_id
        
        # Add to logger context
        extra = {"correlation_id": correlation_id}
        
        # Log request
        request_start_time = time.time()
        logger.info(
            f"Request started: {request.method} {request.url.path}",
            extra=extra
        )
        
        try:
            response = await call_next(request)
            
            # Add correlation ID to response headers
            response.headers["X-Correlation-Id"] = correlation_id
            
            # Log response time
            request_time = time.time() - request_start_time
            logger.info(
                f"Request completed: {request.method} {request.url.path} "
                f"status={response.status_code} time={request_time:.3f}s",
                extra=extra
            )
            
            return response
            
        except Exception as e:
            logger.error(
                f"Request failed: {request.method} {request.url.path} - {str(e)}",
                extra=extra,
                exc_info=True
            )
            raise


class ExceptionHandlingMiddleware(BaseHTTPMiddleware):
    """
    Middleware that catches exceptions and formats them into
    the standard error envelope.
    """
    
    async def dispatch(self, request: Request, call_next):
        try:
            return await call_next(request)
            
        except DomainException as e:
            # Domain exceptions are already formatted properly
            status_code, error_response = e.to_http_response()
            return JSONResponse(
                status_code=status_code,
                content=error_response,
                headers={"X-Correlation-Id": getattr(request.state, "correlation_id", "unknown")}
            )
            
        except HTTPException as e:
            # FastAPI HTTP exceptions
            correlation_id = getattr(request.state, "correlation_id", "unknown")
            error_response = create_error_response(
                code=ErrorCode.INTERNAL_ERROR,
                message=e.detail or "HTTP Error",
                details={"status_code": e.status_code},
                correlation_id=correlation_id
            )
            return JSONResponse(
                status_code=e.status_code,
                content=error_response,
                headers={"X-Correlation-Id": correlation_id}
            )
            
        except Exception as e:
            # Unhandled exceptions
            correlation_id = getattr(request.state, "correlation_id", "unknown")
            logger.error(
                f"Unhandled exception: {str(e)}",
                extra={"correlation_id": correlation_id},
                exc_info=True
            )
            
            error_response = create_error_response(
                code=ErrorCode.INTERNAL_ERROR,
                message="Internal server error",
                details={"error_type": type(e).__name__},
                correlation_id=correlation_id
            )
            return JSONResponse(
                status_code=500,
                content=error_response,
                headers={"X-Correlation-Id": correlation_id}
            )


class AuthenticationMiddleware(BaseHTTPMiddleware):
    """
    Middleware that validates JWT tokens and extracts user context.
    
    This middleware validates the Authorization header and adds
    user information to the request state for downstream handlers.
    """
    
    async def dispatch(self, request: Request, call_next):
        # Skip authentication for certain paths
        if request.url.path in [
            "/docs",
            "/redoc",
            "/openapi.json",
            "/health",
            "/api/v1/auth/token",
            "/api/v1/auth/refresh"
        ]:
            return await call_next(request)
        
        # Extract token from Authorization header
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            # Allow unauthenticated access to public endpoints
            # Admin endpoints will be protected by require_roles decorator
            return await call_next(request)
        
        try:
            token = auth_header[7:]  # Remove "Bearer " prefix
            
            # Validate token and extract claims
            payload = validate_token(token)
            request.state.user_id = payload.get("sub")
            request.state.organization_id = payload.get("organization_id")
            request.state.roles = payload.get("roles", [])
            request.state.scopes = payload.get("scopes", [])
            
            # Add user info to request state
            request.state.authenticated = True
            
        except Exception as e:
            # Authentication failed, but we still continue
            # Authorization will be enforced by require_roles decorators
            request.state.authenticated = False
            logger.warning(f"Authentication failed: {str(e)}")
        
        return await call_next(request)


def setup_middleware(app):
    """
    Setup all middleware in the correct order.
    
    The order matters:
    1. CorrelationIdMiddleware (adds correlation ID, logs request start)
    2. AuthenticationMiddleware (validates tokens)
    3. ExceptionHandlingMiddleware (catches and formats exceptions)
    """
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(AuthenticationMiddleware)
    app.add_middleware(ExceptionHandlingMiddleware)
    
    return app


# Convenience functions for accessing request state
def get_correlation_id(request: Request) -> str:
    """Get correlation ID from request state."""
    return getattr(request.state, "correlation_id", "unknown")


def get_request_user(request: Request) -> Optional[Dict[str, Any]]:
    """Get user information from request state."""
    if hasattr(request.state, "authenticated") and request.state.authenticated:
        return {
            "user_id": request.state.user_id,
            "organization_id": request.state.organization_id,
            "roles": request.state.roles,
            "scopes": request.state.scopes
        }
    return None


def is_authenticated(request: Request) -> bool:
    """Check if request is authenticated."""
    return hasattr(request.state, "authenticated") and request.state.authenticated