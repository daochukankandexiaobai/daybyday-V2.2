from __future__ import annotations

from typing import Tuple

from app.config.field_registry import (
    daily_amount_field_keys,
    daily_int_field_keys,
    export_field_keys,
    get_field_spec,
)


CONFIGURED_DAILY_INT_FIELD_KEYS: Tuple[str, ...] = daily_int_field_keys(include_future=True)
CONFIGURED_DAILY_AMOUNT_FIELD_KEYS: Tuple[str, ...] = daily_amount_field_keys(include_future=True)
CONFIGURED_JSON_EXPORT_FIELD_KEYS: Tuple[str, ...] = export_field_keys("json", include_future=True)


def get_format_type(field_key: str) -> str:
    return get_field_spec(field_key).format_type


def get_default_value(field_key: str):
    return get_field_spec(field_key).default


def get_aggregation_strategy(field_key: str) -> str:
    return get_field_spec(field_key).aggregation


__all__ = [
    "CONFIGURED_DAILY_INT_FIELD_KEYS",
    "CONFIGURED_DAILY_AMOUNT_FIELD_KEYS",
    "CONFIGURED_JSON_EXPORT_FIELD_KEYS",
    "get_aggregation_strategy",
    "get_default_value",
    "get_format_type",
]
