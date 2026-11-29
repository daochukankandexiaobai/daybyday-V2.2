from __future__ import annotations

from pathlib import Path

from app.ui.primitives import AlertBanner, CardFrame, ToggleGroup
from app.ui.ui_helpers import batch_table_update, configure_date_edit, fit_table_columns
from app.ui.widgets.busy_feedback import run_with_busy_button
from app.ui.widgets.empty_state import EmptyStateOverlay
from app.ui.widgets.toast import show_export_toast
from app.utils.format_utils import format_int_display, format_money_display, format_percent
from app.utils.qt_compat import (
    QAbstractItemView,
    QComboBox,
    QDate,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    Qt,
)


class SummaryTab(QWidget):
    def __init__(self, summary_service, excel_service, settings_service, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.summary_service = summary_service
        self.excel_service = excel_service
        self.settings_service = settings_service
        self.settlement_cycle_service = summary_service.settlement_cycle_service
        self._build_ui()
        self.on_query()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(8)

        filter_card = CardFrame(margins=(12, 8, 12, 8), spacing=6, parent=self)
        filter_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(8)

        self.mode_combo = ToggleGroup(["周报", "月报", "自定义"], filter_card)
        self.mode_combo.setCurrentText("月报")

        self.base_date_label = QLabel("基准日期", filter_card)
        self.base_date_label.setObjectName("summaryTitle")
        self.base_date = configure_date_edit(QDateEdit(filter_card))
        self.base_date.setDate(QDate.currentDate())

        self.custom_start_label = QLabel("起", filter_card)
        self.custom_start_label.setObjectName("summaryTitle")
        self.custom_start = configure_date_edit(QDateEdit(filter_card))
        self.custom_start.setDate(QDate.currentDate())

        self.custom_end_label = QLabel("止", filter_card)
        self.custom_end_label.setObjectName("summaryTitle")
        self.custom_end = configure_date_edit(QDateEdit(filter_card))
        self.custom_end.setDate(QDate.currentDate())

        group_lbl = QLabel("聚合维度", filter_card)
        group_lbl.setObjectName("summaryTitle")
        self.group_by_combo = QComboBox(filter_card)
        self.group_by_combo.addItems(["全公司", "区域", "团队", "客户经理"])
        self.group_by_combo.setMinimumWidth(100)

        self.range_info = QLabel("", filter_card)
        self.range_info.setObjectName("hintText")

        self.reset_btn = QPushButton("重置", filter_card)
        self.reset_btn.setProperty("buttonRole", "secondary")
        self.query_btn = QPushButton("查询", filter_card)
        self.query_btn.setProperty("buttonRole", "accent")
        self.export_btn = QPushButton("导出Excel", filter_card)
        self.export_btn.setProperty("buttonRole", "primary")

        row1.addWidget(self.mode_combo)
        row1.addWidget(self.base_date_label)
        row1.addWidget(self.base_date)
        row1.addWidget(self.custom_start_label)
        row1.addWidget(self.custom_start)
        row1.addWidget(self.custom_end_label)
        row1.addWidget(self.custom_end)
        row1.addWidget(group_lbl)
        row1.addWidget(self.group_by_combo)
        row1.addWidget(self.range_info)
        row1.addStretch(1)
        row1.addWidget(self.reset_btn)
        row1.addWidget(self.query_btn)
        row1.addWidget(self.export_btn)
        filter_card.content_layout.addLayout(row1)

        self.rule_banner = AlertBanner("", variant="warning", parent=self)
        self.rule_banner.hide()
        self.rule_info = self.rule_banner.message_label

        self.table = QTableWidget(0, 13, self)
        self.table.setHorizontalHeaderLabels(
            [
                "分组",
                "记录数",
                "累计回款金额",
                "累计放款金额",
                "累计邀约",
                "累计签约量",
                "累计优质上门量",
                "签约率",
                "优质上门率",
                "批复率",
                "回款转化率",
                "目标完成进度",
                "结算周期目标",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.empty_overlay = EmptyStateOverlay(
            self.table, "暂无汇总数据", "请调整统计周期或聚合维度后重新查询。", "重置条件", self.on_reset
        )

        root.addWidget(filter_card)
        root.addWidget(self.rule_banner)
        root.addWidget(self.table, 1)

        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        self.group_by_combo.currentIndexChanged.connect(lambda *_: self.on_query())
        self.query_btn.clicked.connect(self.on_query)
        self.export_btn.clicked.connect(self.on_export)
        self.reset_btn.clicked.connect(self.on_reset)
        self.on_mode_changed(self.mode_combo.currentText())

    def on_mode_changed(self, mode: str) -> None:
        is_custom = mode == "自定义"
        self.base_date_label.setVisible(not is_custom)
        self.base_date.setVisible(not is_custom)
        for widget in (self.custom_start_label, self.custom_start, self.custom_end_label, self.custom_end):
            widget.setVisible(is_custom)

    def _resolve_dates(self) -> tuple[str, str] | None:
        mode = self.mode_combo.currentText()
        try:
            if mode == "自定义":
                start, end = self.settlement_cycle_service.resolve_report_range(
                    mode,
                    self.base_date.date().toPython(),
                    self.custom_start.date().toPython(),
                    self.custom_end.date().toPython(),
                )
            else:
                start, end = self.settlement_cycle_service.resolve_report_range(
                    mode, self.base_date.date().toPython()
                )
            return start.isoformat(), end.isoformat()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "提示", str(exc))
            return None

    def on_query(self) -> None:
        resolved = self._resolve_dates()
        if not resolved:
            return

        start_date, end_date = resolved
        rows = self.summary_service.aggregate_records(start_date, end_date, self.group_by_combo.currentText())

        with batch_table_update(self.table):
            self.table.setRowCount(len(rows))
            for row_idx, row in enumerate(rows):
                values = [
                    row.get("group_name", ""),
                    format_int_display(row.get("record_count")),
                    format_money_display(row.get("repayment_amount_cumulative")),
                    format_money_display(row.get("loan_amount_cumulative")),
                    format_int_display(row.get("invitation_cumulative")),
                    format_int_display(row.get("signing_count_cumulative")),
                    format_int_display(row.get("quality_visit_count_cumulative")),
                    format_percent(row.get("signing_rate")),
                    format_percent(row.get("quality_visit_rate")),
                    format_percent(row.get("approval_rate")),
                    format_percent(row.get("repayment_conversion_rate")),
                    "" if row.get("cross_cycle") else format_percent(row.get("target_progress")),
                    format_money_display(row.get("team_cycle_target")),
                ]
                for col_idx, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    item.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(row_idx, col_idx, item)
            fit_table_columns(self.table, min_width=76, max_width=240, padding=26)

        self.range_info.setText(f"{start_date} ~ {end_date}")
        cross_cycle = any(row.get("cross_cycle") for row in rows)
        notice = "跨结算周期区间：目标完成进度不参与计算（已置空）" if cross_cycle else ""
        self.rule_banner.set_message(notice, "warning")
        self.rule_banner.setVisible(bool(notice))

    def on_export(self) -> None:
        resolved = self._resolve_dates()
        if not resolved:
            return

        start_date, end_date = resolved
        from app.utils.paths import app_data_dir

        default_dir = self.settings_service.get("default_export_dir", "").strip() or str(app_data_dir("exports").resolve())
        suggested = str(Path(default_dir) / f"公司汇总_{start_date}_{end_date}.xlsx")
        file_path, _ = QFileDialog.getSaveFileName(self, "导出Excel", suggested, "Excel Files (*.xlsx)")
        if not file_path:
            return

        def export_excel():
            dataset = self.summary_service.build_company_dataset(start_date, end_date)
            return self.excel_service.export_company_report(
                file_path=file_path,
                company_name=self.settings_service.get("company_name", "示例公司"),
                start_date=start_date,
                end_date=end_date,
                dataset=dataset,
            )

        ok, info = run_with_busy_button(self.export_btn, "导出中…", export_excel, self)
        if ok:
            target = Path(info)
            show_export_toast(self, f"已导出 {target.name}", target.resolve().parent)
        else:
            QMessageBox.warning(self, "导出失败", info)

    def on_reset(self) -> None:
        self.mode_combo.setCurrentText("月报")
        self.base_date.setDate(QDate.currentDate())
        self.custom_start.setDate(QDate.currentDate())
        self.custom_end.setDate(QDate.currentDate())
        self.group_by_combo.setCurrentText("全公司")
        self.on_query()

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.base_date, self.custom_start, self.custom_end):
            configure_date_edit(edit, factor)
        fit_table_columns(self.table, min_width=76, max_width=240, padding=26)
