"""Claims System Integration Client.

Implements claim creation, policy issuance, and injured-worker lookup
against external claims management systems via configured protocol (REST/SOAP).
"""

import json
import logging
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union
from uuid import uuid4

from pydantic import BaseModel, Field

from .base import BaseIntegrationClient, IntegrationClientConfig, IntegrationError
from src.automation.schemas.bind_configuration import BindConfiguration
from src.automation.schemas.evidence import ExtractedData

logger = logging.getLogger(__name__)


class ClaimsProtocol(str, Enum):
    """Supported protocol types for claims system integration."""
    REST = "rest"
    SOAP = "soap"
    SAPI = "sapi"  # Service API (proprietary)
    FTP_BATCH = "ftp_batch"


class ClaimLookupType(str, Enum):
    """Types of claim lookups supported."""
    BY_INJURED_WORKER = "injured_worker"
    BY_POLICY_NUMBER = "policy_number"
    BY_CLAIM_NUMBER = "claim_number"
    BY_INCIDENT_DATE = "incident_date"


class ClaimCreationRequest(BaseModel):
    """Request model for creating a new claim."""
    reference_number: str = Field(..., description="Internal reference number")
    claim_type: str = Field(..., description="WC, non-WC, auto, etc.")
    incident_date: datetime = Field(..., description="Date of incident")
    reported_date: datetime = Field(..., description="Date reported")
    injured_worker_name: str = Field(..., description="Full name of injured worker")
    injured_worker_dob: Optional[datetime] = Field(None, description="Date of birth")
    injured_worker_ssn_last4: Optional[str] = Field(None, description="Last 4 digits of SSN")
    employer_name: str = Field(..., description="Employer/insured name")
    employer_policy_number: Optional[str] = Field(None, description="Policy number")
    description: str = Field(..., description="Incident description")
    evidence_extracted_data: Optional[ExtractedData] = Field(None, description="Extracted evidence data")
    idempotency_key: str = Field(default_factory=lambda: str(uuid4()), description="Idempotency key")
    bind_configuration: Optional[BindConfiguration] = Field(None, description="Bind configuration for mapping")
    additional_data: Dict[str, Any] = Field(default_factory=dict, description="Additional claim data")


class ClaimCreationResponse(BaseModel):
    """Response model for claim creation."""
    success: bool = Field(..., description="Whether creation succeeded")
    external_claim_id: Optional[str] = Field(None, description="External system claim ID")
    claim_number: Optional[str] = Field(None, description="Generated claim number")
    policy_number: Optional[str] = Field(None, description="Associated policy number")
    message: str = Field(..., description="Result message")
    timestamp: datetime = Field(default_factory=datetime.now, description="Response timestamp")
    idempotency_key: str = Field(..., description="Idempotency key used")
    retry_attempt: int = Field(default=0, description="Number of retry attempts")


class PolicyIssuanceRequest(BaseModel):
    """Request model for policy issuance."""
    policy_number: str = Field(..., description="Policy number")
    effective_date: datetime = Field(..., description="Policy effective date")
    expiration_date: datetime = Field(..., description="Policy expiration date")
    insured_name: str = Field(..., description="Name of insured")
    insured_address: str = Field(..., description="Address of insured")
    coverage_details: Dict[str, Any] = Field(..., description="Coverage details")
    premium_amount: float = Field(..., description="Premium amount")
    payment_terms: str = Field(..., description="Payment terms")
    idempotency_key: str = Field(default_factory=lambda: str(uuid4()), description="Idempotency key")


class PolicyIssuanceResponse(BaseModel):
    """Response model for policy issuance."""
    success: bool = Field(..., description="Whether issuance succeeded")
    policy_id: Optional[str] = Field(None, description="External system policy ID")
    policy_status: str = Field(..., description="Policy status")
    message: str = Field(..., description="Result message")
    timestamp: datetime = Field(default_factory=datetime.now, description="Response timestamp")


class InjuredWorkerLookupRequest(BaseModel):
    """Request model for injured worker lookup."""
    lookup_type: ClaimLookupType = Field(..., description="Type of lookup")
    worker_name: Optional[str] = Field(None, description="Worker name (normalized)")
    worker_dob: Optional[datetime] = Field(None, description="Worker date of birth")
    worker_ssn_last4: Optional[str] = Field(None, description="Worker SSN last 4")
    employer_name: Optional[str] = Field(None, description="Employer name")
    policy_number: Optional[str] = Field(None, description="Policy number")
    claim_number: Optional[str] = Field(None, description="Claim number")
    incident_date_range_start: Optional[datetime] = Field(None, description="Incident date range start")
    incident_date_range_end: Optional[datetime] = Field(None, description="Incident date range end")
    max_results: int = Field(default=10, description="Maximum number of results")


