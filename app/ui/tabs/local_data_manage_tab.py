from __future__ import annotations

from app.utils.qt_compat import QDate, Qt, Signal, dialog_exec
from app.utils.qt_compat import (
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui.primitives import CardFrame
from app.ui.ui_helpers import batch_table_update, configure_date_edit, fit_table_columns
from app.ui.widgets.team_popover import TeamPopoverSelector
from app.ui.widgets.toast import show_window_toast
from app.utils.validators import (
    validate_non_negative_decimal_input,
    validate_non_negative_int_input,
)


class DailyRecordEditDialog(QDialog):
    INT_FIELDS = [
        ("intention_daily", "当日意向"),
        ("wechat_count_daily", "当日微信量"),
        ("visit_count_daily", "当日上门量"),
        ("invalid_visit_count_daily", "当日无效上门"),
        ("signing_count_daily", "当日签约量"),
        ("quality_visit_count_daily", "当日优质上门"),
        ("approval_customer_count_daily", "当日批复客户数"),
        ("repayment_customer_count_daily", "当日回款客户数"),
        ("debt_case_submit_count_daily", "当日债重进件数"),
        ("debt_case_repayment_count_daily", "当日债重回款件数"),
        ("large_order_repayment_count_daily", "当日大单回款笔数"),
        ("four_star_customer_count_daily", "当日四星客户数"),
        ("five_star_customer_count_daily", "当日五星客户数"),
    ]
    DECIMAL_FIELDS = [
        ("repayment_amount_daily", "当日回款金额"),
        ("loan_amount_daily", "当日放款金额"),
        ("debt_case_repayment_amount_daily", "当日债重回款金额"),
        ("large_order_repayment_amount_daily", "当日大单回款金额"),
    ]

    def __init__(self, record: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.record = record
        self._inputs: dict[str, QLineEdit] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        self.setWindowTitle("编辑日报记录")
        root = QVBoxLayout(self)

        info = QLabel(
            f"记录编号 {self.record.get('id', '')}　日期 {self.record.get('record_date', '')}　"
            f"团队 {self.record.get('team_name_snapshot', '')}　客户经理 {self.record.get('account_manager_name_snapshot', '')}"
        )
        info.setWordWrap(True)
        root.addWidget(info)

        form = QFormLayout()

        source_type_text = QLineEdit(str(self.record.get("source_type", "") or ""))
        source_type_text.setReadOnly(True)
        form.addRow("数据来源", source_type_text)

        source_file_text = QLineEdit(str(self.record.get("source_file", "") or ""))
        source_file_text.setReadOnly(True)
        form.addRow("来源文件", source_file_text)

        self.remark_edit = QLineEdit(str(self.record.get("remark", "") or ""))
        form.addRow("备注", self.remark_edit)

        for key, label in self.DECIMAL_FIELDS:
            edit = QLineEdit(str(float(self.record.get(key, 0) or 0)))
            self._inputs[key] = edit
            form.addRow(label, edit)
        for key, label in self.INT_FIELDS:
            edit = QLineEdit(str(int(self.record.get(key, 0) or 0)))
            self._inputs[key] = edit
            form.addRow(label, edit)

        root.addLayout(form)

        actions = QHBoxLayout()
        self.cancel_btn = QPushButton("取消")
        self.save_btn = QPushButton("保存")
        self.save_btn.setProperty("buttonRole", "primary")
        self.cancel_btn.setProperty("buttonRole", "secondary")
        actions.addStretch()
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.save_btn)
        root.addLayout(actions)

        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn.clicked.connect(self.on_save)
        self.validated_updates: dict = {}

    def on_save(self) -> None:
        ok, message, updates = self.collect_updates()
        if not ok:
            QMessageBox.warning(self, "校验失败", message)
            return
        self.validated_updates = updates
        self.accept()

    def collect_updates(self) -> tuple[bool, str, dict]:
        updates: dict = {"remark": self.remark_edit.text().strip()}

        for key, label in self.DECIMAL_FIELDS:
            ok, value, err = validate_non_negative_decimal_input(self._inputs[key].text().strip())
            if not ok:
                return False, f"{label}无效：{err}", {}
            updates[key] = value
        for key, label in self.INT_FIELDS:
            ok, value, err = validate_non_negative_int_input(self._inputs[key].text().strip())
            if not ok:
                return False, f"{label}无效：{err}", {}
            updates[key] = value

        if int(updates.get("invalid_visit_count_daily", 0)) > int(updates.get("visit_count_daily", 0)):
            return False, "无效上门不能大于上门量", {}
        if int(updates.get("quality_visit_count_daily", 0)) > int(updates.get("visit_count_daily", 0)):
            return False, "优质上门不能大于上门量", {}
        return True, "ok", updates


class LocalDataManageTab(QWidget):
    records_changed = Signal()

    SOURCE_OPTIONS = ["全部", "local", "local_submit", "imported", "legacy_migration"]

    def __init__(self, admin_data_service, operator_getter=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.admin_data_service = admin_data_service
        self.operator_getter = operator_getter
        self._rows: list[dict] = []
        self._build_ui()
        self.reload_team_filters()
        self.on_query()

    def _operator(self) -> str:
        if callable(self.operator_getter):
            text = str(self.operator_getter() or "").strip()
            if text:
                return text
        return "admin"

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
        self.team_selector = TeamPopoverSelector(filter_card)
        self.team_list = self.team_selector.list_widget
        self.check_all_btn = self.team_selector.all_btn
        self.uncheck_all_btn = self.team_selector.clear_btn

        self.manager_combo = QComboBox(filter_card)
        self.manager_combo.setMinimumWidth(118)
        self.source_combo = QComboBox(filter_card)
        self.source_combo.addItems(self.SOURCE_OPTIONS)
        self.source_combo.setMinimumWidth(118)
        self.source_file_edit = QLineEdit(filter_card)
        self.source_file_edit.setPlaceholderText("包含关键字")

        self.query_btn = QPushButton("查询", filter_card)
        self.reset_btn = QPushButton("重置", filter_card)
        self.query_btn.setProperty("buttonRole", "primary")
        self.reset_btn.setProperty("buttonRole", "secondary")

        filters.addWidget(QLabel("开始日期", filter_card), 0, 0)
        filters.addWidget(self.start_date, 0, 1)
        filters.addWidget(QLabel("结束日期", filter_card), 0, 2)
        filters.addWidget(self.end_date, 0, 3)
        filters.addWidget(QLabel("团队", filter_card), 0, 4)
        filters.addWidget(self.team_selector, 0, 5)
        filters.addWidget(QLabel("客户经理", filter_card), 0, 6)
        filters.addWidget(self.manager_combo, 0, 7)

        filters.addWidget(QLabel("数据来源", filter_card), 1, 0)
        filters.addWidget(self.source_combo, 1, 1)
        filters.addWidget(QLabel("来源文件", filter_card), 1, 2)
        filters.addWidget(self.source_file_edit, 1, 3, 1, 3)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        btn_row.addWidget(self.reset_btn)
        btn_row.addWidget(self.query_btn)
        filters.addLayout(btn_row, 1, 6, 1, 2)

        filters.setColumnStretch(3, 1)
        filters.setColumnStretch(5, 1)
        filter_card.content_layout.addLayout(filters)
        root.addWidget(filter_card)

        actions = QHBoxLayout()
        actions.setContentsMargins(2, 0, 2, 0)
        actions.setSpacing(8)
        self.edit_btn = QPushButton("编辑选中记录")
        self.delete_btn = QPushButton("删除选中记录")
        self.edit_btn.setProperty("buttonRole", "secondary")
        self.delete_btn.setProperty("buttonRole", "danger")
        actions.addWidget(self.edit_btn)
        actions.addWidget(self.delete_btn)
        actions.addStretch()
        root.addLayout(actions)

        self.table = QTableWidget(0, 18)
        self.table.setHorizontalHeaderLabels(
            [
                "记录编号",
                "日期",
                "区域",
                "团队",
                "团队经理",
                "客户经理",
                "数据来源",
                "来源文件",
                "当日回款金额",
                "当日放款金额",
                "当日意向",
                "当日上门量",
                "当日签约量",
                "当日优质上门",
                "当日债重进件数",
                "版本",
                "更新时间",
                "备注",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideMiddle)
        root.addWidget(self.table, 1)

        self.query_btn.clicked.connect(self.on_query)
        self.reset_btn.clicked.connect(self.on_reset)
        self.team_selector.selection_changed.connect(self.reload_manager_options)
        self.edit_btn.clicked.connect(self.on_edit_selected)
        self.delete_btn.clicked.connect(self.on_delete_selected)
        self._fit_table_columns()

    def _fit_table_columns(self) -> None:
        fit_table_columns(
            self.table,
            min_width=86,
            max_width=240,
            padding=28,
            fixed_widths={7: 220},
        )

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.start_date, self.end_date):
            configure_date_edit(edit, factor)
        self._fit_table_columns()

    def _selected_team_ids(self) -> list[int]:
        return self.team_selector.checked_ids()

    def _set_all_team_checked(self, checked: bool) -> None:
        self.team_selector.set_all_checked(checked)

    def reload_team_filters(self, reset: bool = False) -> None:
        teams = self.admin_data_service.list_team_options()
        checked = self._selected_team_ids()
        select_all = reset or len(checked) == self.team_list.count()
        blocked = self.team_selector.blockSignals(True)
        try:
            self.team_selector.set_teams(teams, checked_ids=None if select_all else checked)
        finally:
            self.team_selector.blockSignals(blocked)
        self.reload_manager_options()

    def reload_manager_options(self) -> None:
        team_ids = self._selected_team_ids()
        if not team_ids:
            self._rows = []
            with batch_table_update(self.table):
                self.table.setRowCount(0)
        managers = self.admin_data_service.list_account_manager_options(team_ids=team_ids)
        current = int(self.manager_combo.currentData() or 0)
        self.manager_combo.blockSignals(True)
        self.manager_combo.clear()
        self.manager_combo.addItem("全部", 0)
        for item in managers:
            suffix = "" if int(item.get("is_active", 1)) == 1 else " [已归档]"
            label = f"{item.get('name', '')}{suffix}"
            self.manager_combo.addItem(label, int(item.get("id", 0) or 0))
        target = 0
        for idx in range(self.manager_combo.count()):
            if int(self.manager_combo.itemData(idx) or 0) == current:
                target = idx
                break
        self.manager_combo.setCurrentIndex(target)
        self.manager_combo.blockSignals(False)

    def on_query(self) -> None:
        team_ids = self._selected_team_ids()
        manager_id = int(self.manager_combo.currentData() or 0)
        source_type = self.source_combo.currentText()
        rows = self.admin_data_service.list_daily_records(
            start_date=self.start_date.date().toString("yyyy-MM-dd"),
            end_date=self.end_date.date().toString("yyyy-MM-dd"),
            team_ids=team_ids,
            account_manager_id=manager_id if manager_id > 0 else None,
            source_type=source_type,
            source_file_keyword=self.source_file_edit.text().strip(),
        )
        self._rows = rows
        with batch_table_update(self.table):
            self.table.clearSelection()
            self.table.setRowCount(len(rows))
            for row_idx, row in enumerate(rows):
                values = [
                    str(row.get("id", "")),
                    str(row.get("record_date", "")),
                    str(row.get("region", "")),
                    str(row.get("team_name_snapshot", "")),
                    str(row.get("team_manager_name_snapshot", "")),
                    str(row.get("account_manager_name_snapshot", "")),
                    str(row.get("source_type", "")),
                    str(row.get("source_file", "")),
                    f"{float(row.get('repayment_amount_daily', 0) or 0):.2f}",
                    f"{float(row.get('loan_amount_daily', 0) or 0):.2f}",
                    str(int(row.get("intention_daily", 0) or 0)),
                    str(int(row.get("visit_count_daily", 0) or 0)),
                    str(int(row.get("signing_count_daily", 0) or 0)),
                    str(int(row.get("quality_visit_count_daily", 0) or 0)),
                    str(int(row.get("debt_case_submit_count_daily", 0) or 0)),
                    str(int(row.get("version", 0) or 0)),
                    str(row.get("updated_at", "")),
                    str(row.get("remark", "")),
                ]
                for col_idx, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    if col_idx in (7, 17):
                        item.setToolTip(value)
                    if col_idx != 7:
                        item.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(row_idx, col_idx, item)
            self._fit_table_columns()

    def _selected_row_ids(self) -> list[int]:
        ids: list[int] = []
        for idx in self.table.selectionModel().selectedRows():
            row = idx.row()
            item = self.table.item(row, 0)
            if item is not None:
                ids.append(int(item.text() or 0))
        return [x for x in ids if x > 0]

    def on_edit_selected(self) -> None:
        ids = self._selected_row_ids()
        if len(ids) != 1:
            QMessageBox.warning(self, "提示", "请仅选择一条记录进行编辑")
            return
        row_id = ids[0]
        record = self.admin_data_service.get_daily_record(row_id)
        if record is None:
            QMessageBox.warning(self, "提示", "记录不存在")
            return

        dialog = DailyRecordEditDialog(record, self)
        if dialog_exec(dialog) != QDialog.Accepted:
            return

        updates = dialog.validated_updates
        if not updates:
            ok, message, updates = dialog.collect_updates()
            if not ok:
                QMessageBox.warning(self, "校验失败", message)
                return

        ok, message, _after = self.admin_data_service.update_daily_record(
            row_id=row_id,
            updates=updates,
            operator=self._operator(),
        )
        if not ok:
            QMessageBox.warning(self, "保存失败", message)
            return

        show_window_toast(self, message, "success")
        self.on_query()
        self.records_changed.emit()

    def on_delete_selected(self) -> None:
        ids = self._selected_row_ids()
        if not ids:
            QMessageBox.warning(self, "提示", "请先选择要删除的记录")
            return

        answer = QMessageBox.question(
            self,
            "二次确认",
            f"确定删除 {len(ids)} 条选中记录？删除后不可恢复。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        success, failed = self.admin_data_service.delete_daily_records(ids, operator=self._operator())
        show_window_toast(self, f"删除完成：成功 {success}，失败 {failed}", "warning" if failed else "success")
        self.on_query()
        self.records_changed.emit()

    def on_reset(self) -> None:
        self.start_date.setDate(QDate.currentDate().addMonths(-1))
        self.end_date.setDate(QDate.currentDate())
        self.source_combo.setCurrentText("全部")
        self.source_file_edit.clear()
        self.team_selector.search.clear()
        self.reload_team_filters(reset=True)
        self.on_query()
