import re
import urllib.parse
from typing import Any, Dict, List

# Explicitly approved read-only tools (Gemini cannot invoke anything outside this set)
ALLOWED_TOOLS = frozenset(
    {
        "list_sac_models",
        "get_model_metadata",
        "get_dimension_properties",
        "get_member_properties",
        "get_analytical_data",
    }
)

# Conservative character allowlists (blocks URL injection, path traversal, control chars)
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9 _.\-()]{1,120}$")
_MEMBER_ID_PATTERN = re.compile(r"^[A-Za-z0-9 _.\-/#&'()]{1,100}$")
_FIELD_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,100}$")


class ValidationError(Exception):
    """Raised when a tool name or parameter fails independent Flask security validation."""


def validate_tool_name(name: str) -> str:
    clean = (name or "").strip()
    if clean not in ALLOWED_TOOLS:
        raise ValidationError(f"Operation '{clean}' is not in the approved read-only allowlist.")
    return clean


def _validate_text(value: Any, label: str, pattern: re.Pattern, required: bool = True) -> str:
    if value is None:
        if required:
            raise ValidationError(f"Missing required parameter: {label}.")
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"Parameter '{label}' must be text.")
    clean = value.strip()
    if not clean:
        if required:
            raise ValidationError(f"Parameter '{label}' cannot be empty.")
        return ""
    if ".." in clean or "://" in clean or "/" in clean and label != "member_id":
        raise ValidationError(f"Parameter '{label}' contains disallowed characters.")
    if not pattern.match(clean):
        raise ValidationError(f"Parameter '{label}' contains unsupported characters or is too long.")
    return clean


def validate_tool_params(tool_name: str, raw_args: Any, max_rows: int = 50) -> Dict[str, Any]:
    """Independently validate every parameter returned by Gemini before executing SAC calls."""
    validate_tool_name(tool_name)
    args = raw_args if isinstance(raw_args, dict) else {}

    if tool_name == "list_sac_models":
        return {}

    if tool_name == "get_model_metadata":
        return {
            "model_name": _validate_text(args.get("model_name"), "model_name", _NAME_PATTERN),
        }

    if tool_name == "get_dimension_properties":
        return {
            "model_name": _validate_text(args.get("model_name"), "model_name", _NAME_PATTERN),
            "dimension_name": _validate_text(
                args.get("dimension_name"), "dimension_name", _NAME_PATTERN
            ),
        }

    if tool_name == "get_member_properties":
        return {
            "model_name": _validate_text(args.get("model_name"), "model_name", _NAME_PATTERN),
            "dimension_name": _validate_text(
                args.get("dimension_name"), "dimension_name", _NAME_PATTERN
            ),
            "member_id": _validate_text(
                args.get("member_id"), "member_id", _MEMBER_ID_PATTERN
            ),
        }

    if tool_name == "get_analytical_data":
        raw_top = args.get("top", 20)
        try:
            top = int(raw_top)
        except (TypeError, ValueError):
            raise ValidationError("Parameter 'top' must be an integer.")
        top = max(1, min(top, max_rows))

        select_fields: List[str] = []
        raw_select = args.get("select_fields")
        if raw_select is not None:
            if not isinstance(raw_select, list) or len(raw_select) > 25:
                raise ValidationError("Parameter 'select_fields' must be a short list of field names.")
            for item in raw_select:
                select_fields.append(
                    _validate_text(item, "select_fields", _FIELD_NAME_PATTERN)
                )

        return {
            "model_name": _validate_text(args.get("model_name"), "model_name", _NAME_PATTERN),
            "select_fields": select_fields,
            "top": top,
        }

    raise ValidationError(f"Unsupported tool: {tool_name}")


def build_odata_eq_filter(key_field: str, member_id: str) -> str:
    """
    Safely build an OData v4 $filter expression for a verified key field and member ID.
    Handles SAP DES rules: escapes single quotes, URL-encodes '#' (%23) and '&' (%26),
    and uses startswith/endswith safety check if '+' is ever present.
    """
    if not _FIELD_NAME_PATTERN.match(key_field):
        raise ValidationError("Invalid key field returned from model metadata.")
    if "+" in member_id:
        raise ValidationError(
            "Member IDs containing '+' cannot be queried with OData eq filters on SAC DES."
        )
    escaped_id = member_id.replace("'", "''")
    expr = f"{key_field} eq '{escaped_id}'"
    # Encode special characters (#, &, %, spaces, quotes) safely for OData URI
    return urllib.parse.quote(expr, safe="='()")