class ClaimRecord(BaseModel):
    """Model representing a claim record in external system."""
    external_claim_id: str = Field(..., description="External system claim ID")
    claim_number: str = Field(..., description="Claim number")
    claim_status: str = Field(..., description="Claim status")
    claim_type: str = Field(..., description="Claim type")
    incident_date: datetime = Field(..., description="Incident date")
    reported_date: datetime = Field(..., description="Reported date")
    injured_worker_name: str = Field(..., description="Injured worker name")
    injured_worker_dob: Optional[datetime] = Field(None, description="Date of birth")
    employer_name: str = Field(..., description="Employer name")
    policy_number: str = Field(..., description="Policy number")
    description: Optional[str] = Field(None, description="Claim description")


class InjuredWorkerLookupResponse(BaseModel):
    """Response model for injured worker lookup."""
    success: bool = Field(..., description="Whether lookup succeeded")
    found: bool = Field(..., description="Whether any records found")
    claim_records: List[ClaimRecord] = Field(default_factory=list, description="Found claim records")
    total_records: int = Field(default=0, description="Total records found")
    message: str = Field(..., description="Result message")
    timestamp: datetime = Field(default_factory=datetime.now, description="Response timestamp")


class ClaimsClient(BaseIntegrationClient):
    """Claims system integration client implementing retry, circuit breaker, and protocol adaptation."""

    def __init__(
        self,
        config: IntegrationClientConfig,
        protocol: ClaimsProtocol = ClaimsProtocol.REST,
        bind_configuration: Optional[BindConfiguration] = None,
    ):
        """Initialize claims client with configuration and protocol.

        Args:
            config: Integration client configuration
            protocol: Protocol to use (REST/SOAP/SAPI/FTP_BATCH)
            bind_configuration: Optional bind configuration for data mapping
        """
        super().__init__(config)
        self.protocol = protocol
        self.bind_configuration = bind_configuration
        
        # Set base URL based on protocol
        if self.protocol == ClaimsProtocol.REST:
            self.base_url = f"{self.config.base_url}/api/v1/claims"
        elif self.protocol == ClaimsProtocol.SOAP:
            self.base_url = f"{self.config.base_url}/soap/claims"
        elif self.protocol == ClaimsProtocol.SAPI:
            self.base_url = f"{self.config.base_url}/sapi/claims"
        else:  # FTP_BATCH
            self.base_url = f"{self.config.base_url}/batch"
            
        logger.info(
            f"Initialized ClaimsClient with protocol={self.protocol}, "
            f"base_url={self.base_url}, circuit_breaker={self.circuit_breaker.state}"
        )

    async def create_claim(self, request: ClaimCreationRequest) -> ClaimCreationResponse:
        """Create a new claim in the external claims system.

        Args:
            request: Claim creation request

        Returns:
            Claim creation response

        Raises:
            IntegrationError: If claim creation fails after retries
        """
        operation_name = "create_claim"
        idempotency_key = request.idempotency_key
        
        logger.info(
            f"Creating claim with reference={request.reference_number}, "
            f"idempotency_key={idempotency_key}, "
            f"worker={request.injured_worker_name}"
        )

        # Prepare payload based on protocol
        payload = self._prepare_claim_payload(request)
        
        # Add idempotency key to headers
        headers = self._get_default_headers()
        headers["Idempotency-Key"] = idempotency_key
        headers["X-Reference-Number"] = request.reference_number
        
        # Map data if bind configuration provided
        if request.bind_configuration:
            from integrations.transformers.data_mapping import apply_mapping_configuration
            mapped_payload = apply_mapping_configuration(
                payload, 
                request.bind_configuration.mapping_configuration,
                request.bind_configuration.transformation_rules
            )
        else:
            mapped_payload = payload

        retry_attempt = 0
        async with self.circuit_breaker.protect(operation_name):
            while retry_attempt <= self.config.max_retries:
                try:
                    response = await self._make_request_with_backoff(
                        operation_name,
                        method="POST",
                        url=f"{self.base_url}/claims",
                        json_data=mapped_payload,
                        headers=headers,
                        retry_count=retry_attempt,
                    )
                    
                    # Parse response based on protocol
                    result = self._parse_claim_response(response)
                    
                    logger.info(
                        f"Claim creation successful for reference={request.reference_number}: "
                        f"external_id={result.external_claim_id}, "
                        f"claim_number={result.claim_number}"
                    )
                    
                    return ClaimCreationResponse(
                        success=True,
                        external_claim_id=result.external_claim_id,
                        claim_number=result.claim_number,
                        policy_number=result.policy_number,
                        message="Claim created successfully",
                        idempotency_key=idempotency_key,
                        retry_attempt=retry_attempt,
                    )
                    
                except IntegrationError as e:
                    if retry_attempt == self.config.max_retries:
                        logger.error(
                            f"Claim creation failed after {retry_attempt} retries for "
                            f"reference={request.reference_number}: {e}"
                        )
                        # Queue for retry via integration sync task
                        await self._queue_for_retry(operation_name, payload, headers, e)
                        raise
                    
                    retry_attempt += 1
                    logger.warning(
                        f"Claim creation attempt {retry_attempt} failed for "
                        f"reference={request.reference_number}, retrying: {e}"
                    )

    async def issue_policy(self, request: PolicyIssuanceRequest) -> PolicyIssuanceResponse:
        """Issue a policy in the external claims system.

        Args:
            request: Policy issuance request

        Returns:
            Policy issuance response

        Raises:
            IntegrationError: If policy issuance fails after retries
        """
        operation_name = "issue_policy"
        idempotency_key = request.idempotency_key
        
        logger.info(
            f"Issuing policy {request.policy_number} with "
            f"idempotency_key={idempotency_key}"
        )

        # Prepare payload based on protocol
        payload = request.dict(exclude={"idempotency_key"})
        
        # Add idempotency key to headers
        headers = self._get_default_headers()
        headers["Idempotency-Key"] = idempotency_key
        headers["X-Policy-Number"] = request.policy_number

        retry_attempt = 0
        async with self.circuit_breaker.protect(operation_name):
            while retry_attempt <= self.config.max_retries:
                try:
                    response = await self._make_request_with_backoff(
                        operation_name,
                        method="POST",
                        url=f"{self.base_url}/policies/issue",
                        json_data=payload,
                        headers=headers,
                        retry_count=retry_attempt,
                    )
                    
                    # Parse response based on protocol
                    result = self._parse_policy_response(response)
                    
                    logger.info(
                        f"Policy issuance successful for policy={request.policy_number}: "
                        f"policy_id={result.policy_id}, status={result.policy_status}"
                    )
                    
                    return PolicyIssuanceResponse(
                        success=True,
                        policy_id=result.policy_id,
                        policy_status=result.policy_status,
                        message="Policy issued successfully",
                    )
                    
                except IntegrationError as e:
                    if retry_attempt == self.config.max_retries:
                        logger.error(
                            f"Policy issuance failed after {retry_attempt} retries for "
                            f"policy={request.policy_number}: {e}"
                        )
                        # Queue for retry via integration sync task
                        await self._queue_for_retry(operation_name, payload, headers, e)
                        raise
                    
                    retry_attempt += 1
                    logger.warning(
                        f"Policy issuance attempt {retry_attempt} failed for "
                        f"policy={request.policy_number}, retrying: {e}"
                    )

    async def lookup_injured_worker(
        self, request: InjuredWorkerLookupRequest
    ) -> InjuredWorkerLookupResponse:
        """Look up injured worker claims in external system.

        Args:
            request: Injured worker lookup request

        Returns:
            Lookup response with found claim records

        Raises:
            IntegrationError: If lookup fails after retries
        """
        operation_name = "lookup_injured_worker"
        
        logger.info(
            f"Looking up injured worker with type={request.lookup_type}, "
            f"worker={request.worker_name}, employer={request.employer_name}"
        )

        # Prepare query parameters based on protocol
        query_params = self._prepare_lookup_query_params(request)
        
        headers = self._get_default_headers()

        retry_attempt = 0
        async with self.circuit_breaker.protect(operation_name):
            while retry_attempt <= self.config.max_retries:
                try:
                    response = await self._make_request_with_backoff(
                        operation_name,
                        method="GET",
                        url=f"{self.base_url}/claims/lookup",
                        query_params=query_params,
                        headers=headers,
                        retry_count=retry_attempt,
                    )
                    
                    # Parse response based on protocol
                    records = self._parse_lookup_response(response)
                    
                    logger.info(
                        f"Injured worker lookup successful: "
                        f"found={len(records) > 0}, records={len(records)}"
                    )
                    
                    return InjuredWorkerLookupResponse(
                        success=True,
                        found=len(records) > 0,
                        claim_records=records,
                        total_records=len(records),
                        message=f"Found {len(records)} claim records",
                    )
                    
                except IntegrationError as e:
                    if retry_attempt == self.config.max_retries:
                        logger.error(
                            f"Injured worker lookup failed after {retry_attempt} retries: {e}"
                        )
                        raise
                    
                    retry_attempt += 1
                    logger.warning(
                        f"Injured worker lookup attempt {retry_attempt} failed, retrying: {e}"
                    )

    def _prepare_claim_payload(self, request: ClaimCreationRequest) -> Dict[str, Any]:
        """Prepare payload for claim creation based on protocol."""
        if self.protocol == ClaimsProtocol.REST:
            payload = request.dict(exclude={"bind_configuration", "idempotency_key"})
            # Convert datetime to ISO format strings
            for key in ["incident_date", "reported_date", "injured_worker_dob"]:
                if key in payload and payload[key]:
                    if isinstance(payload[key], datetime):
                        payload[key] = payload[key].isoformat()
            return payload
            
        elif self.protocol == ClaimsProtocol.SOAP:
            # SOAP envelope structure
            payload = {
                "soap:Envelope": {
                    "@xmlns:soap": "http://schemas.xmlsoap.org/soap/envelope/",
                    "soap:Header": {
                        "security": {
                            "@xmlns": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd",
                            "usernameToken": {
                                "username": self.config.username,
                                "password": self.config.password,
                            }
                        }
                    },
                    "soap:Body": {
                        "createClaim": {
                            "@xmlns": "http://claims.example.com/",
                            "claimData": {
                                "referenceNumber": request.reference_number,
                                "claimType": request.claim_type,
                                "incidentDate": request.incident_date.isoformat(),
                                "reportedDate": request.reported_date.isoformat(),
                                "injuredWorkerName": request.injured_worker_name,
                                "employerName": request.employer_name,
                                "description": request.description,
                            }
                        }
                    }
                }
            }
            return payload
            
        else:  # SAPI or FTP_BATCH
            # Simple API structure
            payload = {
                "operation": "create_claim",
                "data": request.dict(exclude={"bind_configuration", "idempotency_key"}),
                "timestamp": datetime.now().isoformat(),
            }
            return payload

    def _prepare_lookup_query_params(
        self, request: InjuredWorkerLookupRequest
    ) -> Dict[str, Any]:
        """Prepare query parameters for injured worker lookup."""
        params = {
            "lookupType": request.lookup_type.value,
            "maxResults": request.max_results,
        }
        
        if request.worker_name:
            params["workerName"] = request.worker_name
        if request.worker_dob:
            params["workerDOB"] = request.worker_dob.isoformat()
        if request.worker_ssn_last4:
            params["workerSSNLast4"] = request.worker_ssn_last4
        if request.employer_name:
            params["employerName"] = request.employer_name
        if request.policy_number:
            params["policyNumber"] = request.policy_number
        if request.claim_number:
            params["claimNumber"] = request.claim_number
        if request.incident_date_range_start:
            params["incidentDateStart"] = request.incident_date_range_start.isoformat()
        if request.incident_date_range_end:
            params["incidentDateEnd"] = request.incident_date_range_end.isoformat()
            
        return params

    def _parse_claim_response(self, response_data: Dict[str, Any]) -> Dict[str, Any]:
        """Parse claim creation response based on protocol."""
        if self.protocol == ClaimsProtocol.REST:
            return {
                "external_claim_id": response_data.get("claimId"),
                "claim_number": response_data.get("claimNumber"),
                "policy_number": response_data.get("policyNumber"),
            }
        elif self.protocol == ClaimsProtocol.SOAP:
            # Parse SOAP response
            body = response_data.get("soap:Envelope", {}).get("soap:Body", {})
            create_claim_response = body.get("createClaimResponse", {})
            result = create_claim_response.get("result", {})
            return {
                "external_claim_id": result.get("claimId"),
                "claim_number": result.get("claimNumber"),
                "policy_number": result.get("policyNumber"),
            }
        else:  # SAPI or FTP_BATCH
            return {
                "external_claim_id": response_data.get("data", {}).get("claimId"),
                "claim_number": response_data.get("data", {}).get("claimNumber"),
                "policy_number": response_data.get("data", {}).get("policyNumber"),
            }

    def _parse_policy_response(self, response_data: Dict[str, Any]) -> Dict[str, Any]:
        """Parse policy issuance response based on protocol."""
        if self.protocol == ClaimsProtocol.REST:
            return {
                "policy_id": response_data.get("policyId"),
                "policy_status": response_data.get("status"),
            }
        elif self.protocol == ClaimsProtocol.SOAP:
            body = response_data.get("soap:Envelope", {}).get("soap:Body", {})
            issue_policy_response = body.get("issuePolicyResponse", {})
            result = issue_policy_response.get("result", {})
            return {
                "policy_id": result.get("policyId"),
                "policy_status": result.get("status"),
            }
        else:
            return {
                "policy_id": response_data.get("data", {}).get("policyId"),
                "policy_status": response_data.get("data", {}).get("status"),
            }

    def _parse_lookup_response(self, response_data: Dict[str, Any]) -> List[ClaimRecord]:
        """Parse lookup response into ClaimRecord objects."""
        records = []
        
        if self.protocol == ClaimsProtocol.REST:
            claims_data = response_data.get("claims", [])
            for claim_data in claims_data:
                try:
                    record = ClaimRecord(
                        external_claim_id=claim_data.get("claimId"),
                        claim_number=claim_data.get("claimNumber"),
                        claim_status=claim_data.get("status"),
                        claim_type=claim_data.get("claimType"),
                        incident_date=datetime.fromisoformat(claim_data.get("incidentDate")),
                        reported_date=datetime.fromisoformat(claim_data.get("reportedDate")),
                        injured_worker_name=claim_data.get("injuredWorkerName"),
                        injured_worker_dob=datetime.fromisoformat(claim_data.get("injuredWorkerDOB"))
                        if claim_data.get("injuredWorkerDOB") else None,
                        employer_name=claim_data.get("employerName"),
                        policy_number=claim_data.get("policyNumber"),
                        description=claim_data.get("description"),
                    )
                    records.append(record)
                except (KeyError, ValueError) as e:
                    logger.warning(f"Failed to parse claim record: {e}, data: {claim_data}")
                    
        elif self.protocol == ClaimsProtocol.SOAP:
            body = response_data.get("soap:Envelope", {}).get("soap:Body", {})
            lookup_response = body.get("lookupClaimsResponse", {})
            claims_list = lookup_response.get("claims", {}).get("claim", [])
            if not isinstance(claims_list, list):
                claims_list = [claims_list]
                
            for claim_data in claims_list:
                try:
                    record = ClaimRecord(
                        external_claim_id=claim_data.get("claimId"),
                        claim_number=claim_data.get("claimNumber"),
                        claim_status=claim_data.get("status"),
                        claim_type=claim_data.get("claimType"),
                        incident_date=datetime.fromisoformat(claim_data.get("incidentDate")),
                        reported_date=datetime.fromisoformat(claim_data.get("reportedDate")),
                        injured_worker_name=claim_data.get("injuredWorkerName"),
                        injured_worker_dob=datetime.fromisoformat(claim_data.get("injuredWorkerDOB"))
                        if claim_data.get("injuredWorkerDOB") else None,
                        employer_name=claim_data.get("employerName"),
                        policy_number=claim_data.get("policyNumber"),
                        description=claim_data.get("description"),
                    )
                    records.append(record)
                except (KeyError, ValueError) as e:
                    logger.warning(f"Failed to parse SOAP claim record: {e}, data: {claim_data}")
                    
        else:  # SAPI or FTP_BATCH
            claims_data = response_data.get("data", {}).get("claims", [])
            for claim_data in claims_data:
                try:
                    record = ClaimRecord(
                        external_claim_id=claim_data.get("claimId"),
                        claim_number=claim_data.get("claimNumber"),
                        claim_status=claim_data.get("status"),
                        claim_type=claim_data.get("claimType"),
                        incident_date=datetime.fromisoformat(claim_data.get("incidentDate")),
                        reported_date=datetime.fromisoformat(claim_data.get("reportedDate")),
                        injured_worker_name=claim_data.get("injuredWorkerName"),
                        injured_worker_dob=datetime.fromisoformat(claim_data.get("injuredWorkerDOB"))
                        if claim_data.get("injuredWorkerDOB") else None,
                        employer_name=claim_data.get("employerName"),
                        policy_number=claim_data.get("policyNumber"),
                        description=claim_data.get("description"),
                    )
                    records.append(record)
                except (KeyError, ValueError) as e:
                    logger.warning(f"Failed to parse API claim record: {e}, data: {claim_data}")
        
        return records

    async def _queue_for_retry(
        self, operation_name: str, payload: Dict[str, Any], headers: Dict[str, str], error: IntegrationError
    ) -> None:
        """Queue failed operation for retry via integration sync task."""
        try:
            from tasks.integration_sync import queue_integration_retry
            await queue_integration_retry(
                operation_name=operation_name,
                client_type="claims",
                payload=payload,
                headers=headers,
                error_message=str(error),
                max_retries=self.config.max_retries,
            )
            logger.info(f"Queued {operation_name} for retry via integration sync task")
        except Exception as e:
            logger.error(f"Failed to queue operation for retry: {e}")