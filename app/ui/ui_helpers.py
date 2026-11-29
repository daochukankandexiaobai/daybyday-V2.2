from __future__ import annotations

from pathlib import Path
from contextlib import contextmanager
from typing import Any, Mapping, Sequence

from app.config.field_registry import DATA_TYPE_AMOUNT, DATA_TYPE_INT, DATA_TYPE_PERCENT, get_field_spec
from app.services.target_alert_service import TargetAlertService
from app.utils.format_utils import (
    format_int,
    format_int_display,
    format_money,
    format_money_display,
    format_percent,
)
from app.utils.paths import app_data_dir
from app.utils.qt_compat import (
    QColor,
    QComboBox,
    QDate,
    QDateEdit,
    QFontMetrics,
    QHeaderView,
    QLabel,
    QListWidget,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
    Qt,
)


ALERT_STATUS_COLORS = {
    "lagging": "#FDE2E2",
    "warning": "#FFF4CC",
    "ok": "#DCFCE7",
    "excellent": "#CCFBF1",
}


@contextmanager
def batch_table_update(table: QTableWidget):
    updates = table.updatesEnabled()
    signals = table.blockSignals(True)
    table.setUpdatesEnabled(False)
    try:
        yield
    finally:
        table.blockSignals(signals)
        table.setUpdatesEnabled(updates)


def alert_status_color(status_code: str) -> QColor | None:
    hex_color = ALERT_STATUS_COLORS.get(str(status_code or ""))
    return QColor(hex_color) if hex_color else None


def alert_status_label(status_code: str) -> str:
    code = str(status_code or "")
    return TargetAlertService.STATUS_LABELS.get(code, code)


def resolve_image_output_dir(settings_service) -> Path:
    raw = ""
    if settings_service is not None:
        raw = str(settings_service.get("default_export_dir", "") or "").strip()
    if raw:
        return Path(raw) / "images"
    return app_data_dir("exports") / "images"


def resolve_field_data_type(field_def_map: Mapping[str, Mapping[str, Any]], field_key: str) -> str:
    field_def = field_def_map.get(field_key, {})
    data_type = str(field_def.get("data_type", "") or "")
    if data_type:
        return data_type
    return get_field_spec(field_key).data_type


def format_table_field_value(
    field_def_map: Mapping[str, Mapping[str, Any]],
    field_key: str,
    row: Mapping[str, Any],
    *,
    empty_if_none_keys: Sequence[str] = (),
    thousands: bool = False,
) -> str:
    value = row.get(field_key)
    if value is None and field_key in empty_if_none_keys:
        return ""
    data_type = resolve_field_data_type(field_def_map, field_key)
    if data_type in {DATA_TYPE_AMOUNT, "money", "decimal"}:
        return format_money_display(value) if thousands else format_money(value)
    if data_type == DATA_TYPE_INT:
        return format_int_display(value) if thousands else format_int(value)
    if data_type == DATA_TYPE_PERCENT:
        return format_percent(value)
    return "" if value is None else str(value)


def create_readonly_target_item(target: float) -> QTableWidgetItem:
    item = QTableWidgetItem(format_money_display(target))
    item.setTextAlignment(Qt.AlignCenter)
    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    item.setToolTip("由周期目标设置中的各周目标回款自动汇总")
    return item


def get_checked_list_ids(list_widget: QListWidget) -> list[int]:
    ids: list[int] = []
    for i in range(list_widget.count()):
        item = list_widget.item(i)
        if item is not None and item.checkState() == Qt.Checked:
            item_id = int(item.data(Qt.UserRole) or 0)
            if item_id > 0:
                ids.append(item_id)
    return ids


def set_all_list_checked(list_widget: QListWidget, checked: bool) -> None:
    state = Qt.Checked if checked else Qt.Unchecked
    for i in range(list_widget.count()):
        item = list_widget.item(i)
        if item is not None:
            item.setCheckState(state)


def apply_date_mode_visibility(
    *,
    mode: str,
    mode_week: str,
    mode_month: str,
    mode_custom: str,
    base_date_label: QLabel,
    base_date: QWidget,
    custom_start_label: QWidget,
    custom_start: QWidget,
    custom_end_label: QWidget,
    custom_end: QWidget,
    week_prev_btn: QWidget,
    week_combo: QWidget,
    week_next_btn: QWidget,
) -> None:
    is_custom = mode == mode_custom
    is_week = mode == mode_week

    base_date_label.setText("锚点日期" if mode in {mode_week, mode_month} else "基准日期")
    base_date_label.setVisible(not is_custom)
    base_date.setVisible(not is_custom)

    custom_start_label.setVisible(is_custom)
    custom_start.setVisible(is_custom)
    custom_end_label.setVisible(is_custom)
    custom_end.setVisible(is_custom)

    week_prev_btn.setVisible(is_week)
    week_combo.setVisible(is_week)
    week_next_btn.setVisible(is_week)


