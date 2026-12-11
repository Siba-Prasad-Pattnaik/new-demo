#!/usr/bin/env python3
"""
AI extraction module for field-specific data extraction with confidence scoring.
"""

import json
import re
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List
from decimal import Decimal
from pydantic import BaseModel, Field, validator, condecimal

from src.automation.integrations.ai.langchain_client import get_ai_service

logger = logging.getLogger(__name__)


class ExtractedField(BaseModel):
    """
    Individual extracted field with confidence.
    """
    field_name: str = Field(description="Name of the extracted field")
    field_value: Any = Field(description="Extracted value")
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence score between 0 and 1"
    )
    raw_text: Optional[str] = Field(
        description="Original text that was extracted",
        default=None
    )
    validation_status: str = Field(
        description="Validation status: 'validated', 'needs_review', 'invalid'",
        default="needs_review"
    )
    
    @validator('confidence')
    def validate_confidence(cls, v):
        """Ensure confidence is within bounds."""
        if not 0.0 <= v <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        return round(v, 4)
    
    @validator('validation_status')
    def validate_status(cls, v):
        """Validate status values."""
        if v not in ['validated', 'needs_review', 'invalid']:
            raise ValueError("validation_status must be one of: 'validated', 'needs_review', 'invalid'")
        return v


class ExtractionResult(BaseModel):
    """Structured output for document extraction."""
    
    extracted_fields: List[ExtractedField] = Field(
        description="List of extracted fields with confidence scores"
    )
    overall_confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Average confidence across all fields"
    )
    extraction_complete: bool = Field(
        description="Whether extraction was successful",
        default=True
    )
    validation_notes: str = Field(
        description="Notes about validation results",
        default=""
    )
    
    @validator('overall_confidence')
    def validate_overall_confidence(cls, v):
        """Ensure confidence is within bounds."""
        if not 0.0 <= v <= 1.0:
            raise ValueError("overall_confidence must be between 0.0 and 1.0")
        return round(v, 4)


