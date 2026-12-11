"""
Validation service for document extraction validation.
Implements arithmetic validation (child line items sum to parent total using Decimal),
format validation, and recomputes is_valid on any field update.
"""

import re
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Any, Set, Tuple
from datetime import datetime
import logging
from enum import Enum

logger = logging.getLogger(__name__)


class ValidationType(str, Enum):
    """Types of validation checks."""
    ARITHMETIC = "arithmetic"
    FORMAT = "format"
    REQUIRED = "required"
    LOGIC = "logic"
    CONSISTENCY = "consistency"


class ValidationResult:
    """Result of a validation check."""
    
    def __init__(self, is_valid: bool, message: str = "", validation_type: ValidationType = None):
        self.is_valid = is_valid
        self.message = message
        self.validation_type = validation_type.value if validation_type else None
        self.timestamp = datetime.now()
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "message": self.message,
            "validation_type": self.validation_type,
            "timestamp": self.timestamp.isoformat()
        }


class ValidationRule:
    """A validation rule definition."""
    
    def __init__(self, rule_id: str, description: str, validation_type: ValidationType, 
                 field_path: Optional[str] = None, condition: Optional[str] = None):
        self.rule_id = rule_id
        self.description = description
        self.validation_type = validation_type
        self.field_path = field_path
        self.condition = condition
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "description": self.description,
            "validation_type": self.validation_type.value,
            "field_path": self.field_path,
            "condition": self.condition
        }


class FieldValidation:
    """Validation state for a single field."""
    
    def __init__(self, field_name: str, value: Any = None):
        self.field_name = field_name
        self.value = value
        self.validation_results: List[ValidationResult] = []
        self.is_valid: Optional[bool] = None
        self.last_updated = datetime.now()
    
    def add_result(self, result: ValidationResult):
        """Add a validation result and update overall validity."""
        self.validation_results.append(result)
        self.recompute_validity()
    
    def recompute_validity(self):
        """Recompute the overall validity based on all validation results."""
        if not self.validation_results:
            self.is_valid = None
            return
        
        # If any validation result is invalid, the field is invalid
        for result in self.validation_results:
            if not result.is_valid:
                self.is_valid = False
                return
        
        # All results are valid
        self.is_valid = True
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "field_name": self.field_name,
            "value": self.value,
            "is_valid": self.is_valid,
            "validation_results": [r.to_dict() for r in self.validation_results],
            "last_updated": self.last_updated.isoformat()
        }


