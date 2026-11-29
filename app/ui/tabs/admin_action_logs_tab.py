from __future__ import annotations

import json

from app.ui.primitives import CardFrame
from app.ui.ui_helpers import batch_table_update, configure_date_edit, fit_table_columns
from app.ui.widgets.empty_state import EmptyStateOverlay
from app.utils.qt_compat import QDate, dialog_exec
from app.utils.qt_compat import (
    QComboBox,
    QDateEdit,
    QDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class AdminActionLogsTab(QWidget):
    ACTION_OPTIONS = {
        "create_team": "创建团队", "archive_team": "归档团队", "delete_team": "删除团队",
        "restore_team": "恢复团队", "edit_daily_record": "修改日报", "delete_daily_record": "删除日报",
        "schedule_settlement_cycle_rule": "新增周期规则",
        "update_settlement_cycle_rule": "修改周期规则",
        "delete_settlement_cycle_rule": "删除周期规则",
        "lock_settlement_cycle_rule": "锁定周期规则",
    }
    TARGET_OPTIONS = {
        "team": "团队", "daily_record": "日报", "account_manager": "客户经理",
        "cycle_target": "周期目标", "settlement_cycle_rule": "结算周期规则",
    }

    def __init__(self, admin_action_log_service, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.admin_action_log_service = admin_action_log_service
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
        self.action_combo = QComboBox(filter_card)
        self.action_combo.addItem("全部", "")
        for code, label in self.ACTION_OPTIONS.items():
            self.action_combo.addItem(label, code)
        self.target_combo = QComboBox(filter_card)
        self.target_combo.addItem("全部", "")
        for code, label in self.TARGET_OPTIONS.items():
            self.target_combo.addItem(label, code)
        self.operator_edit = QLineEdit(filter_card)
        self.operator_edit.setPlaceholderText("如：admin")
        self.query_btn = QPushButton("查询", filter_card)
        self.query_btn.setProperty("buttonRole", "primary")
        self.reset_btn = QPushButton("重置", filter_card)
        self.reset_btn.setProperty("buttonRole", "secondary")
        for row, fields in enumerate((
            (("开始日期", self.start_date), ("结束日期", self.end_date), ("操作人", self.operator_edit)),
            (("动作类型", self.action_combo), ("目标类型", self.target_combo)),
        )):
            for col, (label, control) in enumerate(fields):
                filters.addWidget(QLabel(label, filter_card), row, col * 2)
                filters.addWidget(control, row, col * 2 + 1)
        filters.addWidget(self.query_btn, 0, 6)
        filters.addWidget(self.reset_btn, 1, 6)
        filters.setColumnStretch(1, 1)
        filters.setColumnStretch(3, 1)
        filter_card.content_layout.addLayout(filters)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            [
                "编号",
                "操作时间",
                "操作人",
                "动作类型",
                "目标类型",
                "目标ID",
                "备注",
                "操作前快照",
                "操作后快照",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.empty_overlay = EmptyStateOverlay(self.table, "当前条件下无管理员操作记录")
        self.table.setToolTip("双击记录，查看操作前后快照")
        self.table.cellDoubleClicked.connect(self.open_snapshot)

        root.addWidget(filter_card)
        root.addWidget(self.table, 1)

        self.query_btn.clicked.connect(self.on_query)
        self.reset_btn.clicked.connect(self.on_reset)
        self._fit_table_columns()

    def _fit_table_columns(self) -> None:
        fit_table_columns(self.table, min_width=88, max_width=240, padding=28, fixed_widths={7: 190, 8: 190})

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.start_date, self.end_date):
            configure_date_edit(edit, factor)
        self._fit_table_columns()

    def on_query(self) -> None:
        rows = self.admin_action_log_service.list_logs(
            start_date=self.start_date.date().toString("yyyy-MM-dd"),
            end_date=self.end_date.date().toString("yyyy-MM-dd"),
            action_type=self.action_combo.currentData(),
            target_type=self.target_combo.currentData(),
            operator=self.operator_edit.text().strip(),
        )
        with batch_table_update(self.table):
            self._fill_rows(rows)

    def _fill_rows(self, rows) -> None:
        self.table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            values = [
                str(row.get("id", "")),
                str(row.get("action_time", "")),
                str(row.get("operator", "")),
                self.ACTION_OPTIONS.get(row.get("action_type"), row.get("action_type", "")),
                self.TARGET_OPTIONS.get(row.get("target_type"), row.get("target_type", "")),
                str(row.get("target_id", "")),
                str(row.get("note", "")),
                row.get("before_snapshot") or "",
                row.get("after_snapshot") or "",
            ]
            for col_idx, value in enumerate(values):
                self.table.setItem(row_idx, col_idx, QTableWidgetItem(value))
        self._fit_table_columns()

    @staticmethod
    def _format_snapshot(raw: str) -> str:
        if not raw.strip():
            return "无快照"
        try:
            parsed = json.loads(raw)
        except (ValueError, RecursionError):
            return raw
        return json.dumps(parsed, ensure_ascii=False, indent=2)

    def open_snapshot(self, row: int, _column: int) -> None:
        if not 0 <= row < self.table.rowCount():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("操作快照对比 · 记录 " + self.table.item(row, 0).text())
        dialog.resize(760, 420)
        layout = QVBoxLayout(dialog)
        pair = QHBoxLayout()
        for col, title in ((7, "操作前"), (8, "操作后")):
            group = QGroupBox(title)
            edit = QTextEdit()
            edit.setReadOnly(True)
            edit.setPlainText(self._format_snapshot(self.table.item(row, col).text()))
            QVBoxLayout(group).addWidget(edit)
            pair.addWidget(group, 1)
        layout.addLayout(pair, 1)
        close = QPushButton("关闭")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog_exec(dialog)
        dialog.deleteLater()

    def on_reset(self) -> None:
        self.start_date.setDate(QDate.currentDate().addMonths(-1))
        self.end_date.setDate(QDate.currentDate())
        self.action_combo.setCurrentText("全部")
        self.target_combo.setCurrentText("全部")
        self.operator_edit.clear()
        self.on_query()
