from __future__ import annotations

from collections import Counter

from app.ui.primitives import CardFrame, ToggleGroup
from app.ui.theme import (
    SEMANTIC_DANGER_BG, SEMANTIC_DANGER_FG, SEMANTIC_INFO_BG,
    SEMANTIC_INFO_FG, SEMANTIC_SUCCESS_BG, SEMANTIC_SUCCESS_FG,
)
from app.ui.ui_helpers import batch_table_update, configure_date_edit, fit_table_columns
from app.ui.widgets.empty_state import EmptyStateOverlay
from app.ui.widgets.toast import show_window_toast
from app.utils.qt_compat import (
    QAbstractItemView,
    QColor,
    QDate,
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    Qt,
    QVBoxLayout,
    QWidget,
)


class MissingCheckTab(QWidget):
    def __init__(self, import_service, settings_service, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.import_service = import_service
        self.settings_service = settings_service
        self.settlement_cycle_service = import_service.settlement_cycle_service
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(10)

        filter_card = CardFrame("导入缺失检查", margins=(14, 10, 14, 10), spacing=8, parent=self)

        row_top = QHBoxLayout()
        row_top.setContentsMargins(0, 0, 0, 0)
        row_top.setSpacing(10)

        mode_lbl = QLabel("模式", filter_card)
        mode_lbl.setObjectName("summaryTitle")
        self.mode_combo = ToggleGroup(["周报", "月报", "自定义"], filter_card)

        self.base_date_label = QLabel("基准日期", filter_card)
        self.base_date_label.setObjectName("summaryTitle")
        self.base_date = configure_date_edit(QDateEdit(filter_card))
        self.base_date.setDate(QDate.currentDate())

        self.custom_start_label = QLabel("自定义开始", filter_card)
        self.custom_start_label.setObjectName("summaryTitle")
        self.custom_start = configure_date_edit(QDateEdit(filter_card))
        self.custom_start.setDate(QDate.currentDate())

        self.custom_end_label = QLabel("自定义结束", filter_card)
        self.custom_end_label.setObjectName("summaryTitle")
        self.custom_end = configure_date_edit(QDateEdit(filter_card))
        self.custom_end.setDate(QDate.currentDate())

        self.query_btn = QPushButton("检查", filter_card)
        self.save_btn = QPushButton("保存基线经理", filter_card)
        self.reset_btn = QPushButton("重置", filter_card)
        self.query_btn.setProperty("buttonRole", "primary")
        self.save_btn.setProperty("buttonRole", "secondary")
        self.reset_btn.setProperty("buttonRole", "secondary")

        row_top.addWidget(mode_lbl)
        row_top.addWidget(self.mode_combo)
        row_top.addSpacing(4)
        row_top.addWidget(self.base_date_label)
        row_top.addWidget(self.base_date)
        row_top.addWidget(self.custom_start_label)
        row_top.addWidget(self.custom_start)
        row_top.addWidget(self.custom_end_label)
        row_top.addWidget(self.custom_end)
        row_top.addStretch(1)
        row_top.addWidget(self.reset_btn)
        row_top.addWidget(self.save_btn)
        row_top.addWidget(self.query_btn)

        row_expected = QHBoxLayout()
        row_expected.setContentsMargins(0, 0, 0, 0)
        row_expected.setSpacing(10)
        expected_lbl = QLabel("基线经理名单", filter_card)
        expected_lbl.setObjectName("summaryTitle")
        self.expected_edit = QLineEdit(filter_card)
        self.expected_edit.setPlaceholderText("可选：逗号分隔，例如 张三,李四")
        self.expected_edit.setText(self.settings_service.get("expected_managers", ""))
        row_expected.addWidget(expected_lbl)
        row_expected.addWidget(self.expected_edit, 1)

        filter_card.content_layout.addLayout(row_top)
        filter_card.content_layout.addLayout(row_expected)

        badge_row = QHBoxLayout()
        badge_row.setContentsMargins(2, 2, 2, 2)
        badge_row.setSpacing(8)
        self.status_badges = {}
        for status, role in (("已收到", "success"), ("未收到", "danger"), ("额外收到", "info")):
            badge = QLabel(f"{status}：0")
            badge.setProperty("pillRole", role)
            self.status_badges[status] = badge
            badge_row.addWidget(badge)
        badge_row.addStretch()
        self.summary_label = QLabel()
        self.summary_label.hide()
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "区域",
            "团队",
            "客户经理",
            "状态",
            "收到记录数",
            "收到起始日期",
            "收到结束日期",
            "备注",
        ])
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.empty_state = EmptyStateOverlay(
            self.table, "暂无缺失检查结果", "选择日期范围和基线经理后，点击「检查」。",
        )

        root.addWidget(filter_card)
        root.addLayout(badge_row)
        root.addWidget(self.summary_label)
        root.addWidget(self.table, 1)

        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        self.query_btn.clicked.connect(self.on_query)
        self.save_btn.clicked.connect(self.on_save_expected)
        self.reset_btn.clicked.connect(self.on_reset)
        self.on_mode_changed(self.mode_combo.currentText())
        self._fit_table_columns()

    def _fit_table_columns(self) -> None:
        fit_table_columns(self.table, min_width=92, max_width=260, padding=28)

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.base_date, self.custom_start, self.custom_end):
            configure_date_edit(edit, factor)
        self._fit_table_columns()

    def on_mode_changed(self, mode: str) -> None:
        is_custom = mode == "自定义"
        self.base_date_label.setVisible(not is_custom)
        self.base_date.setVisible(not is_custom)
        for widget in (self.custom_start_label, self.custom_start, self.custom_end_label, self.custom_end):
            widget.setVisible(is_custom)

    def _resolve(self) -> tuple[str, str] | None:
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
        except Exception:
            return None

    def _expected(self) -> list[str]:
        raw = self.expected_edit.text().strip()
        if not raw:
            return []
        return [x.strip() for x in raw.replace("，", ",").split(",") if x.strip()]

    def on_save_expected(self) -> None:
        self.settings_service.set("expected_managers", self.expected_edit.text().strip())
        show_window_toast(self, "基线经理名单已保存", "success")

    def on_query(self) -> None:
        resolved = self._resolve()
        if not resolved:
            self.table.setRowCount(0)
            self._set_counts({})
            self.summary_label.setText("日期范围无效")
            self.summary_label.show()
            return

        self.summary_label.hide()
        start_date, end_date = resolved
        rows = self.import_service.check_missing_reports(start_date, end_date, self._expected())
        colors = {
            "已收到": (SEMANTIC_SUCCESS_BG, SEMANTIC_SUCCESS_FG),
            "未收到": (SEMANTIC_DANGER_BG, SEMANTIC_DANGER_FG),
            "额外收到": (SEMANTIC_INFO_BG, SEMANTIC_INFO_FG),
        }
        with batch_table_update(self.table):
            self.table.setRowCount(len(rows))
            for row_idx, row in enumerate(rows):
                status = row.get("status", "")
                values = [
                    row.get("region", ""), row.get("team", ""),
                    row.get("account_manager_name", "") or row.get("manager_name", ""),
                    status, str(row.get("received_record_count", 0)),
                    row.get("received_start_date", ""), row.get("received_end_date", ""), row.get("note", ""),
                ]
                for col_idx, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    item.setTextAlignment(Qt.AlignCenter)
                    if col_idx == 3 and status in colors:
                        bg, fg = colors[status]
                        item.setBackground(QColor(bg))
                        item.setForeground(QColor(fg))
                    self.table.setItem(row_idx, col_idx, item)
            self._fit_table_columns()
        self._set_counts(Counter(row.get("status", "") for row in rows))

    def _set_counts(self, counts) -> None:
        for status, badge in self.status_badges.items():
            badge.setText(f"{status}：{counts.get(status, 0)}")

    def on_reset(self) -> None:
        self.mode_combo.setCurrentText("周报")
        self.base_date.setDate(QDate.currentDate())
        self.custom_start.setDate(QDate.currentDate())
        self.custom_end.setDate(QDate.currentDate())
        self.expected_edit.setText(self.settings_service.get("expected_managers", ""))
        self.table.setRowCount(0)
        self._fit_table_columns()
        self._set_counts({})
        self.summary_label.hide()
