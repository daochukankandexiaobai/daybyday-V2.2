from __future__ import annotations

from typing import Any


def format_money(value: Any) -> str:
    return f"{float(value or 0):.2f}"


def format_money_display(value: Any) -> str:
    """带千分位分隔符的金融金额展示格式（仅用于只读表格与 KPI 卡片）。"""
    return f"{float(value or 0):,.2f}"


def format_int(value: Any) -> str:
    return str(int(value or 0))


def format_int_display(value: Any) -> str:
    """带千分位分隔符的整数展示格式（仅用于只读表格与 KPI 卡片）。"""
    return f"{int(round(float(value or 0))):,}"


def format_percent(value: Any) -> str:
    if value is None:
        return ""
    return f"{float(value) * 100:.2f}%"