def populate_week_combo(
    week_combo: QComboBox,
    base_date_str: str,
    week_options: Sequence[Mapping[str, str]],
) -> None:
    week_combo.blockSignals(True)
    week_combo.clear()
    matched_idx = 0
    for idx, opt in enumerate(week_options):
        week_combo.addItem(opt["label"], opt)
        start_text = str(opt.get("start", "") or "")
        end_text = str(opt.get("end", "") or "")
        if start_text and end_text and start_text <= base_date_str <= end_text:
            matched_idx = idx
    if week_combo.count() > 0:
        week_combo.setCurrentIndex(matched_idx)
    week_combo.blockSignals(False)


def sync_base_date_from_week_combo(week_combo: QComboBox, base_date: QDateEdit) -> None:
    data = week_combo.currentData()
    if isinstance(data, dict) and data.get("start"):
        target_date = QDate.fromString(data["start"], "yyyy-MM-dd")
        if target_date.isValid():
            base_date.blockSignals(True)
            base_date.setDate(target_date)
            base_date.blockSignals(False)


def configure_date_edit(edit: QDateEdit, scale: float = 1.0) -> QDateEdit:
    """统一配置 QDateEdit：固定 yyyy-MM-dd、弹出日历且宽度充足不截字。"""
    edit.setDisplayFormat("yyyy-MM-dd")
    edit.setCalendarPopup(True)
    effective_scale = max(0.85, float(scale or 1.0))
    fm = QFontMetrics(edit.font())
    text_w = fm.horizontalAdvance("2026-12-31")
    min_w = max(134, int(round(154 * effective_scale)), text_w + int(round(46 * effective_scale)))
    edit.setMinimumWidth(min_w)
    return edit


def fit_table_columns(
    table: QTableWidget,
    *,
    min_width: int = 72,
    max_width: int = 260,
    padding: int = 26,
    stretch_columns: Sequence[int] = (),
    fixed_widths: Mapping[int, int] | None = None,
) -> None:
    """联合测量多行表头与前 80 行单元格内容，保证任何缩放下表头与内容零截字。"""
    col_count = table.columnCount()
    if col_count <= 0:
        return
    header = table.horizontalHeader()
    header_fm = QFontMetrics(header.font())
    body_fm = QFontMetrics(table.font())
    effective_padding = max(padding, int(round(header_fm.height() * 1.55)))
    effective_min = max(min_width, int(round(header_fm.height() * 4.0)))
    effective_max = max(max_width, int(round(max_width * max(1.0, header_fm.height() / 16.0))))
    stretch_set = {int(idx) for idx in stretch_columns if 0 <= int(idx) < col_count}
    fixed_map = {int(k): int(v) for k, v in (fixed_widths or {}).items()}
    sample_rows = min(table.rowCount(), 80)

    max_header_lines = 1
    for col in range(col_count):
        if col in fixed_map:
            header.setSectionResizeMode(col, QHeaderView.Interactive)
            table.setColumnWidth(col, max(44, fixed_map[col]))
            continue

        h_item = table.horizontalHeaderItem(col)
        h_text = h_item.text() if h_item is not None else ""
        h_lines = [line.strip() for line in h_text.splitlines() if line.strip()] or [h_text]
        max_header_lines = max(max_header_lines, len(h_lines))
        header_w = max((header_fm.horizontalAdvance(line) for line in h_lines), default=0)

        content_w = 0
        for row in range(sample_rows):
            item = table.item(row, col)
            if item is None:
                continue
            text = item.text()
            if not text:
                continue
            line_w = max((body_fm.horizontalAdvance(seg) for seg in text.splitlines()), default=0)
            if line_w > content_w:
                content_w = line_w

        header_required = header_w + effective_padding
        target_w = max(effective_min, header_required, content_w + max(20, effective_padding - 4))
        target_w = max(header_required, min(effective_max, target_w))
        if col in stretch_set:
            header.setSectionResizeMode(col, QHeaderView.Stretch)
            if target_w > header.minimumSectionSize():
                table.setColumnWidth(col, target_w)
        else:
            header.setSectionResizeMode(col, QHeaderView.Interactive)
            table.setColumnWidth(col, target_w)

    line_h = max(16, header_fm.lineSpacing())
    needed_header_h = max(34, max_header_lines * line_h + max(14, int(round(header_fm.height() * 0.85))))
    header.setMinimumHeight(needed_header_h)
