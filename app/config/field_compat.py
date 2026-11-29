from __future__ import annotations

from typing import Dict, List

from app.config.field_registry import (
    DATA_TYPE_AMOUNT,
    DATA_TYPE_DATE,
    DATA_TYPE_INT,
    DATA_TYPE_TEXTAREA,
    FieldSpec,
    template_field_specs,
)


def _template_type(spec: FieldSpec) -> str:
    if spec.data_type == DATA_TYPE_DATE:
        return "date"
    if spec.data_type == DATA_TYPE_INT:
        return "int"
    if spec.data_type == DATA_TYPE_TEXTAREA:
        return "textarea"
    if spec.data_type == DATA_TYPE_AMOUNT:
        # Keep the legacy template contract: amount-like cells are typed as text.
        return "text"
    return "text"


def default_template_fields(*, include_future: bool = False) -> List[Dict]:
    """Build template_fields-compatible dictionaries from the field center.

    include_future defaults to False so callers can opt in without changing the
    current production template shape.
    """
    fields = []
    for spec in template_field_specs(include_future=include_future):
        fields.append(
            {
                "field_key": spec.resolved_template_key,
                "field_label": spec.label,
                "field_type": _template_type(spec),
                "is_required": 1 if spec.template_required else 0,
                "display_order": int(spec.template_order),
            }
        )
    return fields
