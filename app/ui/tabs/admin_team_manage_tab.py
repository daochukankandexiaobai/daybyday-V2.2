from __future__ import annotations

from app.utils.qt_compat import QDate, Qt, Signal, dialog_exec
from app.utils.qt_compat import (
    QComboBox,
    QDateEdit,
    QFormLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui.primitives import CardFrame
from app.ui.ui_helpers import configure_date_edit, create_readonly_target_item
from app.ui.weekly_target_dialog import WeeklyTargetDialog
from app.utils.date_utils import settlement_cycle_for_date


class AdminTeamManageTab(QWidget):
    team_changed = Signal()
    targets_saved = Signal()

    STATUS_ALL = "全部"
    STATUS_ACTIVE = "启用中"
    STATUS_INACTIVE = "已归档"

    def __init__(
        self,
        admin_team_service,
        team_service,
        operator_getter=None,
        settlement_cycle_service=None,
        weekly_target_service=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.admin_team_service = admin_team_service
        self.team_service = team_service
        self.operator_getter = operator_getter
        self.settlement_cycle_service = settlement_cycle_service
        self.weekly_target_service = weekly_target_service
        self.current_team_id: int | None = None
        self.current_team_active = True
        self.teams: list[dict] = []
        self._build_ui()
        self.reload_teams()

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

        toolbar_card = CardFrame(margins=(12, 8, 12, 8), spacing=0, parent=self)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        top.addWidget(QLabel("状态", toolbar_card))
        self.status_combo = QComboBox(toolbar_card)
        self.status_combo.addItems([self.STATUS_ALL, self.STATUS_ACTIVE, self.STATUS_INACTIVE])
        top.addWidget(self.status_combo)

        top.addWidget(QLabel("团队", toolbar_card))
        self.team_picker = QComboBox(toolbar_card)
        top.addWidget(self.team_picker, 1)

        self.new_btn = QPushButton("新建团队", toolbar_card)
        self.new_btn.setProperty("buttonRole", "secondary")
        self.reload_btn = QPushButton("刷新", toolbar_card)
        self.reload_btn.setProperty("buttonRole", "secondary")
        self.archive_delete_btn = QPushButton("归档团队", toolbar_card)
        self.archive_delete_btn.setProperty("buttonRole", "danger")
        self.restore_btn = QPushButton("恢复", toolbar_card)
        self.restore_btn.setProperty("buttonRole", "secondary")
        top.addWidget(self.new_btn)
        top.addWidget(self.reload_btn)
        top.addWidget(self.archive_delete_btn)
        top.addWidget(self.restore_btn)
        toolbar_card.content_layout.addLayout(top)
        root.addWidget(toolbar_card)

        base_group = CardFrame("团队基础信息", margins=(12, 10, 12, 10), spacing=6, show_divider=True, parent=self)
        base_form = QFormLayout()
        base_form.setContentsMargins(0, 2, 0, 0)
        base_form.setHorizontalSpacing(14)
        base_form.setVerticalSpacing(6)
        self.region_edit = QLineEdit(base_group)
        self.team_name_edit = QLineEdit(base_group)
        self.team_manager_edit = QLineEdit(base_group)
        self.base_date = configure_date_edit(QDateEdit(base_group))
        self.base_date.setDate(QDate.currentDate())
        self.cycle_code_label = QLabel("-", base_group)
        self.cycle_code_label.setProperty("pillRole", "neutral")
        self.cycle_code_label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.current_state_label = QLabel("-", base_group)
        self.current_state_label.setProperty("pillRole", "info")
        self.current_state_label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.dependency_label = QLabel("", base_group)
        self.dependency_label.setObjectName("hintText")
        self.dependency_label.setWordWrap(True)

        base_form.addRow("区域", self.region_edit)
        base_form.addRow("团队名称", self.team_name_edit)
        base_form.addRow("团队经理", self.team_manager_edit)
        base_form.addRow("周期基准日期", self.base_date)
        base_form.addRow("结算周期", self.cycle_code_label)
        base_form.addRow("当前状态", self.current_state_label)
        base_form.addRow("关联数据", self.dependency_label)
        base_group.content_layout.addLayout(base_form)
        root.addWidget(base_group)

        member_group = CardFrame("客户经理与结算周期目标", "由周期目标设置按周自动汇总", margins=(12, 10, 12, 10), spacing=8, parent=self)
        self.add_member_btn = QPushButton("新增成员", member_group)
        self.add_member_btn.setProperty("buttonRole", "secondary")
        self.remove_member_btn = QPushButton("删除成员", member_group)
        self.remove_member_btn.setProperty("buttonRole", "danger")
        self.weekly_target_btn = QPushButton("周期目标设置", member_group)
        self.weekly_target_btn.setProperty("buttonRole", "accent")
        self.save_btn = QPushButton("保存团队配置", member_group)
        self.save_btn.setProperty("buttonRole", "primary")
        member_group.header_actions_layout.addWidget(self.add_member_btn)
        member_group.header_actions_layout.addWidget(self.remove_member_btn)
        member_group.header_actions_layout.addWidget(self.weekly_target_btn)
        member_group.header_actions_layout.addWidget(self.save_btn)

        self.member_table = QTableWidget(0, 2, member_group)
        self.member_table.setHorizontalHeaderLabels(["客户经理", "周期目标（自动汇总）"])
        self.member_table.setAlternatingRowColors(True)
        self._apply_member_table_columns()

        member_group.content_layout.addWidget(self.member_table, 1)
        root.addWidget(member_group, 1)

        self.status_combo.currentTextChanged.connect(self.reload_teams)
        self.team_picker.currentIndexChanged.connect(self.on_team_changed)
        self.new_btn.clicked.connect(self.on_new_team)
        self.reload_btn.clicked.connect(self.reload_teams)
        self.archive_delete_btn.clicked.connect(self.on_archive_or_delete)
        self.restore_btn.clicked.connect(self.on_restore)
        self.add_member_btn.clicked.connect(self.on_add_member)
        self.remove_member_btn.clicked.connect(self.on_remove_member)
        self.weekly_target_btn.clicked.connect(self.on_open_weekly_targets)
        self.save_btn.clicked.connect(self.on_save)
        self.base_date.dateChanged.connect(self.refresh_cycle_related)

    def _apply_member_table_columns(self) -> None:
        header = self.member_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.resizeSection(1, 190)

    def _cycle_code(self) -> str:
        base_date = self.base_date.date().toPython()
        if self.settlement_cycle_service is not None:
            return self.settlement_cycle_service.cycle_for_date(base_date).code
        return settlement_cycle_for_date(base_date).code

    def _cycle_rule_key(self) -> str:
        if self.settlement_cycle_service is None:
            return ""
        return self.settlement_cycle_service.rule_key_for_date(self.base_date.date().toPython())

    def _set_current_state(self, team: dict | None) -> None:
        if not team:
            self.current_state_label.setText("新建")
            self.current_team_active = True
            return
        active = int(team.get("is_active", 1)) == 1
        self.current_team_active = active
        self.current_state_label.setText("启用中" if active else "已归档")
        self.restore_btn.setEnabled(not active)

    def _clear_editor(self) -> None:
        self.current_team_id = None
        self.region_edit.clear()
        self.team_name_edit.clear()
        self.team_manager_edit.clear()
        self.member_table.setRowCount(0)
        self.dependency_label.setText("")
        self.cycle_code_label.setText(self._cycle_code())
        self._set_current_state(None)

    def reload_teams(self, *_args) -> None:
        status = self.status_combo.currentText()
        if status == self.STATUS_ACTIVE:
            self.teams = self.admin_team_service.list_teams(status="active")
        elif status == self.STATUS_INACTIVE:
            self.teams = self.admin_team_service.list_teams(status="inactive")
        else:
            self.teams = self.admin_team_service.list_teams(status="all")

        selected_id = self.current_team_id
        self.team_picker.blockSignals(True)
        self.team_picker.clear()
        for team in self.teams:
            suffix = "" if int(team.get("is_active", 1)) == 1 else " [已归档]"
            label = f"{team['region']} / {team['team_name']} / {team['team_manager_name']}{suffix}"
            self.team_picker.addItem(label, int(team["id"]))
        self.team_picker.blockSignals(False)

        if not self.teams:
            self._clear_editor()
            self.team_picker.setEnabled(False)
            self.archive_delete_btn.setEnabled(False)
            self.restore_btn.setEnabled(False)
            return

        self.team_picker.setEnabled(True)
        target_index = 0
        if selected_id:
            for idx in range(self.team_picker.count()):
                if int(self.team_picker.itemData(idx) or 0) == int(selected_id):
                    target_index = idx
                    break
        self.team_picker.setCurrentIndex(target_index)
        self.load_team(int(self.team_picker.itemData(target_index) or 0))

    def on_team_changed(self, _index: int) -> None:
        team_id = int(self.team_picker.currentData() or 0)
        if team_id > 0:
            self.load_team(team_id)

    def load_team(self, team_id: int) -> None:
        team = self.admin_team_service.get_team(team_id)
        if team is None:
            self._clear_editor()
            return

        self.current_team_id = int(team["id"])
        self.region_edit.setText(str(team.get("region", "")))
        self.team_name_edit.setText(str(team.get("team_name", "")))
        self.team_manager_edit.setText(str(team.get("team_manager_name", "")))
        self._set_current_state(team)
        self.refresh_cycle_related()
        self._refresh_delete_hint()
        self.archive_delete_btn.setEnabled(True)

    def refresh_cycle_related(self, *_args) -> None:
        cycle_code = self._cycle_code()
        self.cycle_code_label.setText(cycle_code)

        if not self.current_team_id:
            return

        if self.weekly_target_service is not None and self.current_team_active:
            target_rows = self.weekly_target_service.get_account_manager_cycle_targets(
                team_id=int(self.current_team_id or 0),
                settlement_cycle_code=cycle_code,
                settlement_cycle_rule_key=self._cycle_rule_key(),
            )
            members = [
                {
                    "account_manager_name": str(row.get("account_manager_name", "")),
                    "target_amount": float(row.get("repayment_target", 0) or 0),
                }
                for row in target_rows
            ]
        else:
            members = self.team_service.list_members_with_targets(
                self.current_team_id,
                cycle_code,
                self._cycle_rule_key(),
                include_inactive=not self.current_team_active,
            )
        self.member_table.setRowCount(len(members))
        for row_idx, row in enumerate(members):
            name_item = QTableWidgetItem(str(row.get("account_manager_name", "")))
            name_item.setTextAlignment(Qt.AlignCenter)
            self.member_table.setItem(row_idx, 0, name_item)
            self.member_table.setItem(row_idx, 1, create_readonly_target_item(float(row.get("target_amount", 0) or 0)))
        self._apply_member_table_columns()

    def _collect_members(self) -> list[dict]:
        members: list[dict] = []
        seen_names: set[str] = set()
        for row in range(self.member_table.rowCount()):
            name_item = self.member_table.item(row, 0)
            name = (name_item.text() if name_item else "").strip()
            if not name:
                continue
            name_key = name.casefold()
            if name_key in seen_names:
                raise ValueError(f"第{row + 1}行客户经理重复：{name}")
            seen_names.add(name_key)
            members.append({"account_manager_name": name})
        return members

    def _refresh_delete_hint(self) -> None:
        if not self.current_team_id:
            self.dependency_label.setText("")
            return
        info = self.admin_team_service.inspect_delete_team(self.current_team_id)
        if not info.get("ok"):
            self.dependency_label.setText(str(info.get("message", "")))
            return
        counts = info.get("counts", {})
        hint = (
            f"daily_records={counts.get('daily_records', 0)}; "
            f"import_logs={counts.get('import_logs', 0)}; "
            f"migration_logs={counts.get('migration_logs', 0)}; "
            f"account_managers={counts.get('account_managers', 0)}; "
            f"cycle_targets={counts.get('cycle_targets', 0)}"
        )
        self.dependency_label.setText(hint)

    def on_new_team(self) -> None:
        self._clear_editor()
        self.archive_delete_btn.setEnabled(False)
        self.restore_btn.setEnabled(False)

    def on_add_member(self) -> None:
        row = self.member_table.rowCount()
        self.member_table.insertRow(row)
        name_item = QTableWidgetItem("")
        name_item.setTextAlignment(Qt.AlignCenter)
        self.member_table.setItem(row, 0, name_item)
        self.member_table.setItem(row, 1, create_readonly_target_item(0.0))

    def on_remove_member(self) -> None:
        row = self.member_table.currentRow()
        if row >= 0:
            self.member_table.removeRow(row)

    def on_open_weekly_targets(self) -> None:
        if self.weekly_target_service is None:
            QMessageBox.warning(self, "提示", "当前未配置周期目标设置服务")
            return
        team_id = int(self.current_team_id or 0)
        if team_id <= 0:
            QMessageBox.warning(self, "提示", "请先选择并保存团队")
            return
        if not self.current_team_active:
            QMessageBox.warning(self, "提示", "已归档团队请先恢复启用后再设置周期目标")
            return
        dialog = WeeklyTargetDialog(
            weekly_target_service=self.weekly_target_service,
            team_id=team_id,
            settlement_cycle_code=self._cycle_code(),
            settlement_cycle_rule_key=self._cycle_rule_key(),
            parent=self,
        )
        dialog.targets_saved.connect(self.refresh_cycle_related)
        dialog_exec(dialog)
        if dialog.was_saved:
            self.refresh_cycle_related()
            self.targets_saved.emit()

    def on_save(self) -> None:
        try:
            members = self._collect_members()
        except ValueError as exc:
            QMessageBox.warning(self, "校验失败", str(exc))
            return

        if not members:
            QMessageBox.warning(self, "提示", "请至少保留一位客户经理")
            return

        ok, msg, saved_team_id = self.admin_team_service.save_team_config(
            team_id=self.current_team_id,
            region=self.region_edit.text().strip(),
            team_name=self.team_name_edit.text().strip(),
            team_manager_name=self.team_manager_edit.text().strip(),
            settlement_cycle_code=self._cycle_code(),
            members=members,
            operator=self._operator(),
            settlement_cycle_rule_key=self._cycle_rule_key(),
            sync_cycle_targets=False,
        )
        if not ok:
            QMessageBox.warning(self, "保存失败", msg)
            return

        QMessageBox.information(self, "提示", msg)
        self.current_team_id = int(saved_team_id or 0) or None
        self.reload_teams()
        self.team_changed.emit()

    def on_archive_or_delete(self) -> None:
        team_id = int(self.current_team_id or 0)
        if team_id <= 0:
            QMessageBox.warning(self, "提示", "请先选择团队")
            return

        info = self.admin_team_service.inspect_delete_team(team_id)
        if not info.get("ok"):
            QMessageBox.warning(self, "提示", str(info.get("message", "团队不存在")))
            return

        team = info.get("team", {}) or {}
        counts = info.get("counts", {}) or {}
        confirm_text = (
            "该操作将归档（停用）团队，不会物理删除任何历史数据。\n\n"
            f"团队：{team.get('region', '')} / {team.get('team_name', '')}\n"
            f"daily_records={counts.get('daily_records', 0)}\n"
            f"cycle_targets={counts.get('cycle_targets', 0)}\n"
            f"import_logs={counts.get('import_logs', 0)}\n"
            f"migration_logs={counts.get('migration_logs', 0)}\n\n"
            "归档后该团队和下属客户经理将停用，不能继续录入新日报；历史数据仍可查询。\n\n是否继续？"
        )

        answer = QMessageBox.question(
            self,
            "二次确认",
            confirm_text,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        ok, msg, mode = self.admin_team_service.delete_team_safely(team_id=team_id, operator=self._operator())
        if not ok:
            QMessageBox.warning(self, "操作失败", msg)
            return

        QMessageBox.information(self, "提示", f"{msg}\n执行方式：{mode}")
        self.current_team_id = None
        self.reload_teams()
        self.team_changed.emit()

    def on_restore(self) -> None:
        team_id = int(self.current_team_id or 0)
        if team_id <= 0:
            QMessageBox.warning(self, "提示", "请先选择团队")
            return
        ok, msg = self.admin_team_service.restore_team(team_id=team_id, operator=self._operator())
        if not ok:
            QMessageBox.warning(self, "恢复失败", msg)
            return
        QMessageBox.information(self, "提示", msg)
        self.reload_teams()
        self.team_changed.emit()

    def apply_view_scale(self, factor: float) -> None:
        row_height = max(22, int(round(30 * factor)))
        header_height = max(24, int(round(34 * factor)))
        self.member_table.verticalHeader().setDefaultSectionSize(row_height)
        self.member_table.horizontalHeader().setMinimumHeight(header_height)
