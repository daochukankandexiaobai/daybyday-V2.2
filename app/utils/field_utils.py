from __future__ import annotations

from typing import Any, Optional

from app.config.field_registry import (
    FORMAT_AMOUNT,
    FORMAT_DATE,
    FORMAT_INT,
    FORMAT_PERCENT,
    FieldSpec,
    get_field_spec,
    has_field,
)
from app.config.field_rules import get_format_type
from app.utils.format_utils import format_int, format_money, format_percent


def get_field(field_key: str) -> Optional[FieldSpec]:
    if not has_field(field_key):
        return None
    return get_field_spec(field_key)


def format_type_for(field_key: str, fallback: str = "text") -> str:
    spec = get_field(field_key)
    if spec is None:
        return fallback
    return get_format_type(field_key)


def format_field_value(field_key: str, value: Any) -> str:
    fmt = format_type_for(field_key)
    if fmt == FORMAT_AMOUNT:
        return format_money(value)
    if fmt == FORMAT_INT:
        return format_int(value)
    if fmt == FORMAT_PERCENT:
        return format_percent(value)
    if fmt == FORMAT_DATE:
        return str(value or "")
    return str(value if value is not None else "")
