"""
Extraction service for AI-powered document extraction with normalization and confidence evaluation.
Implements normalized extraction of dates, US phone numbers, and codes with review thresholds.
"""
import re
import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class FieldType(str, Enum):
    """Types of fields that can be extracted and normalized."""
    DATE = "date"
    PHONE = "phone"
    CODE = "code"
    TEXT = "text"
    NUMBER = "number"
    CURRENCY = "currency"


@dataclass
class ExtractedField:
    """Represents a single extracted field with confidence and normalization metadata."""
    name: str
    value: str
    raw_value: str
    field_type: FieldType
    confidence: float
    normalized_value: Optional[str] = None
    requires_review: bool = False
    validation_message: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        return {
            "name": self.name,
            "value": self.value,
            "raw_value": self.raw_value,
            "field_type": self.field_type.value,
            "confidence": self.confidence,
            "normalized_value": self.normalized_value,
            "requires_review": self.requires_review,
            "validation_message": self.validation_message
        }


@dataclass
class ExtractionResult:
    """Result of document extraction operation."""
    document_id: str
    extracted_fields: List[ExtractedField]
    overall_confidence: float
    requires_review: bool = False
    review_reason: Optional[str] = None
    extraction_time_ms: int = 0
    
    @property
    def has_low_confidence_fields(self) -> bool:
        """Check if any field has confidence below 0.7."""
        return any(field.confidence < 0.7 for field in self.extracted_fields)
    
    @property
    def low_confidence_fields(self) -> List[ExtractedField]:
        """Get all fields with confidence below 0.7."""
        return [field for field in self.extracted_fields if field.confidence < 0.7]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        return {
            "document_id": self.document_id,
            "extracted_fields": [field.to_dict() for field in self.extracted_fields],
            "overall_confidence": self.overall_confidence,
            "requires_review": self.requires_review,
            "review_reason": self.review_reason,
            "extraction_time_ms": self.extraction_time_ms,
            "has_low_confidence_fields": self.has_low_confidence_fields,
            "low_confidence_field_count": len(self.low_confidence_fields)
        }


