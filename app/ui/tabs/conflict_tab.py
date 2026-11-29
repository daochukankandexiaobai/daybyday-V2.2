from __future__ import annotations

from app.ui.primitives import CardFrame
from app.ui.ui_helpers import batch_table_update, configure_date_edit, fit_table_columns
from app.ui.widgets.empty_state import EmptyStateOverlay
from app.utils.qt_compat import QDate
from app.utils.qt_compat import (
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.utils.date_utils import settlement_cycle_display_code


class ConflictTab(QWidget):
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
        filters = QHBoxLayout()
        filters.setContentsMargins(0, 0, 0, 0)
        filters.setSpacing(8)
        filters.addWidget(QLabel("开始日期"))
        self.start_date = configure_date_edit(QDateEdit())
        self.start_date.setDate(QDate.currentDate().addMonths(-1))

        filters.addWidget(self.start_date)
        filters.addWidget(QLabel("结束日期"))
        self.end_date = configure_date_edit(QDateEdit())
        self.end_date.setDate(QDate.currentDate())

        filters.addWidget(self.end_date)
        filters.addStretch(1)
        self.reset_btn = QPushButton("重置")
        self.reset_btn.setProperty("buttonRole", "secondary")
        self.query_btn = QPushButton("查询冲突")
        self.query_btn.setProperty("buttonRole", "primary")
        filters.addWidget(self.reset_btn)
        filters.addWidget(self.query_btn)
        filter_card.content_layout.addLayout(filters)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            [
                "导入时间", "文件名", "团队", "结算周期", "文件路径", "导出ID", "模板版本", "结果", "详情",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.empty_overlay = EmptyStateOverlay(self.table, "当前时间范围无冲突记录")

        root.addWidget(filter_card)
        root.addWidget(self.table, 1)

        self.query_btn.clicked.connect(self.on_query)
        self.reset_btn.clicked.connect(self.on_reset)
        self._fit_table_columns()

    def _fit_table_columns(self) -> None:
        fit_table_columns(self.table, min_width=92, max_width=260, padding=28)

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.start_date, self.end_date):
            configure_date_edit(edit, factor)
        self._fit_table_columns()

    def on_query(self) -> None:
        rows = self.import_service.list_conflict_logs(
            start_date=self.start_date.date().toString("yyyy-MM-dd"),
            end_date=self.end_date.date().toString("yyyy-MM-dd"),
        )
        with batch_table_update(self.table):
            self._fill_rows(rows)

    def _fill_rows(self, rows) -> None:
        self.table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            values = [
                row.get("import_time", ""),
                row.get("file_name", ""),
                row.get("team_name", ""),
                settlement_cycle_display_code(cycle_code=str(row.get("settlement_cycle_code", ""))),
                row.get("file_path", ""),
                row.get("export_id", ""),
                row.get("template_version", ""),
                row.get("result", ""),
                row.get("message", ""),
            ]
            for col_idx, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col_idx in (4, 8):
                    item.setToolTip(str(value))
                self.table.setItem(row_idx, col_idx, item)
        self._fit_table_columns()

    def on_reset(self) -> None:
        self.start_date.setDate(QDate.currentDate().addMonths(-1))
        self.end_date.setDate(QDate.currentDate())
        self.on_query()