class ValidationService:
    """
    Service for validating extracted document data.
    Handles arithmetic validation, format validation, and recomputes validity.
    """
    
    def __init__(self):
        self.rules: Dict[str, ValidationRule] = {}
        self._load_default_rules()
        self.patterns = {
            "us_phone": r'^\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}$',
            "date": r'^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$',
            "ssn": r'^\d{3}-\d{2}-\d{4}$',
            "zip_code": r'^\d{5}(-\d{4})?$',
            "currency": r'^\$?\d+(?:[.,]\d{2})?$',
            "percentage": r'^\d+(?:[.,]\d+)?%$',
            "claim_number": r'^[A-Z]{2,4}-\d{6,8}$'
        }
    
    def _load_default_rules(self):
        """Load default validation rules."""
        default_rules = [
            ValidationRule(
                rule_id="arithmetic_sum_parent_total",
                description="Child line items must sum to parent total",
                validation_type=ValidationType.ARITHMETIC,
                field_path=None
            ),
            ValidationRule(
                rule_id="format_phone_us",
                description="US phone number must be 10 digits in valid format",
                validation_type=ValidationType.FORMAT,
                field_path=None
            ),
            ValidationRule(
                rule_id="format_date_valid",
                description="Dates must be valid calendar dates",
                validation_type=ValidationType.FORMAT,
                field_path=None
            ),
            ValidationRule(
                rule_id="required_claim_number",
                description="Claim number is required for WC claims",
                validation_type=ValidationType.REQUIRED,
                field_path="claim_number"
            ),
            ValidationRule(
                rule_id="consistency_dates",
                description="Service dates must not be in the future",
                validation_type=ValidationType.CONSISTENCY,
                field_path="service_date"
            )
        ]
        
        for rule in default_rules:
            self.rules[rule.rule_id] = rule
    
    def validate_arithmetic(self, parent_total: Decimal, child_items: List[Decimal]) -> ValidationResult:
        """
        Validate that child line items sum to parent total.
        
        Args:
            parent_total: The parent total amount (Decimal)
            child_items: List of child line item amounts (List[Decimal])
            
        Returns:
            ValidationResult indicating whether the arithmetic is valid
        """
        try:
            child_sum = Decimal('0')
            for item in child_items:
                child_sum += Decimal(str(item))
            
            # Allow for minor floating point differences (tolerance of $0.01)
            tolerance = Decimal('0.01')
            difference = abs(parent_total - child_sum)
            
            if difference <= tolerance:
                return ValidationResult(
                    is_valid=True,
                    message="Child items sum correctly matches parent total",
                    validation_type=ValidationType.ARITHMETIC
                )
            else:
                return ValidationResult(
                    is_valid=False,
                    message=f"Child items sum ({child_sum}) does not match parent total ({parent_total}). Difference: {difference}",
                    validation_type=ValidationType.ARITHMETIC
                )
        except (InvalidOperation, TypeError, ValueError) as e:
            return ValidationResult(
                is_valid=False,
                message=f"Arithmetic validation error: {str(e)}",
                validation_type=ValidationType.ARITHMETIC
            )
    
    def validate_format(self, value: Any, format_type: str) -> ValidationResult:
        """
        Validate value format based on predefined patterns.
        
        Args:
            value: The value to validate
            format_type: Type of format to validate against (e.g., "us_phone", "date")
            
        Returns:
            ValidationResult indicating whether the format is valid
        """
        if value is None:
            return ValidationResult(
                is_valid=False,
                message="Value is None",
                validation_type=ValidationType.FORMAT
            )
        
        value_str = str(value).strip()
        
        if format_type not in self.patterns:
            return ValidationResult(
                is_valid=False,
                message=f"Unknown format type: {format_type}",
                validation_type=ValidationType.FORMAT
            )
        
        pattern = self.patterns[format_type]
        
        if re.match(pattern, value_str):
            return ValidationResult(
                is_valid=True,
                message=f"Value matches {format_type} pattern",
                validation_type=ValidationType.FORMAT
            )
        else:
            return ValidationResult(
                is_valid=False,
                message=f"Value '{value_str}' does not match expected {format_type} format",
                validation_type=ValidationType.FORMAT
            )
    
    def validate_date(self, date_str: str) -> ValidationResult:
        """
        Validate that a date string is a valid calendar date.
        
        Args:
            date_str: Date string to validate
            
        Returns:
            ValidationResult indicating whether the date is valid
        """
        try:
            # Try to parse common date formats
            for fmt in ['%m/%d/%Y', '%m-%d-%Y', '%Y-%m-%d', '%m/%d/%y', '%d/%m/%Y']:
                try:
                    datetime.strptime(date_str, fmt)
                    return ValidationResult(
                        is_valid=True,
                        message=f"Valid date: {date_str}",
                        validation_type=ValidationType.FORMAT
                    )
                except ValueError:
                    continue
            
            # Check if it's just a year
            if re.match(r'^\d{4}$', date_str):
                try:
                    year = int(date_str)
                    if 1900 <= year <= datetime.now().year + 1:
                        return ValidationResult(
                            is_valid=True,
                            message=f"Valid year: {date_str}",
                            validation_type=ValidationType.FORMAT
                        )
                except ValueError:
                    pass
            
            return ValidationResult(
                is_valid=False,
                message=f"Invalid date format: {date_str}",
                validation_type=ValidationType.FORMAT
            )
        except Exception as e:
            return ValidationResult(
                is_valid=False,
                message=f"Date validation error: {str(e)}",
                validation_type=ValidationType.FORMAT
            )
    
    def validate_phone(self, phone_str: str) -> ValidationResult:
        """
        Validate that a phone number is a valid 10-digit US phone number.
        
        Args:
            phone_str: Phone string to validate
            
        Returns:
            ValidationResult indicating whether the phone number is valid
        """
        # Clean the phone number
        clean_phone = re.sub(r'[^\d]', '', phone_str)
        
        if len(clean_phone) == 10:
            # Check if it's not all zeros or repeating digits
            if clean_phone == '0000000000' or clean_phone == clean_phone[0] * 10:
                return ValidationResult(
                    is_valid=False,
                    message=f"Phone number appears invalid: {phone_str}",
                    validation_type=ValidationType.FORMAT
                )
            
            # Check area code validity (basic check)
            area_code = clean_phone[:3]
            if area_code in ['000', '111', '222', '333', '444', '555', '666', '777', '888', '999']:
                return ValidationResult(
                    is_valid=False,
                    message=f"Invalid area code: {area_code}",
                    validation_type=ValidationType.FORMAT
                )
            
            return ValidationResult(
                is_valid=True,
                message=f"Valid US phone number: {phone_str}",
                validation_type=ValidationType.FORMAT
            )
        elif len(clean_phone) == 11 and clean_phone.startswith('1'):
            # Strip leading 1 and validate
            return self.validate_phone(clean_phone[1:])
        else:
            return ValidationResult(
                is_valid=False,
                message=f"Invalid phone number length: {phone_str}. Expected 10 digits.",
                validation_type=ValidationType.FORMAT
            )
    
    def validate_extraction_result(self, extraction_data: Dict[str, Any], 
                                  parent_total_field: str = "total_amount",
                                  child_item_fields: List[str] = None) -> Dict[str, FieldValidation]:
        """
        Validate an extraction result with arithmetic and format validation.
        
        Args:
            extraction_data: Dictionary of extracted field values
            parent_total_field: Field name for the parent total amount
            child_item_fields: List of field names for child line items
            
        Returns:
            Dictionary mapping field names to FieldValidation objects
        """
        if child_item_fields is None:
            child_item_fields = ["line_item_amount"]
        
        field_validations = {}
        
        # Validate each field individually
        for field_name, value in extraction_data.items():
            field_validation = FieldValidation(field_name, value)
            
            # Check if it's a date field
            if "date" in field_name.lower():
                result = self.validate_date(str(value))
                field_validation.add_result(result)
            
            # Check if it's a phone field
            elif "phone" in field_name.lower() or "tel" in field_name.lower():
                result = self.validate_phone(str(value))
                field_validation.add_result(result)
            
            # Check if it's an amount/currency field
            elif "amount" in field_name.lower() or "total" in field_name.lower():
                currency_result = self.validate_format(str(value), "currency")
                field_validation.add_result(currency_result)
            
            # Add to results
            field_validations[field_name] = field_validation
        
        # Validate arithmetic if parent total and child items exist
        if parent_total_field in extraction_data and extraction_data[parent_total_field]:
            child_amounts = []
            for child_field in child_item_fields:
                if child_field in extraction_data and extraction_data[child_field]:
                    try:
                        # Convert to Decimal for arithmetic validation
                        amount = Decimal(str(extraction_data[child_field]))
                        child_amounts.append(amount)
                    except (InvalidOperation, ValueError, TypeError):
                        # Add validation failure for this child item
                        if child_field in field_validations:
                            field_validations[child_field].add_result(
                                ValidationResult(
                                    is_valid=False,
                                    message=f"Cannot convert {child_field} to Decimal",
                                    validation_type=ValidationType.ARITHMETIC
                                )
                            )
            
            if child_amounts:
                try:
                    parent_total = Decimal(str(extraction_data[parent_total_field]))
                    
                    # Perform arithmetic validation
                    arithmetic_result = self.validate_arithmetic(parent_total, child_amounts)
                    
                    # Add arithmetic validation results to relevant fields
                    for field in [parent_total_field] + child_item_fields:
                        if field in field_validations:
                            field_validations[field].add_result(arithmetic_result)
                except (InvalidOperation, ValueError, TypeError) as e:
                    # Add arithmetic failure
                    result = ValidationResult(
                        is_valid=False,
                        message=f"Arithmetic validation failed: {str(e)}",
                        validation_type=ValidationType.ARITHMETIC
                    )
                    for field in [parent_total_field] + child_item_fields:
                        if field in field_validations:
                            field_validations[field].add_result(result)
        
        # Update overall validity for each field
        for field_name, field_validation in field_validations.items():
            field_validation.recompute_validity()
        
        return field_validations
    
    def is_overall_valid(self, field_validations: Dict[str, FieldValidation]) -> Tuple[bool, List[str]]:
        """
        Determine if the overall extraction is valid.
        
        Args:
            field_validations: Dictionary of FieldValidation objects
            
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []
        all_valid = True
        
        for field_name, field_validation in field_validations.items():
            if field_validation.is_valid is False:
                all_valid = False
                for result in field_validation.validation_results:
                    if not result.is_valid:
                        errors.append(f"{field_name}: {result.message}")
        
        return all_valid, errors
    
    def recompute_validity(self, extraction_data: Dict[str, Any], 
                          previous_validations: Dict[str, FieldValidation]) -> Dict[str, FieldValidation]:
        """
        Recompute validity when field values are updated.
        
        Args:
            extraction_data: Updated extraction data
            previous_validations: Previous validation results
            
        Returns:
            Updated validation results
        """
        # Get current field names
        current_fields = set(extraction_data.keys())
        previous_fields = set(previous_validations.keys())
        
        # Remove validations for fields no longer present
        field_validations = {}
        for field_name in current_fields:
            if field_name in previous_validations:
                # Update value and keep existing results
                field_validation = previous_validations[field_name]
                field_validation.value = extraction_data[field_name]
                field_validation.last_updated = datetime.now()
                field_validations[field_name] = field_validation
            else:
                # Create new validation
                field_validation = FieldValidation(field_name, extraction_data[field_name])
                field_validations[field_name] = field_validation
        
        # Run validation on all fields
        self.validate_extraction_result(extraction_data)
        
        return field_validations
    
    def get_validation_summary(self, field_validations: Dict[str, FieldValidation]) -> Dict[str, Any]:
        """
        Generate a summary of validation results.
        
        Args:
            field_validations: Dictionary of FieldValidation objects
            
        Returns:
            Validation summary dictionary
        """
        total_fields = len(field_validations)
        valid_fields = 0
        invalid_fields = 0
        pending_fields = 0
        
        validation_errors = []
        validation_warnings = []
        
        for field_name, field_validation in field_validations.items():
            if field_validation.is_valid is True:
                valid_fields += 1
            elif field_validation.is_valid is False:
                invalid_fields += 1
                for result in field_validation.validation_results:
                    if not result.is_valid:
                        validation_errors.append({
                            "field": field_name,
                            "message": result.message,
                            "type": result.validation_type
                        })
            else:
                pending_fields += 1
        
        overall_valid = invalid_fields == 0
        
        return {
            "overall_valid": overall_valid,
            "total_fields": total_fields,
            "valid_fields": valid_fields,
            "invalid_fields": invalid_fields,
            "pending_fields": pending_fields,
            "validation_errors": validation_errors,
            "validation_warnings": validation_warnings,
            "timestamp": datetime.now().isoformat()
        }


# Default global instance
validation_service = ValidationService()