class ExtractionService:
    """Service for extracting structured data from documents."""
    
    PROMPT_VERSION = "1.0.0"
    
    # Field-specific validation patterns
    PHONE_PATTERN = re.compile(r'^\+?1?\s*\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}$')
    DATE_PATTERNS = [
        re.compile(r'\d{1,2}/\d{1,2}/\d{2,4}'),
        re.compile(r'\d{4}-\d{2}-\d{2}')
    ]
    MONEY_PATTERN = re.compile(r'\$?\s*\d{1,3}(?:,\d{3})*(?:\.\d{2})?')
    CODE_PATTERN = re.compile(r'[A-Z]{2,4}\d{2,6}')
    
    FIELD_TYPES = {
        "date": {
            "examples": ["2023-12-15", "12/15/2023", "January 15, 2023"],
            "validation": "date"
        },
        "phone": {
            "examples": ["(555) 123-4567", "555-123-4567", "+1-555-123-4567"],
            "validation": "phone"
        },
        "amount": {
            "examples": ["$1,234.56", "1234.56", "1,234"],
            "validation": "money"
        },
        "code": {
            "examples": ["WC123456", "INJ2023", "CLM20231215"],
            "validation": "code"
        },
        "name": {
            "examples": ["John Doe", "Jane Smith", "Acme Corporation"],
            "validation": "text"
        },
        "ssn": {
            "examples": ["123-45-6789", "123456789"],
            "validation": "ssn"
        }
    }
    
    def __init__(self):
        self.ai_service = get_ai_service()
        
    async def extract_fields(
        self,
        document_text: str,
        fields_to_extract: List[Dict[str, Any]],
        document_metadata: Optional[Dict[str, Any]] = None
    ) -> ExtractionResult:
        """
        Extract specified fields from document text.
        
        Args:
            document_text: The text content of the document
            fields_to_extract: List of field definitions with names and types
            document_metadata: Optional metadata about the document
            
        Returns:
            ExtractionResult with extracted fields and confidence scores
        """
        try:
            # Build the extraction prompt
            prompt = self._build_extraction_prompt(
                document_text,
                fields_to_extract,
                document_metadata
            )
            
            # Get structured response from AI
            response_text = await self.ai_service.generate_structured(
                prompt=prompt,
                system_prompt=self._build_system_prompt(fields_to_extract),
                output_schema=ExtractionResult,
                temperature=0.1,
                prompt_version=self.PROMPT_VERSION,
                task_type="extraction"
            )
            
            # Parse response
            result_dict = json.loads(response_text)
            extraction_result = ExtractionResult(**result_dict)
            
            # Post-process and validate extracted fields
            self._validate_and_process_fields(extraction_result.extracted_fields)
            
            # Calculate overall confidence
            if extraction_result.extracted_fields:
                total_confidence = sum(field.confidence for field in extraction_result.extracted_fields)
                extraction_result.overall_confidence = round(total_confidence / len(extraction_result.extracted_fields), 4)
            
            # Log extraction results
            logger.info(
                f"Extracted {len(extraction_result.extracted_fields)} fields "
                f"with overall confidence {extraction_result.overall_confidence:.4f}"
            )
            
            return extraction_result
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse AI extraction response as JSON: {e}")
            return ExtractionResult(
                extracted_fields=[],
                overall_confidence=0.0,
                extraction_complete=False,
                validation_notes=f"Failed to parse AI response: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Extraction failed: {e}")
            return ExtractionResult(
                extracted_fields=[],
                overall_confidence=0.0,
                extraction_complete=False,
                validation_notes=f"Extraction error: {str(e)}"
            )
    
    def _build_system_prompt(self, fields_to_extract: List[Dict[str, Any]]) -> str:
        """Build the system prompt for extraction."""
        field_descriptions = []
        for field in fields_to_extract:
            field_name = field.get('name', '')
            field_type = field.get('type', 'text')
            description = field.get('description', '')
            examples = self.FIELD_TYPES.get(field_type, {}).get('examples', [])
            
            field_desc = f"- {field_name} ({field_type})"
            if description:
                field_desc += f": {description}"
            if examples:
                field_desc += f"\n  Examples: {', '.join(examples)}"
            
            field_descriptions.append(field_desc)
        
        fields_str = "\n".join(field_descriptions)
        
        return f"""You are an expert document extraction assistant for insurance claims.
Your task is to extract specific fields from the provided document text.

Extract ONLY the following fields:
{fields_str}

Provide your response ONLY in the following JSON format:
{{
    "extracted_fields": [
        {{
            "field_name": "field name",
            "field_value": "extracted value",
            "confidence": 0.0 to 1.0,
            "raw_text": "original text that was extracted",
            "validation_status": "needs_review"
        }}
    ],
    "extraction_complete": true,
    "validation_notes": ""
}}

The 'overall_confidence' will be automatically calculated.

IMPORTANT RULES:
1. Return confidence scores based on how certain you are about each extraction
2. If a field cannot be found, return it with an empty value and low confidence
3. For dates: prefer standard YYYY-MM-DD format
4. For phone numbers: use standard US format (555-123-4567)
5. For amounts: include currency symbol if found
6. For codes: extract exactly as they appear
7. Always include the raw_text that was used for extraction"""
    
    def _build_extraction_prompt(
        self,
        document_text: str,
        fields_to_extract: List[Dict[str, Any]],
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """Build the user prompt for extraction."""
        metadata_str = ""
        if metadata:
            metadata_str = "\nMetadata: " + json.dumps(metadata, default=str)
        
        # Limit document text for prompt
        text_preview = document_text[:3000] + ("..." if len(document_text) > 3000 else "")
        
        fields_list = "\n".join([
            f"- {field.get('name', 'unknown')} ({field.get('type', 'text')}): {field.get('description', '')}"
            for field in fields_to_extract
        ])
        
        return f"""Please extract the following fields from this document:

Fields to extract:
{fields_list}

Document Text:
{text_preview}{metadata_str}

Provide your extraction results in the required JSON format."""
    
    def _validate_and_process_fields(self, extracted_fields: List[ExtractedField]):
        """Validate and process extracted fields."""
        for field in extracted_fields:
            # Clean and format field value
            if isinstance(field.field_value, str):
                field.field_value = field.field_value.strip()
            
            # Skip validation for empty fields
            if not field.field_value:
                field.validation_status = "invalid"
                continue
            
            # Get field type from field name (simplified - in real implementation
            # we would need field type mapping)
            field_type = self._guess_field_type(field.field_name)
            
            # Apply validation based on field type
            validation_result = self._validate_field(field.field_value, field_type)
            
            if validation_result["valid"]:
                field.validation_status = "validated"
                # Update cleaned value
                if "cleaned_value" in validation_result:
                    field.field_value = validation_result["cleaned_value"]
            elif validation_result["needs_review"]:
                field.validation_status = "needs_review"
            else:
                field.validation_status = "invalid"
    
    def _guess_field_type(self, field_name: str) -> str:
        """Guess field type based on field name."""
        field_name_lower = field_name.lower()
        
        if any(keyword in field_name_lower for keyword in ['date', 'dob', 'birth', 'incident']):
            return "date"
        elif any(keyword in field_name_lower for keyword in ['phone', 'tel', 'mobile', 'contact']):
            return "phone"
        elif any(keyword in field_name_lower for keyword in ['amount', 'total', 'cost', 'price', 'fee', 'payment']):
            return "amount"
        elif any(keyword in field_name_lower for keyword in ['code', 'id', 'number', 'reference', 'case']):
            return "code"
        elif any(keyword in field_name_lower for keyword in ['ssn', 'social', 'security']):
            return "ssn"
        else:
            return "text"
    
    def _validate_field(self, value: Any, field_type: str) -> Dict[str, Any]:
        """Validate a field based on its type."""
        if not value:
            return {"valid": False, "needs_review": False}
        
        str_value = str(value)
        
        if field_type == "date":
            for pattern in self.DATE_PATTERNS:
                if pattern.search(str_value):
                    return {"valid": True, "needs_review": False}
            return {"valid": False, "needs_review": True}
        
        elif field_type == "phone":
            if self.PHONE_PATTERN.match(str_value):
                # Clean phone number
                cleaned = re.sub(r'[^\d]', '', str_value)
                if len(cleaned) == 10:
                    cleaned = cleaned[:3] + "-" + cleaned[3:6] + "-" + cleaned[6:]
                elif len(cleaned) == 11 and cleaned.startswith('1'):
                    cleaned = cleaned[1:4] + "-" + cleaned[4:7] + "-" + cleaned[7:]
                return {
                    "valid": True,
                    "needs_review": False,
                    "cleaned_value": cleaned
                }
            return {"valid": False, "needs_review": True}
        
        elif field_type == "amount":
            if self.MONEY_PATTERN.search(str_value):
                # Extract numeric value
                numeric = re.sub(r'[^\d.]', '', str_value)
                try:
                    decimal_value = Decimal(numeric)
                    return {
                        "valid": True,
                        "needs_review": False,
                        "cleaned_value": f"${decimal_value:,.2f}"
                    }
                except:
                    return {"valid": False, "needs_review": True}
            return {"valid": False, "needs_review": True}
        
        elif field_type == "code":
            if self.CODE_PATTERN.search(str_value):
                return {"valid": True, "needs_review": False}
            return {"valid": False, "needs_review": True}
        
        elif field_type == "ssn":
            # Basic SSN validation
            ssn_clean = re.sub(r'[^\d]', '', str_value)
            if len(ssn_clean) == 9:
                # Mask SSN
                masked = f"***-**-{ssn_clean[-4:]}"
                return {
                    "valid": True,
                    "needs_review": False,
                    "cleaned_value": masked
                }
            return {"valid": False, "needs_review": True}
        
        else:  # text
            return {"valid": True, "needs_review": False}


def get_extraction_service() -> ExtractionService:
    """Get singleton extraction service instance."""
    return ExtractionService()