class ExtractionService:
    """
    Service for AI-powered document extraction with normalization and confidence evaluation.
    
    Key Features:
    1. Normalization of dates, US phone numbers, and codes
    2. Confidence thresholds for review requirements:
       - Overall confidence < 0.9 triggers review
       - Any individual field confidence < 0.7 triggers review
    3. Field-level tagging for review requirements
    4. Consistent output format for validation
    """
    
    # Regex patterns for normalization
    DATE_PATTERNS = [
        r'\b\d{1,2}/\d{1,2}/\d{2,4}\b',  # MM/DD/YYYY or MM/DD/YY
        r'\b\d{4}-\d{2}-\d{2}\b',        # YYYY-MM-DD
        r'\b\d{1,2}-\d{1,2}-\d{2,4}\b',   # MM-DD-YYYY or MM-DD-YY
        r'\b\d{1,2}\.\d{1,2}\.\d{2,4}\b', # MM.DD.YYYY or MM.DD.YY
    ]
    
    PHONE_PATTERN = r'\b(\d{3}[-.)\s]?\d{3}[-.\s]?\d{4})\b'
    US_PHONE_PATTERN = r'\b(\(\d{3}\)\s?\d{3}[-.]\d{4}|\d{3}[-.]\d{3}[-.]\d{4}|\d{10})\b'
    
    CODE_PATTERN = r'\b([A-Z]{2,6}-?\d{2,6}|[A-Z]+\d+[A-Z]*)\b'
    
    def __init__(self, ai_client=None):
        """Initialize extraction service with optional AI client."""
        self.ai_client = ai_client
        self._compiled_patterns = {
            'date': re.compile('|'.join(self.DATE_PATTERNS)),
            'phone': re.compile(self.PHONE_PATTERN),
            'us_phone': re.compile(self.US_PHONE_PATTERN),
            'code': re.compile(self.CODE_PATTERN),
        }
        logger.info("ExtractionService initialized with normalization patterns")
    
    def extract_from_text(self, document_id: str, text: str, 
                         field_mappings: Optional[Dict[str, str]] = None) -> ExtractionResult:
        """
        Extract structured data from text using AI and normalization rules.
        
        Args:
            document_id: Unique identifier for the document
            text: Raw text content to extract from
            field_mappings: Optional mapping of field names to expected types
            
        Returns:
            ExtractionResult with normalized fields and confidence scores
        """
        import time
        start_time = time.time()
        
        try:
            # If AI client is available, use it for extraction
            if self.ai_client:
                extracted_data = self._extract_with_ai(text, field_mappings)
            else:
                # Fallback to rule-based extraction for development
                extracted_data = self._extract_with_rules(text, field_mappings)
            
            # Normalize extracted fields
            normalized_fields = []
            for field_data in extracted_data:
                field = self._create_extracted_field(field_data)
                normalized_fields.append(field)
            
            # Calculate overall confidence (weighted average)
            total_weight = sum(1.0 for field in normalized_fields)
            if total_weight > 0:
                overall_confidence = sum(field.confidence for field in normalized_fields) / total_weight
            else:
                overall_confidence = 0.0
            
            # Determine if review is required
            requires_review = overall_confidence < 0.9 or any(
                field.confidence < 0.7 for field in normalized_fields
            )
            
            review_reason = None
            if requires_review:
                if overall_confidence < 0.9:
                    review_reason = f"Overall confidence {overall_confidence:.2f} < 0.9"
                else:
                    low_fields = [f.name for f in normalized_fields if f.confidence < 0.7]
                    review_reason = f"Low confidence fields: {', '.join(low_fields)}"
            
            extraction_time = int((time.time() - start_time) * 1000)
            
            result = ExtractionResult(
                document_id=document_id,
                extracted_fields=normalized_fields,
                overall_confidence=overall_confidence,
                requires_review=requires_review,
                review_reason=review_reason,
                extraction_time_ms=extraction_time
            )
            
            logger.info(
                "Extraction completed for document %s: %d fields, overall confidence %.2f, "
                "review required: %s",
                document_id, len(normalized_fields), overall_confidence, requires_review
            )
            
            return result
            
        except Exception as e:
            logger.error("Extraction failed for document %s: %s", document_id, str(e))
            raise
    
    def _extract_with_ai(self, text: str, field_mappings: Optional[Dict[str, str]]) -> List[Dict[str, Any]]:
        """Extract fields using AI client with fallback to rule-based."""
        # This would integrate with actual AI service
        # For now, use rule-based as fallback
        return self._extract_with_rules(text, field_mappings)
    
    def _extract_with_rules(self, text: str, field_mappings: Optional[Dict[str, str]]) -> List[Dict[str, Any]]:
        """Rule-based extraction for development and fallback."""
        extracted_data = []
        
        # Common field patterns for insurance documents
        common_fields = {
            'claim_number': (r'\bClaim\s*#?:?\s*([A-Z0-9-]+)\b', FieldType.CODE, 0.8),
            'date_of_injury': (r'\b(Date\s*of\s*Injury|DOI):?\s*([0-9/.-]+)\b', FieldType.DATE, 0.7),
            'employer': (r'\bEmployer:?\s*([A-Za-z\s,.&]+)\b', FieldType.TEXT, 0.6),
            'injured_worker': (r'\b(Injured\s*Worker|Employee):?\s*([A-Za-z\s,.]+)\b', FieldType.TEXT, 0.6),
            'phone': (r'\bPhone:?\s*([0-9().-\s]+)\b', FieldType.PHONE, 0.7),
            'total_amount': (r'\bTotal\s*Amount:?\s*\$?([0-9,.]+)\b', FieldType.CURRENCY, 0.8),
        }
        
        # Check field mappings if provided
        fields_to_extract = field_mappings or common_fields
        
        for field_name, (pattern, field_type, base_confidence) in fields_to_extract.items():
            if isinstance(pattern, str):
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    value = match.group(1) if len(match.groups()) > 0 else match.group(0)
                    
                    # Adjust confidence based on pattern match quality
                    confidence = base_confidence
                    if len(value) > 5:  # Longer values are more reliable
                        confidence += 0.1
                    
                    extracted_data.append({
                        'name': field_name,
                        'value': value,
                        'raw_value': value,
                        'field_type': field_type,
                        'confidence': min(confidence, 1.0)
                    })
        
        return extracted_data
    
    def _create_extracted_field(self, field_data: Dict[str, Any]) -> ExtractedField:
        """Create an ExtractedField with normalization and review flags."""
        field_name = field_data['name']
        raw_value = field_data['raw_value']
        field_type = field_data['field_type']
        confidence = field_data['confidence']
        
        # Normalize the value based on field type
        normalized_value = self._normalize_value(raw_value, field_type)
        
        # Determine if this specific field requires review
        requires_review = confidence < 0.7
        
        # Create validation message if needed
        validation_message = None
        if normalized_value is None and field_type in [FieldType.DATE, FieldType.PHONE]:
            validation_message = f"Cannot normalize {field_type.value}: {raw_value}"
            requires_review = True
        
        return ExtractedField(
            name=field_name,
            value=normalized_value or raw_value,
            raw_value=raw_value,
            field_type=field_type,
            confidence=confidence,
            normalized_value=normalized_value,
            requires_review=requires_review,
            validation_message=validation_message
        )
    
    def _normalize_value(self, value: str, field_type: FieldType) -> Optional[str]:
        """
        Normalize extracted values to standard formats.
        
        Args:
            value: Raw extracted value
            field_type: Type of field for appropriate normalization
            
        Returns:
            Normalized value or None if normalization fails
        """
        if not value:
            return None
        
        try:
            if field_type == FieldType.DATE:
                return self._normalize_date(value)
            elif field_type == FieldType.PHONE:
                return self._normalize_phone(value)
            elif field_type == FieldType.CODE:
                return self._normalize_code(value)
            elif field_type == FieldType.CURRENCY:
                return self._normalize_currency(value)
            elif field_type == FieldType.NUMBER:
                return self._normalize_number(value)
            else:
                # For text fields, just clean up whitespace
                return ' '.join(value.split())
                
        except Exception as e:
            logger.warning("Normalization failed for %s (%s): %s", value, field_type.value, str(e))
            return None
    
    def _normalize_date(self, date_str: str) -> Optional[str]:
        """Normalize date to ISO 8601 format (YYYY-MM-DD)."""
        date_str = date_str.strip()
        
        # Try common date formats
        date_formats = [
            '%m/%d/%Y', '%m/%d/%y', '%m-%d-%Y', '%m-%d-%y',
            '%Y-%m-%d', '%d/%m/%Y', '%d/%m/%y', '%d.%m.%Y',
            '%d.%m.%y', '%b %d, %Y', '%B %d, %Y'
        ]
        
        for fmt in date_formats:
            try:
                dt = datetime.strptime(date_str, fmt)
                return dt.strftime('%Y-%m-%d')
            except ValueError:
                continue
        
        # If all else fails, try to extract with regex
        match = self._compiled_patterns['date'].search(date_str)
        if match:
            matched_date = match.group(0)
            # Try to parse the matched date
            for fmt in ['%m/%d/%Y', '%m/%d/%y', '%Y-%m-%d']:
                try:
                    dt = datetime.strptime(matched_date, fmt)
                    return dt.strftime('%Y-%m-%d')
                except ValueError:
                    continue
        
        return None
    
    def _normalize_phone(self, phone_str: str) -> Optional[str]:
        """Normalize phone number to 10-digit US format (XXX-XXX-XXXX)."""
        phone_str = re.sub(r'[^\d]', '', phone_str.strip())
        
        if len(phone_str) == 10:
            return f"{phone_str[:3]}-{phone_str[3:6]}-{phone_str[6:]}"
        elif len(phone_str) == 11 and phone_str.startswith('1'):
            # Strip US country code
            return f"{phone_str[1:4]}-{phone_str[4:7]}-{phone_str[7:]}"
        elif 7 <= len(phone_str) <= 15:
            # Try to match US pattern
            match = self._compiled_patterns['us_phone'].search(phone_str)
            if match:
                digits = re.sub(r'[^\d]', '', match.group(0))
                if len(digits) >= 10:
                    return f"{digits[:3]}-{digits[3:6]}-{digits[6:10]}"
        
        return None
    
    def _normalize_code(self, code_str: str) -> str:
        """Normalize codes to uppercase with hyphens standardized."""
        code_str = code_str.strip().upper()
        # Remove extra hyphens and spaces
        code_str = re.sub(r'[-\s]+', '-', code_str)
        # Ensure only one hyphen between alphanumeric groups
        code_str = re.sub(r'(-)+', '-', code_str)
        return code_str
    
    def _normalize_currency(self, currency_str: str) -> Optional[str]:
        """Normalize currency to Decimal string."""
        try:
            # Remove currency symbols and commas
            cleaned = re.sub(r'[^\d.]', '', currency_str.replace(',', ''))
            if cleaned:
                # Validate it's a reasonable number
                dec = Decimal(cleaned)
                if dec >= 0 and dec < 1000000:  # Reasonable range for claims
                    return str(dec)
        except Exception:
            pass
        return None
    
    def _normalize_number(self, number_str: str) -> Optional[str]:
        """Normalize numbers to clean string."""
        try:
            cleaned = re.sub(r'[^\d.]', '', number_str.replace(',', ''))
            if cleaned:
                # Try to parse as float to validate
                float(cleaned)
                return cleaned
        except Exception:
            pass
        return None
    
    def validate_extraction_result(self, result: ExtractionResult) -> Tuple[bool, List[str]]:
        """
        Validate extraction result for business rules.
        
        Returns:
            Tuple of (is_valid, validation_messages)
        """
        messages = []
        
        # Check overall confidence
        if result.overall_confidence < 0.5:
            messages.append(f"Overall confidence too low: {result.overall_confidence:.2f}")
        
        # Check for critical fields
        critical_fields = ['claim_number', 'date_of_injury', 'injured_worker']
        missing_critical = []
        for field_name in critical_fields:
            if not any(f.name == field_name for f in result.extracted_fields):
                missing_critical.append(field_name)
        
        if missing_critical:
            messages.append(f"Missing critical fields: {', '.join(missing_critical)}")
        
        # Check individual field confidence
        for field in result.extracted_fields:
            if field.confidence < 0.3:
                messages.append(f"Very low confidence for {field.name}: {field.confidence:.2f}")
        
        return len(messages) == 0, messages