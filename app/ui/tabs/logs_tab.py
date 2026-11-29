from __future__ import annotations

from app.ui.primitives import CardFrame
from app.ui.theme import (
    SEMANTIC_DANGER_BG, SEMANTIC_DANGER_FG, SEMANTIC_INFO_BG, SEMANTIC_INFO_FG,
    SEMANTIC_SUCCESS_BG, SEMANTIC_SUCCESS_FG, SEMANTIC_WARNING_BG, SEMANTIC_WARNING_FG,
    SURFACE_HEADER, TEXT_SECONDARY,
)
from app.ui.ui_helpers import batch_table_update, configure_date_edit, fit_table_columns
from app.ui.widgets.empty_state import EmptyStateOverlay
from app.utils.qt_compat import QColor, QDate
from app.utils.qt_compat import (
    QComboBox,
    QDateEdit,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.utils.date_utils import settlement_cycle_display_code


class LogsTab(QWidget):
    RESULTS = {
        "success": ("成功", SEMANTIC_SUCCESS_BG, SEMANTIC_SUCCESS_FG),
        "skipped": ("已跳过", SURFACE_HEADER, TEXT_SECONDARY),
        "failed": ("失败", SEMANTIC_DANGER_BG, SEMANTIC_DANGER_FG),
        "conflict": ("冲突", SEMANTIC_WARNING_BG, SEMANTIC_WARNING_FG),
        "updated": ("已更新", SEMANTIC_INFO_BG, SEMANTIC_INFO_FG),
    }
    TYPES = {"import": "日报导入", "legacy_migration": "历史数据迁移"}

    def __init__(self, import_service, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.import_service = import_service
        self._build_ui()
        self.on_query()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(8)

        filter_card = CardFrame(margins=(12, 8, 12, 8), spacing=6, parent=self)
        filters = QGridLayout()
        filters.setContentsMargins(0, 0, 0, 0)
        filters.setHorizontalSpacing(10)
        filters.setVerticalSpacing(8)
        self.start_date = configure_date_edit(QDateEdit(filter_card))
        self.start_date.setDate(QDate.currentDate().addMonths(-1))

        self.end_date = configure_date_edit(QDateEdit(filter_card))
        self.end_date.setDate(QDate.currentDate())

        self.result_combo = QComboBox(filter_card)
        self.result_combo.addItem("全部", "")
        for code, style in self.RESULTS.items():
            self.result_combo.addItem(style[0], code)
        self.log_type_combo = QComboBox(filter_card)
        self.log_type_combo.addItem("全部", "")
        for code, label in self.TYPES.items():
            self.log_type_combo.addItem(label, code)

        self.team_filter = QLineEdit(filter_card)
        self.team_filter.setPlaceholderText("包含匹配")
        self.cycle_filter = QLineEdit(filter_card)
        self.cycle_filter.setPlaceholderText("如 2026-04期")

        self.query_btn = QPushButton("查询", filter_card)
        self.query_btn.setProperty("buttonRole", "primary")
        self.reset_btn = QPushButton("重置", filter_card)
        self.reset_btn.setProperty("buttonRole", "secondary")
        for row, fields in enumerate((
            (("开始日期", self.start_date), ("结束日期", self.end_date), ("结果", self.result_combo)),
            (("团队", self.team_filter), ("结算周期", self.cycle_filter), ("类型", self.log_type_combo)),
        )):
            for col, (label, control) in enumerate(fields):
                filters.addWidget(QLabel(label, filter_card), row, col * 2)
                filters.addWidget(control, row, col * 2 + 1)
        filters.addWidget(self.query_btn, 0, 6)
        filters.addWidget(self.reset_btn, 1, 6)
        filters.setColumnStretch(1, 1)
        filters.setColumnStretch(3, 1)
        filter_card.content_layout.addLayout(filters)

        self.table = QTableWidget(0, 19)
        self.table.setHorizontalHeaderLabels(
            [
                "日志编号", "导入时间", "日志类型", "操作人", "文件名", "团队", "最终团队",
                "结算周期", "开始日期", "结束日期", "文件路径", "导出ID", "模板版本",
                "结果", "影响记录数", "替换成员数", "替换记录数", "详情", "识别摘要",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.empty_overlay = EmptyStateOverlay(self.table, "当前条件下无导入日志", "请调整日期或筛选条件。")

        root.addWidget(filter_card)
        root.addWidget(self.table, 1)

        self.query_btn.clicked.connect(self.on_query)
        self.reset_btn.clicked.connect(self.on_reset)
        self._fit_table_columns()

    def _fit_table_columns(self) -> None:
        fit_table_columns(self.table, min_width=88, max_width=240, padding=28, fixed_widths={10: 220})

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.start_date, self.end_date):
            configure_date_edit(edit, factor)
        self._fit_table_columns()

    def on_query(self) -> None:
        rows = self.import_service.list_logs(
            start_date=self.start_date.date().toString("yyyy-MM-dd"),
            end_date=self.end_date.date().toString("yyyy-MM-dd"),
            result=self.result_combo.currentData(),
        )

        team_kw = self.team_filter.text().strip()
        cycle_kw = self.cycle_filter.text().strip()
        selected_log_type = self.log_type_combo.currentData()
        if team_kw:
            rows = [x for x in rows if team_kw in str(x.get("team_name", ""))]
        if cycle_kw:
            rows = [
                row for row in rows
                if cycle_kw in str(row.get("settlement_cycle_code") or "")
                or cycle_kw in settlement_cycle_display_code(cycle_code=str(row.get("settlement_cycle_code") or ""))
            ]
        if selected_log_type:
            rows = [x for x in rows if str(x.get("log_type", "import")) == selected_log_type]

        with batch_table_update(self.table):
            self._fill_rows(rows)

    def _fill_rows(self, rows) -> None:
        self.table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            log_type = row.get("log_type", "import")
            result = str(row.get("result") or "")
            style = self.RESULTS.get(result)
            values = [
                str(row.get("id", "")),
                row.get("import_time", ""),
                self.TYPES.get(log_type, log_type),
                row.get("operator", ""),
                row.get("file_name", ""),
                row.get("team_name", ""),
                row.get("final_team", ""),
                settlement_cycle_display_code(cycle_code=str(row.get("settlement_cycle_code", ""))),
                row.get("range_start", ""),
                row.get("range_end", ""),
                row.get("file_path", ""),
                row.get("export_id", ""),
                row.get("template_version", ""),
                style[0] if style else result,
                str(row.get("affected_record_count", 0)),
                str(row.get("replaced_member_count", 0)),
                str(row.get("replaced_record_count", 0)),
                row.get("message", ""),
                row.get("recognized_summary", ""),
            ]
            for col_idx, value in enumerate(values):
                text = "" if value is None else str(value)
                item = QTableWidgetItem(text)
                if col_idx == 13 and style:
                    item.setBackground(QColor(style[1]))
                    item.setForeground(QColor(style[2]))
                    item.setToolTip(result)
                elif col_idx in (10, 17, 18):
                    item.setToolTip(text)
                self.table.setItem(row_idx, col_idx, item)

        self._fit_table_columns()

    def on_reset(self) -> None:
        self.start_date.setDate(QDate.currentDate().addMonths(-1))
        self.end_date.setDate(QDate.currentDate())
        self.result_combo.setCurrentText("全部")
        self.log_type_combo.setCurrentText("全部")
        self.team_filter.clear()
        self.cycle_filter.clear()
        self.on_query()
