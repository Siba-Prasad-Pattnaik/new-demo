"""
Data mapping and transformation service.

This module provides data transformation and mapping capabilities to convert internal
data structures to external integration formats (CRM, claims systems) based on
BindConfiguration mapping_configuration and transformation_rules.

Key features:
- Field-by-field mapping based on configured mapping rules
- Value transformations using transformation rules
- Type validation and conversion
- Nested structure handling
"""

import json
import logging
from typing import Any, Dict, List, Optional, Union, get_type_hints
from datetime import datetime, date
from decimal import Decimal
from enum import Enum
import re

from pydantic import BaseModel, ValidationError

from ...schemas.bind_configuration import BindConfiguration

logger = logging.getLogger(__name__)


class MappingError(Exception):
    """Raised when data mapping fails."""
    pass


class TransformationError(Exception):
    """Raised when data transformation fails."""
    pass


class DataMapper:
    """
    Main data mapping engine that applies mapping and transformation rules.
    
    This class handles:
    - Field mapping between source and target structures
    - Value transformations using configured rules
    - Type conversion and validation
    - Nested object mapping
    """
    
    def __init__(self, bind_config: Optional[BindConfiguration] = None):
        """
        Initialize the data mapper.
        
        Args:
            bind_config: BindConfiguration containing mapping and transformation rules
        """
        self.bind_config = bind_config
        self._transformation_functions = self._register_default_transformations()
    
    def _register_default_transformations(self) -> Dict[str, callable]:
        """Register default transformation functions."""
        transformations = {
            "to_uppercase": lambda value: str(value).upper(),
            "to_lowercase": lambda value: str(value).lower(),
            "trim": lambda value: str(value).strip(),
            "remove_extra_spaces": lambda value: re.sub(r'\s+', ' ', str(value)).strip(),
            "format_date_iso": lambda value: self._format_date(value, "%Y-%m-%d"),
            "format_date_mmddyyyy": lambda value: self._format_date(value, "%m/%d/%Y"),
            "format_date_ddmmyyyy": lambda value: self._format_date(value, "%d/%m/%Y"),
            "extract_first_name": lambda value: str(value).split()[0] if str(value).strip() else "",
            "extract_last_name": lambda value: str(value).split()[-1] if str(value).strip() else "",
            "mask_ssn_last4": lambda value: f"XXX-XX-{str(value)[-4:]}" if len(str(value)) >= 4 else "XXX-XX-XXXX",
            "mask_email": lambda value: self._mask_email(value),
            "normalize_phone": lambda value: self._normalize_phone(value),
            "boolean_to_yesno": lambda value: "Yes" if self._parse_bool(value) else "No",
            "boolean_to_10": lambda value: "1" if self._parse_bool(value) else "0",
            "decimal_to_string": lambda value: str(float(value)) if value is not None else "",
            "string_to_decimal": lambda value: Decimal(str(value)) if str(value).strip() else None,
            "null_if_empty": lambda value: None if value is None or str(value).strip() == "" else value,
            "default_if_empty": lambda value, default=None: default if value is None or str(value).strip() == "" else value,
        }
        return transformations
    
    def _format_date(self, value: Any, format_str: str) -> str:
        """Format a date value to string."""
        if value is None:
            return ""
        
        if isinstance(value, (datetime, date)):
            return value.strftime(format_str)
        
        try:
            # Try parsing common date formats
            if isinstance(value, str):
                # Try ISO format first
                try:
                    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
                    return dt.strftime(format_str)
                except ValueError:
                    # Try other common formats
                    for fmt in ["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y%m%d"]:
                        try:
                            dt = datetime.strptime(value, fmt)
                            return dt.strftime(format_str)
                        except ValueError:
                            continue
        except Exception:
            pass
        
        return str(value)
    
    def _mask_email(self, value: str) -> str:
        """Mask email address for privacy."""
        if not value or "@" not in str(value):
            return str(value) if value else ""
        
        email = str(value)
        parts = email.split("@")
        if len(parts) != 2:
            return email
        
        username = parts[0]
        domain = parts[1]
        
        if len(username) > 2:
            masked_username = username[0] + "*" * (len(username) - 2) + username[-1]
        else:
            masked_username = "*" * len(username)
        
        return f"{masked_username}@{domain}"
    
    def _normalize_phone(self, value: str) -> str:
        """Normalize phone number to E.164 format."""
        if not value:
            return ""
        
        phone = re.sub(r'\D', '', str(value))
        if not phone:
            return ""
        
        # Assume US numbers for now
        if len(phone) == 10:
            return f"+1{phone}"
        elif len(phone) == 11 and phone.startswith('1'):
            return f"+{phone}"
        else:
            # Return as-is with country code if present
            return f"+{phone}" if not phone.startswith('+') else phone
    
    def _parse_bool(self, value: Any) -> bool:
        """Parse various boolean representations."""
        if isinstance(value, bool):
            return value
        
        if isinstance(value, (int, float)):
            return bool(value)
        
        if isinstance(value, str):
            value_lower = value.lower().strip()
            if value_lower in ('true', 'yes', 'y', '1', 'on'):
                return True
            elif value_lower in ('false', 'no', 'n', '0', 'off', ''):
                return False
        
        try:
            return bool(int(value))
        except (ValueError, TypeError):
            return bool(value)
    
    def map_data(
        self,
        source_data: Dict[str, Any],
        mapping_config: Optional[Dict[str, Any]] = None,
        transformation_rules: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Map source data to target format using mapping and transformation rules.
        
        Args:
            source_data: Source data dictionary
            mapping_config: Field mapping configuration (overrides bind_config)
            transformation_rules: Transformation rules (overrides bind_config)
            
        Returns:
            Mapped target data dictionary
            
        Raises:
            MappingError: If mapping fails
        """
        try:
            # Use provided config or bind_config
            if mapping_config is None and self.bind_config:
                mapping_config = self.bind_config.mapping_configuration
            
            if transformation_rules is None and self.bind_config:
                transformation_rules = self.bind_config.transformation_rules
            
            if not mapping_config:
                # If no mapping config, return source data as-is (with transformations)
                target_data = dict(source_data)
            else:
                # Apply field mappings
                target_data = self._apply_field_mappings(source_data, mapping_config)
            
            # Apply transformations if specified
            if transformation_rules:
                target_data = self._apply_transformations(target_data, transformation_rules)
            
            # Validate and clean the target data
            target_data = self._clean_mapped_data(target_data)
            
            return target_data
            
        except Exception as e:
            logger.error(f"Data mapping failed: {str(e)}", exc_info=True)
            raise MappingError(f"Data mapping failed: {str(e)}")
    
    def _apply_field_mappings(
        self,
        source_data: Dict[str, Any],
        mapping_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Apply field mappings from source to target."""
        target_data = {}
        
        for target_field, mapping_spec in mapping_config.items():
            try:
                value = self._resolve_mapping_spec(source_data, mapping_spec)
                target_data[target_field] = value
            except Exception as e:
                logger.warning(
                    f"Failed to map field '{target_field}' using spec {mapping_spec}: {str(e)}"
                )
                # Continue with other fields
                continue
        
        return target_data
    
    def _resolve_mapping_spec(
        self,
        source_data: Dict[str, Any],
        mapping_spec: Union[str, Dict[str, Any], List]
    ) -> Any:
        """Resolve a mapping specification to a value."""
        if isinstance(mapping_spec, str):
            # Simple field reference
            return self._get_nested_value(source_data, mapping_spec)
        
        elif isinstance(mapping_spec, dict):
            # Complex mapping with transformations or conditional logic
            if "field" in mapping_spec:
                # Get base value from field
                base_value = self._get_nested_value(source_data, mapping_spec["field"])
                
                # Apply transformations if specified
                if "transform" in mapping_spec:
                    transform_spec = mapping_spec["transform"]
                    if isinstance(transform_spec, str):
                        base_value = self._apply_transformation(base_value, transform_spec)
                    elif isinstance(transform_spec, list):
                        for transform in transform_spec:
                            base_value = self._apply_transformation(base_value, transform)
                
                # Apply default if value is empty/null
                if (base_value is None or str(base_value).strip() == "") and "default" in mapping_spec:
                    return mapping_spec["default"]
                
                return base_value
            
            elif "value" in mapping_spec:
                # Fixed value
                return mapping_spec["value"]
            
            elif "concat" in mapping_spec:
                # Concatenate multiple fields
                parts = []
                for part_spec in mapping_spec["concat"]:
                    if isinstance(part_spec, str):
                        part_value = self._get_nested_value(source_data, part_spec)
                    elif isinstance(part_spec, dict) and "value" in part_spec:
                        part_value = part_spec["value"]
                    elif isinstance(part_spec, dict) and "field" in part_spec:
                        part_value = self._get_nested_value(source_data, part_spec["field"])
                    else:
                        part_value = str(part_spec)
                    
                    if part_value is not None:
                        parts.append(str(part_value))
                
                separator = mapping_spec.get("separator", " ")
                return separator.join(parts)
            
            elif "conditional" in mapping_spec:
                # Conditional mapping
                condition = mapping_spec["conditional"]
                for case in condition.get("cases", []):
                    if self._evaluate_condition(source_data, case.get("when", {})):
                        return self._resolve_mapping_spec(source_data, case["then"])
                
                # Default case
                return self._resolve_mapping_spec(
                    source_data, 
                    condition.get("default", None)
                )
        
        elif isinstance(mapping_spec, list):
            # List of alternatives - try each until one succeeds
            for alt_spec in mapping_spec:
                try:
                    value = self._resolve_mapping_spec(source_data, alt_spec)
                    if value is not None and str(value).strip() != "":
                        return value
                except Exception:
                    continue
            return None
        
        else:
            # Literal value
            return mapping_spec
    
    def _get_nested_value(self, data: Dict[str, Any], path: str) -> Any:
        """Get value from nested dictionary using dot notation."""
        if not path:
            return None
        
        current = data
        parts = path.split(".")
        
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            elif isinstance(current, list) and part.isdigit():
                idx = int(part)
                if 0 <= idx < len(current):
                    current = current[idx]
                else:
                    return None
            else:
                # Try bracket notation
                if isinstance(current, dict):
                    # Check if part is a key with brackets
                    if part.startswith("[") and part.endswith("]"):
                        key = part[1:-1]
                        if key in current:
                            current = current[key]
                        else:
                            return None
                    else:
                        return None
                else:
                    return None
        
        return current
    
    def _apply_transformation(self, value: Any, transform_spec: Union[str, Dict]) -> Any:
        """Apply a transformation to a value."""
        if isinstance(transform_spec, str):
            # Simple transformation function name
            if transform_spec in self._transformation_functions:
                func = self._transformation_functions[transform_spec]
                return func(value)
            else:
                raise TransformationError(f"Unknown transformation: {transform_spec}")
        
        elif isinstance(transform_spec, dict):
            # Complex transformation with parameters
            transform_type = transform_spec.get("type")
            params = transform_spec.get("params", {})
            
            if transform_type == "regex_replace":
                pattern = params.get("pattern", "")
                replacement = params.get("replacement", "")
                flags = params.get("flags", 0)
                
                if not pattern:
                    return value
                
                import re
                if isinstance(value, str):
                    return re.sub(pattern, replacement, value, flags=flags)
                else:
                    return value
            
            elif transform_type == "custom_function":
                func_name = params.get("function")
                if func_name and func_name in self._transformation_functions:
                    func = self._transformation_functions[func_name]
                    return func(value, **{k: v for k, v in params.items() if k != "function"})
                else:
                    raise TransformationError(f"Unknown custom function: {func_name}")
            
            else:
                raise TransformationError(f"Unknown transformation type: {transform_type}")
        
        else:
            return value
    
    def _apply_transformations(
        self,
        data: Dict[str, Any],
        transformation_rules: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Apply all transformation rules to data."""
        result = dict(data)
        
        for rule in transformation_rules:
            try:
                target_field = rule.get("field")
                transform_spec = rule.get("transform")
                
                if not target_field or not transform_spec:
                    continue
                
                # Get current value
                current_value = result.get(target_field)
                
                # Apply transformation
                transformed_value = self._apply_transformation(current_value, transform_spec)
                
                # Update result
                result[target_field] = transformed_value
                
            except Exception as e:
                logger.warning(f"Failed to apply transformation rule {rule}: {str(e)}")
                continue
        
        return result
    
    def _evaluate_condition(self, data: Dict[str, Any], condition: Dict[str, Any]) -> bool:
        """Evaluate a condition against data."""
        if not condition:
            return True
        
        operator = condition.get("operator", "eq")
        field = condition.get("field")
        value = condition.get("value")
        
        if field is None:
            return False
        
        actual_value = self._get_nested_value(data, field)
        
        # Handle None values
        if actual_value is None:
            return operator in ["is_null", "empty"] and (value is None or value == "")
        
        # Convert to appropriate type for comparison
        if isinstance(value, str) and isinstance(actual_value, (int, float, Decimal)):
            try:
                if "." in value:
                    compare_value = float(value)
                else:
                    compare_value = int(value)
                actual_value = float(actual_value) if isinstance(actual_value, Decimal) else actual_value
            except ValueError:
                compare_value = value
        else:
            compare_value = value
        
        # Apply operator
        if operator == "eq":
            return actual_value == compare_value
        elif operator == "ne":
            return actual_value != compare_value
        elif operator == "gt":
            return actual_value > compare_value
        elif operator == "lt":
            return actual_value < compare_value
        elif operator == "ge":
            return actual_value >= compare_value
        elif operator == "le":
            return actual_value <= compare_value
        elif operator == "contains":
            return compare_value in str(actual_value)
        elif operator == "not_contains":
            return compare_value not in str(actual_value)
        elif operator == "starts_with":
            return str(actual_value).startswith(str(compare_value))
        elif operator == "ends_with":
            return str(actual_value).endswith(str(compare_value))
        elif operator == "is_null":
            return actual_value is None
        elif operator == "not_null":
            return actual_value is not None
        elif operator == "empty":
            return not actual_value or str(actual_value).strip() == ""
        elif operator == "not_empty":
            return actual_value and str(actual_value).strip() != ""
        elif operator == "in":
            return actual_value in compare_value
        elif operator == "not_in":
            return actual_value not in compare_value
        else:
            return False
    
    def _clean_mapped_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Clean mapped data by removing None values and empty strings."""
        cleaned = {}
        
        for key, value in data.items():
            if value is None:
                continue
            
            if isinstance(value, str) and value.strip() == "":
                continue
            
            if isinstance(value, dict):
                # Recursively clean nested dictionaries
                nested_cleaned = self._clean_mapped_data(value)
                if nested_cleaned:  # Only include if it has content
                    cleaned[key] = nested_cleaned
            elif isinstance(value, list):
                # Clean list items
                cleaned_list = []
                for item in value:
                    if isinstance(item, dict):
                        item_cleaned = self._clean_mapped_data(item)
                        if item_cleaned:
                            cleaned_list.append(item_cleaned)
                    elif item is not None and not (isinstance(item, str) and item.strip() == ""):
                        cleaned_list.append(item)
                
                if cleaned_list:
                    cleaned[key] = cleaned_list
            else:
                cleaned[key] = value
        
        return cleaned
    
    def register_custom_transformation(self, name: str, func: callable) -> None:
        """Register a custom transformation function."""
        self._transformation_functions[name] = func
    
    def get_available_transformations(self) -> List[str]:
        """Get list of available transformation names."""
        return list(self._transformation_functions.keys())


# Singleton instance for convenience
_default_mapper = None


def get_default_mapper(bind_config: Optional[BindConfiguration] = None) -> DataMapper:
    """Get or create the default data mapper instance."""
    global _default_mapper
    if _default_mapper is None:
        _default_mapper = DataMapper(bind_config)
    return _default_mapper


def map_data(
    source_data: Dict[str, Any],
    mapping_config: Optional[Dict[str, Any]] = None,
    transformation_rules: Optional[List[Dict[str, Any]]] = None,
    bind_config: Optional[BindConfiguration] = None
) -> Dict[str, Any]:
    """
    Convenience function to map data using default mapper.
    
    Args:
        source_data: Source data dictionary
        mapping_config: Field mapping configuration
        transformation_rules: Transformation rules
        bind_config: BindConfiguration containing rules
        
    Returns:
        Mapped target data dictionary
    """
    mapper = get_default_mapper(bind_config)
    return mapper.map_data(source_data, mapping_config, transformation_rules)


def validate_mapping_result(
    result: Dict[str, Any],
    expected_schema: Optional[Dict[str, Any]] = None
) -> bool:
    """
    Validate mapping result against expected schema.
    
    Args:
        result: Mapping result to validate
        expected_schema: Expected schema with type hints
        
    Returns:
        True if validation passes, False otherwise
    """
    if not expected_schema:
        return True
    
    try:
        # Simple validation - check required fields exist
        for field, spec in expected_schema.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if field not in result:
                    return False
        
        return True
    except Exception:
        return False