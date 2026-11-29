from __future__ import annotations

from typing import Any

from app.ui.motion import animate_number_label
from app.ui.primitives import CardFrame, Separator
from app.ui.tabs.entry_navigation_helper import EntryNavigationHelper
from app.ui.theme import BG_SUBTLE
from app.ui.ui_helpers import batch_table_update
from app.ui.widgets.toast import ToastManager, show_window_toast
from app.utils.date_utils import today_str
from app.utils.format_utils import format_int_display, format_money_display
from app.utils.qt_compat import (
    QBrush,
    QColor,
    QComboBox,
    QDialog,
    QHeaderView,
    QHBoxLayout,
    QKeySequence,
    QLabel,
    QMessageBox,
    QPushButton,
    QShortcut,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    Qt,
    Signal,
    dialog_exec,
)
from app.utils.validators import (
    validate_non_negative_decimal_input,
    validate_non_negative_int_input,
)


class WeeklyTargetDialog(QDialog):
    targets_saved = Signal()

    COL_MANAGER = 0
    COL_VISIT = 1
    COL_QUALITY_VISIT = 2
    COL_REPAYMENT = 3

    def __init__(
        self,
        weekly_target_service,
        team_id: int,
        settlement_cycle_code: str,
        settlement_cycle_rule_key: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.weekly_target_service = weekly_target_service
        self.team_id = int(team_id or 0)
        self.settlement_cycle_code = str(settlement_cycle_code or "").strip()
        self.settlement_cycle_rule_key = str(settlement_cycle_rule_key or "").strip()
        self.weeks: list[dict[str, Any]] = []
        self.rows: list[dict[str, Any]] = []
        self.current_week_index = 1
        self.was_saved = False
        self._loading = False
        self._dirty = False
        self._saved_values = ()

        self._build_ui()
        self.toast_manager = ToastManager(self)
        self.reload_data()

    def _build_ui(self) -> None:
        self.setWindowTitle("周期目标设置")
        self.setModal(True)
        self.resize(780, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Compact 2-row summary header card (no tall 4-row Qt4 QGroupBox)
        self.info_group = CardFrame(margins=(14, 10, 14, 10), spacing=6, parent=self)
        row1 = QHBoxLayout()
        row1.setSpacing(12)
        self.team_label = QLabel("-")
        self.team_label.setObjectName("cardTitle")
        self.manager_label = QLabel("-")
        self.manager_label.setObjectName("summaryTitle")
        self.cycle_label = QLabel("-")
        self.cycle_label.setProperty("pillRole", "primary")
        self.range_label = QLabel("-")
        self.range_label.setObjectName("summaryTitle")
        self.week_count_label = QLabel("-")
        self.week_count_label.setProperty("pillRole", "neutral")

        row1.addWidget(self.team_label)
        row1.addWidget(self.manager_label)
        row1.addStretch(1)
        row1.addWidget(self.cycle_label)
        row1.addWidget(self.range_label)
        row1.addWidget(self.week_count_label)
        self.info_group.content_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.prev_week_btn = QPushButton("◀ 上一周")
        self.prev_week_btn.setProperty("buttonRole", "secondary")
        self.prev_week_btn.setProperty("buttonSize", "sm")
        self.week_combo = QComboBox()
        self.week_combo.setMinimumWidth(120)
        self.next_week_btn = QPushButton("下一周 ▶")
        self.next_week_btn.setProperty("buttonRole", "secondary")
        self.next_week_btn.setProperty("buttonSize", "sm")
        self.current_week_label = QLabel("-")
        self.current_week_label.setObjectName("currentWeekValue")
        self.current_week_range_label = QLabel("-")
        self.current_week_range_label.setObjectName("weekRangeHint")
        self.week_range_hint = self.current_week_range_label
        self.this_week_badge = QLabel("本周进行中")
        self.this_week_badge.setProperty("pillRole", "success")

        row2.addWidget(self.prev_week_btn)
        row2.addWidget(self.week_combo)
        row2.addWidget(self.next_week_btn)
        row2.addWidget(self.current_week_label)
        row2.addWidget(self.current_week_range_label, 1)
        row2.addWidget(self.this_week_badge)
        self.info_group.content_layout.addLayout(row2)
        self.week_switch_panel = self.info_group

        self.table = QTableWidget(0, 4)
        self.table.setObjectName("entryTable")
        self.table.setHorizontalHeaderLabels(["客户经理姓名", "本周上门目标", "本周优质目标", "本周回款目标"])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectItems)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.table.itemChanged.connect(self._on_item_changed)
        self.navigation_helper = EntryNavigationHelper(
            self.table, lambda _row, col: self.COL_VISIT <= col <= self.COL_REPAYMENT,
            self.table.rowCount, self,
        )
        self.table.setItemDelegate(self.navigation_helper.build_delegate())

        # Single-layer 3-column summary strip (NO Card-in-Card!)
        self.summary_group = CardFrame(margins=(14, 10, 14, 10), spacing=0, parent=self)
        summary_row = QHBoxLayout()
        summary_row.setContentsMargins(0, 0, 0, 0)
        summary_row.setSpacing(14)
        self.visit_total_label = QLabel("0")
        self.quality_visit_total_label = QLabel("0")
        self.repayment_total_label = QLabel("0.00")
        summary_row.addWidget(self._summary_metric("本周上门目标合计", self.visit_total_label), 1)
        summary_row.addWidget(Separator("vertical", self.summary_group))
        summary_row.addWidget(self._summary_metric("本周优质目标合计", self.quality_visit_total_label), 1)
        summary_row.addWidget(Separator("vertical", self.summary_group))
        summary_row.addWidget(self._summary_metric("本周回款目标合计", self.repayment_total_label, emphasis=True), 1)
        self.summary_group.content_layout.addLayout(summary_row)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(8)
        self.copy_prev_btn = QPushButton("复制上一周目标")
        self.copy_prev_btn.setProperty("buttonRole", "secondary")
        self.reset_btn = QPushButton("重置")
        self.reset_btn.setProperty("buttonRole", "secondary")
        self.close_btn = QPushButton("关闭")
        self.close_btn.setProperty("buttonRole", "secondary")
        self.save_btn = QPushButton("保存 (Ctrl+S)")
        self.save_btn.setProperty("buttonRole", "primary")

        action_row.addWidget(self.copy_prev_btn)
        action_row.addStretch()
        action_row.addWidget(self.reset_btn)
        action_row.addWidget(self.close_btn)
        action_row.addWidget(self.save_btn)

        root.addWidget(self.info_group)
        root.addWidget(self.table, 1)
        root.addWidget(self.summary_group)
        root.addLayout(action_row)

        self.prev_week_btn.clicked.connect(self.on_prev_week)
        self.next_week_btn.clicked.connect(self.on_next_week)
        self.week_combo.currentIndexChanged.connect(self.on_week_combo_changed)
        self.copy_prev_btn.clicked.connect(self.on_copy_previous_week)
        self.reset_btn.clicked.connect(self.on_reset)
        self.close_btn.clicked.connect(self.reject)
        self.save_btn.clicked.connect(self.on_save)
        self.save_shortcut = QShortcut(QKeySequence.Save, self)
        self.save_shortcut.activated.connect(self.on_save)

    @staticmethod
    def _summary_metric(title: str, value_label: QLabel, emphasis: bool = False) -> QWidget:
        cell = QWidget()
        cell.setObjectName("kpiCell")
        cell.setAttribute(Qt.WA_StyledBackground, True)
        if emphasis:
            cell.setProperty("kpiEmphasis", True)
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(8 if emphasis else 2, 0, 2, 0)
        layout.setSpacing(2)
        title_label = QLabel(title, cell)
        title_label.setObjectName("summaryTitle")
        value_label.setObjectName("summaryValue")
        font = value_label.font()
        font.setPointSizeF(12.5)
        font.setBold(True)
        value_label.setFont(font)
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        return cell

    def reload_data(self) -> None:
        self.navigation_helper.commit_active_editor()
        if self._dirty and not self._confirm_close():
            return
        self.weeks = self.weekly_target_service.get_cycle_weeks(
            self.settlement_cycle_code,
            self.settlement_cycle_rule_key,
        )
        self._populate_week_combo()
        self._load_current_week(self._default_week_index())

    def _default_week_index(self) -> int:
        if not self.weeks:
            return 1
        for week in self.weeks:
            if self._is_current_calendar_week(week):
                return int(week.get("week_index", 1) or 1)
        return int(self.weeks[0].get("week_index", 1) or 1)

    def _populate_week_combo(self) -> None:
        self.week_combo.blockSignals(True)
        self.week_combo.clear()
        for week in self.weeks:
            week_index = int(week.get("week_index", 0) or 0)
            title = f"第{week_index}周"
            if self._is_current_calendar_week(week):
                title += " · 本周"
            self.week_combo.addItem(title, week_index)
        self.week_combo.blockSignals(False)
        self._sync_week_combo()

    def _sync_week_combo(self) -> None:
        self.week_combo.blockSignals(True)
        for index in range(self.week_combo.count()):
            if int(self.week_combo.itemData(index) or 0) == self.current_week_index:
                self.week_combo.setCurrentIndex(index)
                break
        self.week_combo.blockSignals(False)

    def _current_week(self) -> dict[str, Any]:
        for week in self.weeks:
            if int(week.get("week_index", 0) or 0) == self.current_week_index:
                return week
        return {}

    @staticmethod
    def _is_current_calendar_week(week) -> bool:
        return str(week.get("week_start_date", "")) <= today_str() <= str(week.get("week_end_date", ""))

    def _load_current_week(self, week_index: int | None = None) -> bool:
        if not self.weeks:
            self.rows = []
            self.table.setRowCount(0)
            self._saved_values = ()
            self._dirty = False
            self._refresh_info({})
            self._refresh_summary()
            self._refresh_week_buttons()
            return True

        week_index = self.current_week_index if week_index is None else week_index
        try:
            data = self.weekly_target_service.get_week_targets_for_team(
                team_id=self.team_id,
                settlement_cycle_code=self.settlement_cycle_code,
                week_index=week_index,
                settlement_cycle_rule_key=self.settlement_cycle_rule_key,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "读取周目标失败", str(exc))
            return False
        self.current_week_index = week_index
        self._sync_week_combo()
        self._loading = True
        try:
            self.rows = list(data.get("rows", []))
            selected_week = data.get("selected_week") or self._current_week()
            self._refresh_info(data, selected_week)
            with batch_table_update(self.table):
                self._render_table()
                self._apply_table_columns()
            self._saved_values = self._input_values()
        finally:
            self._loading = False
        self._dirty = False
        self._refresh_summary()
        self._refresh_week_buttons()
        return True

    def _refresh_info(self, data: dict[str, Any], selected_week: dict[str, Any] | None = None) -> None:
        team = data.get("team") or {}
        selected_week = selected_week or {}
        team_name = str(team.get("team_name", "") or "-")
        mgr_name = str(team.get("team_manager_name", "") or "-")
        self.team_label.setText(team_name)
        self.manager_label.setText(f"团队经理：{mgr_name}")
        cycle_text = self.settlement_cycle_code or "-"
        if cycle_text != "-" and not cycle_text.endswith("期"):
            cycle_text = f"{cycle_text}期"
        self.cycle_label.setText(cycle_text)
        if self.weeks:
            self.range_label.setText(
                f"{self.weeks[0].get('week_start_date', '')} ~ {self.weeks[-1].get('week_end_date', '')}"
            )
        else:
            self.range_label.setText("-")
        self.week_count_label.setText(f"共 {len(self.weeks)} 周")
        self.current_week_label.setText(f"第{self.current_week_index}周" if selected_week else "-")
        week_range = f"{selected_week['week_start_date']} ~ {selected_week['week_end_date']}" if selected_week else "-"
        self.current_week_range_label.setText(week_range)
        self.this_week_badge.setVisible(self._is_current_calendar_week(selected_week))

    def _refresh_week_buttons(self) -> None:
        indexes = [int(week.get("week_index", 0) or 0) for week in self.weeks]
        self.prev_week_btn.setEnabled(bool(indexes) and self.current_week_index > min(indexes))
        self.next_week_btn.setEnabled(bool(indexes) and self.current_week_index < max(indexes))
        self.copy_prev_btn.setEnabled(bool(indexes) and self.current_week_index > min(indexes))
        self.save_btn.setEnabled(bool(indexes) and bool(self.rows))
        self.reset_btn.setEnabled(bool(indexes))

    def _render_table(self) -> None:
        readonly_bg = QBrush(QColor(BG_SUBTLE))
        self.table.setRowCount(len(self.rows))
        for row_idx, row in enumerate(self.rows):
            name_item = QTableWidgetItem(str(row.get("account_manager_name", "")))
            name_item.setTextAlignment(Qt.AlignCenter)
            name_item.setData(Qt.UserRole, int(row.get("account_manager_id", 0) or 0))
            name_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            name_item.setBackground(readonly_bg)
            self.table.setItem(row_idx, self.COL_MANAGER, name_item)

            values = [
                (self.COL_VISIT, self._format_int(row.get("visit_target"))),
                (self.COL_QUALITY_VISIT, self._format_int(row.get("quality_visit_target"))),
                (self.COL_REPAYMENT, self._format_amount(row.get("repayment_target"))),
            ]
            for col, text in values:
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row_idx, col, item)

    def _apply_table_columns(self) -> None:
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(self.COL_MANAGER, QHeaderView.Stretch)
        for col, width in (
            (self.COL_VISIT, 140),
            (self.COL_QUALITY_VISIT, 140),
            (self.COL_REPAYMENT, 180),
        ):
            header.setSectionResizeMode(col, QHeaderView.Interactive)
            header.resizeSection(col, width)
        self.table.verticalHeader().setDefaultSectionSize(30)

    @staticmethod
    def _format_int(value: Any) -> str:
        try:
            return str(int(value or 0))
        except (TypeError, ValueError):
            return "0"

    @staticmethod
    def _format_amount(value: Any) -> str:
        try:
            return f"{float(value or 0):.2f}"
        except (TypeError, ValueError):
            return "0.00"

    def _cell_text(self, row: int, col: int) -> str:
        item = self.table.item(row, col)
        return (item.text() if item is not None else "").strip()

    def _on_item_changed(self, *_args) -> None:
        if not self._loading:
            self._dirty = self._input_values() != self._saved_values
        self._refresh_summary()

    def _input_values(self):
        return tuple(
            tuple(self._cell_text(row, col) for col in range(self.COL_VISIT, self.COL_REPAYMENT + 1))
            for row in range(self.table.rowCount())
        )

    def _refresh_summary(self, *_args) -> None:
        visit_total = 0
        quality_total = 0
        repayment_total = 0.0
        for row in range(self.table.rowCount()):
            ok, value, _ = validate_non_negative_int_input(self._cell_text(row, self.COL_VISIT))
            visit_total += value if ok else 0
            ok, value, _ = validate_non_negative_int_input(self._cell_text(row, self.COL_QUALITY_VISIT))
            quality_total += value if ok else 0
            ok, value, _ = validate_non_negative_decimal_input(self._cell_text(row, self.COL_REPAYMENT))
            repayment_total += value if ok else 0.0

        animate_number_label(self.visit_total_label, visit_total, lambda value: format_int_display(value))
        animate_number_label(self.quality_visit_total_label, quality_total, lambda value: format_int_display(value))
        animate_number_label(self.repayment_total_label, repayment_total, lambda value: format_money_display(value))

    def _has_non_zero_values(self) -> bool:
        for row in range(self.table.rowCount()):
            ok, value, _ = validate_non_negative_int_input(self._cell_text(row, self.COL_VISIT))
            if ok and value != 0:
                return True
            ok, value, _ = validate_non_negative_int_input(self._cell_text(row, self.COL_QUALITY_VISIT))
            if ok and value != 0:
                return True
            ok, value, _ = validate_non_negative_decimal_input(self._cell_text(row, self.COL_REPAYMENT))
            if ok and value != 0:
                return True
        return False

    def _collect_rows(self) -> tuple[bool, str, list[dict[str, Any]]]:
        rows: list[dict[str, Any]] = []
        for row_idx in range(self.table.rowCount()):
            name_item = self.table.item(row_idx, self.COL_MANAGER)
            manager_id = int(name_item.data(Qt.UserRole) or 0) if name_item is not None else 0
            manager_name = name_item.text() if name_item is not None else ""

            ok, visit_target, err = validate_non_negative_int_input(self._cell_text(row_idx, self.COL_VISIT))
            if not ok:
                self.table.setCurrentCell(row_idx, self.COL_VISIT)
                return False, f"{manager_name} 本周上门目标无效：{err}", []

            ok, quality_visit_target, err = validate_non_negative_int_input(self._cell_text(row_idx, self.COL_QUALITY_VISIT))
            if not ok:
                self.table.setCurrentCell(row_idx, self.COL_QUALITY_VISIT)
                return False, f"{manager_name} 本周优质目标无效：{err}", []

            ok, repayment_target, err = validate_non_negative_decimal_input(self._cell_text(row_idx, self.COL_REPAYMENT))
            if not ok:
                self.table.setCurrentCell(row_idx, self.COL_REPAYMENT)
                return False, f"{manager_name} 本周回款目标无效：{err}", []

            rows.append(
                {
                    "account_manager_id": manager_id,
                    "visit_target": visit_target,
                    "quality_visit_target": quality_visit_target,
                    "repayment_target": repayment_target,
                }
            )
        return True, "ok", rows

    def _save_current_week(self, show_message: bool) -> bool:
        self.navigation_helper.commit_active_editor()
        if not self.rows:
            return False
        ok, message, rows = self._collect_rows()
        if not ok:
            QMessageBox.warning(self, "校验失败", message)
            return False

        try:
            result = self.weekly_target_service.save_week_targets_for_team(
                team_id=self.team_id,
                settlement_cycle_code=self.settlement_cycle_code,
                week_index=self.current_week_index,
                rows=rows,
                settlement_cycle_rule_key=self.settlement_cycle_rule_key,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(exc))
            return False

        self.was_saved = True
        self._dirty = False
        self._saved_values = self._input_values()
        self.targets_saved.emit()
        self._load_current_week()
        if show_message:
            show_window_toast(
                self, f"第{self.current_week_index}周目标已保存，共 {result.get('saved_count', 0)} 条。", "success",
            )
        return True

    def on_save(self) -> None:
        self._save_current_week(show_message=True)

    def _confirm_unsaved_switch(self) -> str:
        box = QMessageBox(self)
        box.setWindowTitle("未保存修改")
        box.setIcon(QMessageBox.Question)
        box.setText("当前周目标已修改但尚未保存，是否保存后再切换？")
        save_btn = box.addButton("保存并切换", QMessageBox.AcceptRole)
        discard_btn = box.addButton("放弃修改并切换", QMessageBox.DestructiveRole)
        cancel_btn = box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(save_btn)
        dialog_exec(box)
        clicked = box.clickedButton()
        if clicked == save_btn:
            return "save"
        if clicked == discard_btn:
            return "discard"
        if clicked == cancel_btn:
            return "cancel"
        return "cancel"

    def _request_week_switch(self, target_week_index: int) -> bool:
        target_week_index = int(target_week_index or 0)
        if target_week_index not in {week["week_index"] for week in self.weeks}:
            return False
        if target_week_index == self.current_week_index:
            return True

        self.navigation_helper.commit_active_editor()
        self._sync_week_combo()
        if self._dirty:
            action = self._confirm_unsaved_switch()
            if action == "save":
                if not self._save_current_week(show_message=True):
                    self._sync_week_combo()
                    return False
            elif action == "discard":
                pass
            else:
                self._sync_week_combo()
                return False

        return self._load_current_week(target_week_index)

    def on_prev_week(self) -> None:
        self._request_week_switch(self.current_week_index - 1)

    def on_next_week(self) -> None:
        self._request_week_switch(self.current_week_index + 1)

    def on_week_combo_changed(self, index: int) -> None:
        if self._loading or index < 0:
            return
        target_week_index = int(self.week_combo.itemData(index) or 0)
        if target_week_index <= 0:
            return
        self._request_week_switch(target_week_index)

    def on_copy_previous_week(self) -> None:
        self.navigation_helper.commit_active_editor()
        if self.current_week_index <= 1:
            QMessageBox.information(self, "提示", "第1周没有上一周目标可复制")
            return

        if self._dirty or self._has_non_zero_values():
            answer = QMessageBox.question(
                self,
                "确认覆盖",
                "当前周已有填写内容，复制上一周会覆盖当前表格数据。\n\n是否继续？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return

        previous_data = self.weekly_target_service.get_week_targets_for_team(
            team_id=self.team_id,
            settlement_cycle_code=self.settlement_cycle_code,
            week_index=self.current_week_index - 1,
            settlement_cycle_rule_key=self.settlement_cycle_rule_key,
        )
        previous_map = {
            int(row.get("account_manager_id", 0) or 0): row
            for row in previous_data.get("rows", [])
        }

        with batch_table_update(self.table):
            for row_idx in range(self.table.rowCount()):
                name_item = self.table.item(row_idx, self.COL_MANAGER)
                manager_id = int(name_item.data(Qt.UserRole) or 0) if name_item is not None else 0
                source = previous_map.get(manager_id, {})
                self.table.item(row_idx, self.COL_VISIT).setText(self._format_int(source.get("visit_target")))
                self.table.item(row_idx, self.COL_QUALITY_VISIT).setText(self._format_int(source.get("quality_visit_target")))
                self.table.item(row_idx, self.COL_REPAYMENT).setText(self._format_amount(source.get("repayment_target")))
        self._dirty = self._input_values() != self._saved_values
        self._refresh_summary()

    def on_reset(self) -> None:
        self.navigation_helper.commit_active_editor()
        if self._dirty:
            answer = QMessageBox.question(
                self,
                "确认重置",
                "将重新加载数据库中已保存的当前周目标，当前未保存修改会丢失。\n\n是否继续？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        self._load_current_week()

    def _confirm_close(self) -> bool:
        self.navigation_helper.commit_active_editor()
        if not self._dirty:
            return True
        answer = QMessageBox.question(
            self,
            "未保存修改",
            "当前周目标尚未保存，是否放弃修改？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        return answer == QMessageBox.Yes

    def reject(self) -> None:
        if self._confirm_close():
            super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._confirm_close():
            super().reject()
            event.accept()
        else:
            event.ignore()
