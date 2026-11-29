from __future__ import annotations

from app.ui.layout_profile import LayoutProfile
from app.ui.primitives import CardFrame, InputGroup, Separator
from app.ui.tabs.entry_navigation_helper import EntryNavigationHelper
from app.ui.ui_helpers import batch_table_update, configure_date_edit, create_readonly_target_item
from app.ui.weekly_target_dialog import WeeklyTargetDialog
from app.ui.widgets.toast import show_window_toast
from app.utils.date_utils import settlement_cycle_for_date
from app.utils.format_utils import format_money_display
from app.utils.qt_compat import QDate, Qt, Signal, dialog_exec
from app.utils.qt_compat import (
    QDateEdit,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.utils.validators import validate_non_negative_decimal_input


class TeamSetupTab(QWidget):
    config_saved = Signal(int)
    team_archived = Signal()
    targets_saved = Signal()

    def __init__(
        self,
        team_service,
        weekly_target_service=None,
        admin_team_service=None,
        operator_getter=None,
        settlement_cycle_service=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.team_service = team_service
        self.weekly_target_service = weekly_target_service
        self.admin_team_service = admin_team_service
        self.operator_getter = operator_getter or (lambda: "admin")
        self.settlement_cycle_service = settlement_cycle_service
        self.current_team_id: int | None = None
        self.teams: list[dict] = []
        self._is_new_team_mode = False
        self._layout_profile: LayoutProfile | None = None
        self._build_ui()
        self._mark_clean()
        self.reload_teams()

    def _build_ui(self) -> None:
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(6, 6, 6, 6)
        self.root_layout.setSpacing(6)

        self.main_splitter = QSplitter()
        self.main_splitter.setOrientation(Qt.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setHandleWidth(4)

        self._build_nav_panel()
        self._build_detail_panel()

        self.main_splitter.addWidget(self.nav_panel)
        self.main_splitter.addWidget(self.detail_panel)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([280, 1000])

        self.root_layout.addWidget(self.main_splitter, 1)

        self.reload_btn.clicked.connect(lambda *_: self.reload_teams())
        self.new_team_btn.clicked.connect(self.on_new_team)
        self.delete_team_btn.clicked.connect(self.on_delete_team)
        self.team_list.currentRowChanged.connect(self.on_team_changed)
        self.team_search_edit.textChanged.connect(self.on_team_search_changed)

        self.add_member_btn.clicked.connect(self.on_add_member)
        self.remove_member_btn.clicked.connect(self.on_remove_member)
        self.batch_member_btn.clicked.connect(self.on_open_weekly_targets)
        self.save_btn.clicked.connect(self.on_save)
        self.reset_btn.clicked.connect(self.on_reset)
        self.cycle_base_date.dateChanged.connect(self.refresh_cycle_related)
        self.member_table.itemChanged.connect(self.on_member_table_item_changed)
        self.member_table.itemSelectionChanged.connect(self._refresh_remove_member_button_state)
        for edit in (self.region_edit, self.team_name_edit, self.team_manager_edit):
            edit.textChanged.connect(self._refresh_dirty_badge)
        self.member_navigation = EntryNavigationHelper(
            self.member_table, lambda _row, col: col == 0, self.member_table.rowCount, self
        )
        self.member_table.setItemDelegate(self.member_navigation.build_delegate())
        self.member_navigation.editor_changed.connect(self._refresh_dirty_badge)

    def _build_nav_panel(self) -> None:
        self.nav_panel = QWidget()
        self.nav_panel.setObjectName("teamNavPanel")
        self.nav_panel.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        self.nav_layout = QVBoxLayout(self.nav_panel)
        self.nav_layout.setContentsMargins(8, 8, 8, 8)
        self.nav_layout.setSpacing(8)

        title = QLabel("团队列表")
        title.setObjectName("teamNavTitle")

        self.team_search_edit = QLineEdit()
        self.team_search_edit.setPlaceholderText("搜索团队/区域/经理")
        self.team_search_edit.setClearButtonEnabled(True)

        self.new_team_btn = QPushButton("新建团队")
        self.new_team_btn.setProperty("buttonRole", "primary")
        self.delete_team_btn = QPushButton("删除团队")
        self.delete_team_btn.setProperty("buttonRole", "danger")
        self.delete_team_btn.setEnabled(False)
        self.delete_team_btn.setToolTip("逻辑删除：归档停用团队并保留历史数据。")

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(6)
        action_row.addWidget(self.new_team_btn, 1)
        action_row.addWidget(self.delete_team_btn, 1)

        self.team_list = QListWidget()
        self.team_list.setObjectName("teamList")
        self.team_list.setAlternatingRowColors(True)

        self.empty_hint_label = QLabel("暂无团队，请点击\"新建团队\"")
        self.empty_hint_label.setWordWrap(True)
        self.empty_hint_label.setVisible(False)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(6)
        self.reload_btn = QPushButton("刷新")
        self.reload_btn.setProperty("buttonRole", "secondary")
        self.mode_label = QLabel("编辑模式")
        self.mode_label.setObjectName("statusText")
        bottom_row.addWidget(self.reload_btn)
        bottom_row.addStretch()
        bottom_row.addWidget(self.mode_label)

        self.nav_layout.addWidget(title)
        self.nav_layout.addWidget(self.team_search_edit)
        self.nav_layout.addLayout(action_row)
        self.nav_layout.addWidget(self.team_list, 1)
        self.nav_layout.addWidget(self.empty_hint_label)
        self.nav_layout.addLayout(bottom_row)

    def _build_detail_panel(self) -> None:
        self.detail_panel = QWidget()
        self.detail_layout = QVBoxLayout(self.detail_panel)
        self.detail_layout.setContentsMargins(4, 2, 2, 2)
        self.detail_layout.setSpacing(8)

        self._build_basic_group()
        self._build_member_group()

        self.detail_layout.addWidget(self.basic_group)
        self.detail_layout.addWidget(self.member_group, 1)

    def _build_basic_group(self) -> None:
        # Compact single-layer card combining basic team fields + 3-metric inline summary strip (<= 160px)
        self.basic_group = CardFrame(margins=(12, 8, 12, 8), spacing=8, parent=self)
        self.basic_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.basic_grid = QGridLayout()
        self.basic_grid.setContentsMargins(0, 0, 0, 0)
        self.basic_grid.setHorizontalSpacing(10)
        self.basic_grid.setVerticalSpacing(6)

        self.region_edit = QLineEdit(self.basic_group)
        self.team_name_edit = QLineEdit(self.basic_group)
        self.team_manager_edit = QLineEdit(self.basic_group)

        self.cycle_base_date = configure_date_edit(QDateEdit(self.basic_group))
        self.cycle_base_date.setDate(QDate.currentDate())

        self.basic_grid.addWidget(self._build_form_label("区域"), 0, 0)
        self.basic_grid.addWidget(self.region_edit, 0, 1)
        self.basic_grid.addWidget(self._build_form_label("团队名称"), 0, 2)
        self.basic_grid.addWidget(self.team_name_edit, 0, 3)

        self.basic_grid.addWidget(self._build_form_label("团队经理"), 1, 0)
        self.basic_grid.addWidget(self.team_manager_edit, 1, 1)
        self.basic_grid.addWidget(self._build_form_label("周期基准日"), 1, 2)
        self.basic_grid.addWidget(self.cycle_base_date, 1, 3)

        self.basic_grid.setColumnStretch(1, 1)
        self.basic_grid.setColumnStretch(3, 1)
        self.basic_group.content_layout.addLayout(self.basic_grid)
        self.basic_group.content_layout.addWidget(Separator("horizontal", self.basic_group))

        # Single-layer inline summary strip (NO Card-in-Card!)
        self.summary_group = QWidget(self.basic_group)
        summary_layout = QHBoxLayout(self.summary_group)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        summary_layout.setSpacing(14)

        self.cycle_code_label = QLabel("-")
        self.total_members_label = QLabel("0")
        self.team_target_label = QLabel("0.00")

        self.cycle_card = self._build_summary_metric("结算周期", self.cycle_code_label, False)
        self.members_card = self._build_summary_metric("成员人数", self.total_members_label, False)
        self.target_card = self._build_summary_metric("团队结算周期目标", self.team_target_label, True)

        summary_layout.addWidget(self.cycle_card, 1)
        summary_layout.addWidget(Separator("vertical", self.summary_group))
        summary_layout.addWidget(self.members_card, 1)
        summary_layout.addWidget(Separator("vertical", self.summary_group))
        summary_layout.addWidget(self.target_card, 1)
        self.basic_group.content_layout.addWidget(self.summary_group)

    def _build_member_group(self) -> None:
        self.member_group = CardFrame("客户经理名单与目标", margins=(12, 10, 12, 10), spacing=8, parent=self)
        self.member_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.add_member_btn = QPushButton("新增客户经理", self.member_group)
        self.add_member_btn.setProperty("buttonRole", "secondary")
        self.add_member_btn.setProperty("buttonSize", "sm")
        self.remove_member_btn = QPushButton("删除客户经理", self.member_group)
        self.remove_member_btn.setProperty("buttonRole", "danger")
        self.remove_member_btn.setProperty("buttonSize", "sm")
        self.batch_member_btn = QPushButton("周期目标设置", self.member_group)
        self.batch_member_btn.setProperty("buttonRole", "accent")
        self.batch_member_btn.setProperty("buttonSize", "sm")
        self.batch_member_btn.setToolTip("为当前团队设置本结算周期内各周目标。")

        self.member_group.header_actions_layout.addWidget(self.add_member_btn)
        self.member_group.header_actions_layout.addWidget(self.remove_member_btn)
        self.member_group.header_actions_layout.addWidget(self.batch_member_btn)
        self.member_toolbar = self.member_group.header_widget

        self.target_hint_label = QLabel("结算周期目标由本周期各周“目标回款”自动汇总", self.member_group)
        self.target_hint_label.setObjectName("hintText")

        self.member_table = QTableWidget(0, 2, self.member_group)
        self.member_table.setHorizontalHeaderLabels(["客户经理姓名", "结算周期目标"])
        self.member_table.setAlternatingRowColors(True)
        self.member_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.member_table.setSelectionMode(QTableWidget.SingleSelection)
        self.member_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._apply_member_table_columns()

        self.reset_btn = QPushButton("重置", self.member_group)
        self.reset_btn.setProperty("buttonRole", "secondary")
        self.save_btn = QPushButton("保存配置", self.member_group)
        self.save_btn.setProperty("buttonRole", "primary")
        self.dirty_badge = QLabel("● 有未保存修改", self.member_group)
        self.dirty_badge.setProperty("pillRole", "warning")

        self.member_group.content_layout.addWidget(self.member_table, 1)
        self.member_group.footer_layout.addWidget(self.target_hint_label)
        self.member_group.footer_layout.addStretch(1)
        self.member_group.footer_layout.addWidget(self.dirty_badge)
        self.member_group.footer_layout.addWidget(self.reset_btn)
        self.member_group.footer_layout.addWidget(self.save_btn)

    @staticmethod
    def _build_form_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("summaryTitle")
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        label.setMinimumWidth(72)
        return label

    @staticmethod
    def _build_summary_metric(title: str, value_label: QLabel, emphasis: bool = False) -> QWidget:
        cell = QWidget()
        cell.setObjectName("kpiCell")
        cell.setAttribute(Qt.WA_StyledBackground, True)
        if emphasis:
            cell.setProperty("kpiEmphasis", True)
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(8 if emphasis else 2, 2, 2, 2)
        layout.setSpacing(8)
        title_label = QLabel(title, cell)
        title_label.setObjectName("summaryTitle")
        value_label.setObjectName("summaryValue")
        font = value_label.font()
        font.setPointSizeF(11.5 if emphasis else 10.5)
        font.setBold(True)
        value_label.setFont(font)
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addStretch(1)
        return cell

    def _apply_member_table_columns(self) -> None:
        header = self.member_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        current_w = header.sectionSize(1)
        if current_w <= 0:
            current_w = 170
        header.resizeSection(1, max(120, int(current_w)))

    def _cycle_code(self) -> str:
        if self.settlement_cycle_service is None:
            cycle = settlement_cycle_for_date(self.cycle_base_date.date().toPython())
        else:
            cycle = self.settlement_cycle_service.cycle_for_date(self.cycle_base_date.date().toPython())
        return cycle.code

    def _cycle_rule_key(self) -> str:
        if self.settlement_cycle_service is None:
            return ""
        return self.settlement_cycle_service.rule_key_for_date(self.cycle_base_date.date().toPython())

    def _set_mode(self, is_new: bool) -> None:
        self._is_new_team_mode = is_new
        self.mode_label.setText("新建模式" if is_new else "编辑模式")
        self._refresh_delete_button_state()
        self._refresh_weekly_target_button_state()

    def _draft_values(self):
        names = tuple(
            item.text() if item is not None else ""
            for item in (self.member_table.item(row, 0) for row in range(self.member_table.rowCount()))
        )
        return self.region_edit.text(), self.team_name_edit.text(), self.team_manager_edit.text(), names

    def _mark_clean(self) -> None:
        self._saved_values = self._draft_values()
        self._refresh_dirty_badge()

    def has_unsaved_changes(self) -> bool:
        return self.member_navigation.editor_has_changes() or self._draft_values() != self._saved_values

    def _refresh_dirty_badge(self, *_args) -> None:
        if hasattr(self, "_saved_values"):
            self.dirty_badge.setVisible(self.has_unsaved_changes())

    def confirm_discard_or_save(self) -> bool:
        self.member_navigation.commit_active_editor()
        if not self.has_unsaved_changes():
            return True
        answer = QMessageBox.question(
            self, "未保存的团队配置", "是否保存当前团队配置后继续？",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer == QMessageBox.Save:
            return self.on_save()
        return answer == QMessageBox.Discard

    def _clear_editor(self) -> None:
        self.region_edit.clear()
        self.team_name_edit.clear()
        self.team_manager_edit.clear()
        self.member_table.blockSignals(True)
        self.member_table.setRowCount(0)
        self.member_table.blockSignals(False)
        self.total_members_label.setText("0")
        self.team_target_label.setText("0.00")
        self.cycle_code_label.setText(self._cycle_code())
        self._apply_member_table_columns()
        self._refresh_remove_member_button_state()
        self._refresh_weekly_target_button_state()
        self._mark_clean()

    def _set_editor_enabled(self, enabled: bool) -> None:
        self.region_edit.setEnabled(enabled)
        self.team_name_edit.setEnabled(enabled)
        self.team_manager_edit.setEnabled(enabled)
        self.cycle_base_date.setEnabled(enabled)
        self.member_table.setEnabled(enabled)
        self.add_member_btn.setEnabled(enabled)
        self.save_btn.setEnabled(enabled)
        self.reset_btn.setEnabled(enabled)
        self._refresh_weekly_target_button_state()
        self._refresh_delete_button_state()
        self._refresh_remove_member_button_state()

    def _refresh_delete_button_state(self) -> None:
        enabled = bool(
            self.admin_team_service is not None
            and self.current_team_id
            and not self._is_new_team_mode
            and self.team_list.isEnabled()
        )
        self.delete_team_btn.setEnabled(enabled)

    def _refresh_remove_member_button_state(self) -> None:
        enabled = self.member_table.isEnabled() and self.member_table.currentRow() >= 0
        self.remove_member_btn.setEnabled(enabled)

    def _refresh_weekly_target_button_state(self) -> None:
        enabled = bool(
            self.weekly_target_service is not None
            and self.member_table.isEnabled()
            and self.current_team_id
            and not self._is_new_team_mode
        )
        self.batch_member_btn.setEnabled(enabled)

    def _selected_team_id_from_list(self) -> int:
        item = self.team_list.currentItem()
        if item is None:
            return 0
        try:
            return int(item.data(Qt.UserRole) or 0)
        except (TypeError, ValueError):
            return 0

    def _render_team_list(self, selected_team_id: int | None = None, select_first: bool = True) -> bool:
        search_text = self.team_search_edit.text().strip().casefold()

        self.team_list.blockSignals(True)
        self.team_list.clear()

        selected_row = -1
        for team in self.teams:
            team_id = int(team.get("id") or 0)
            region = str(team.get("region", "")).strip()
            team_name = str(team.get("team_name", "")).strip()
            manager = str(team.get("team_manager_name", "")).strip()

            searchable = f"{region} {team_name} {manager}".casefold()
            if search_text and search_text not in searchable:
                continue

            item_text = team_name or f"团队 {team_id}"
            item = QListWidgetItem(item_text)
            item.setData(Qt.UserRole, team_id)
            item.setToolTip(f"区域：{region}\n团队：{team_name}\n团队经理：{manager}")
            self.team_list.addItem(item)

            if team_id == int(selected_team_id or 0):
                selected_row = self.team_list.count() - 1

        if self.team_list.count() > 0:
            self.team_list.setCurrentRow(0 if selected_row < 0 and select_first else selected_row)

        self.team_list.blockSignals(False)
        return self.team_list.count() > 0

    def reload_teams(self, select_team_id: int | None = None) -> None:
        if self.confirm_discard_or_save():
            self._reload_teams(select_team_id)

    def _reload_teams(self, select_team_id: int | None = None) -> None:
        if isinstance(select_team_id, bool):
            select_team_id = None
        self.teams = self.team_service.list_teams()

        if not self.teams:
            self.current_team_id = None
            self._set_mode(False)
            self.mode_label.setText("暂无团队")
            self.empty_hint_label.setText("暂无团队，请点击\"新建团队\"")
            self.empty_hint_label.setVisible(True)
            self.team_list.clear()
            self.team_list.setEnabled(False)
            self.team_search_edit.setEnabled(False)
            self._clear_editor()
            self._set_editor_enabled(False)
            self._refresh_delete_button_state()
            return

        if select_team_id is not None and self.team_search_edit.text().strip():
            self.team_search_edit.blockSignals(True)
            self.team_search_edit.clear()
            self.team_search_edit.blockSignals(False)

        self.team_search_edit.setEnabled(True)
        self._set_editor_enabled(True)

        target_id = select_team_id
        if target_id is None:
            target_id = self.team_service.get_current_team_id()
        if int(target_id or 0) <= 0:
            target_id = int(self.teams[0]["id"])

        has_visible_team = self._render_team_list(selected_team_id=int(target_id))
        if not has_visible_team:
            self.team_list.setEnabled(False)
            self.empty_hint_label.setText("未找到匹配团队，请调整搜索关键词")
            self.empty_hint_label.setVisible(True)
            self._load_team(int(target_id))
            self._refresh_delete_button_state()
            return

        self.team_list.setEnabled(True)
        self.empty_hint_label.setVisible(False)

        selected_id = self._selected_team_id_from_list()
        if selected_id > 0:
            self._load_team(selected_id)
        self._refresh_delete_button_state()

    def on_team_search_changed(self, _text: str) -> None:
        if not self.teams:
            return

        has_visible_team = self._render_team_list(
            selected_team_id=self.current_team_id, select_first=not self.has_unsaved_changes()
        )
        if not has_visible_team:
            self.team_list.setEnabled(False)
            self.empty_hint_label.setText("未找到匹配团队，请调整搜索关键词")
            self.empty_hint_label.setVisible(True)
            self._refresh_delete_button_state()
            return

        self.team_list.setEnabled(True)
        self.empty_hint_label.setVisible(False)
        selected_id = self._selected_team_id_from_list()
        if selected_id > 0 and selected_id != int(self.current_team_id or 0):
            self.load_team(selected_id)

    def on_team_changed(self, row: int) -> None:
        if row < 0:
            return
        item = self.team_list.item(row)
        if item is None:
            return
        team_id = int(item.data(Qt.UserRole) or 0)
        if team_id > 0 and team_id != self.current_team_id:
            self.load_team(team_id)
        self._refresh_delete_button_state()

    def on_new_team(self) -> None:
        if not self.confirm_discard_or_save():
            return
        self.current_team_id = None
        self._set_mode(True)
        self.empty_hint_label.setVisible(False)
        self._clear_editor()
        self._set_editor_enabled(True)
        self.team_list.blockSignals(True)
        self.team_list.clearSelection()
        self.team_list.setCurrentRow(-1)
        self.team_list.blockSignals(False)
        self._refresh_delete_button_state()

    def on_reset(self) -> None:
        if not self.confirm_discard_or_save():
            return
        if self._is_new_team_mode or not self.current_team_id:
            self._clear_editor()
            return
        self._load_team(int(self.current_team_id))

    def load_team(self, team_id: int) -> None:
        if self.confirm_discard_or_save():
            self._load_team(team_id)
        # A cancelled selection or a save that repopulated the list must
        # leave its highlight on the team actually shown in the editor.
        self._render_team_list(self.current_team_id, select_first=False)

    def _load_team(self, team_id: int) -> None:
        team = self.team_service.get_team(team_id)
        if team is None:
            return

        self.current_team_id = int(team["id"])
        self._set_mode(False)
        self.empty_hint_label.setVisible(False)
        self._set_editor_enabled(True)
        self.team_service.set_current_team_id(self.current_team_id)

        self.region_edit.setText(str(team.get("region", "")))
        self.team_name_edit.setText(str(team.get("team_name", "")))
        self.team_manager_edit.setText(str(team.get("team_manager_name", "")))
        self._refresh_cycle_related(preserve_roster=False)
        self._refresh_delete_button_state()
        self._refresh_weekly_target_button_state()

    def on_open_weekly_targets(self) -> None:
        if self.weekly_target_service is None:
            QMessageBox.warning(self, "提示", "当前未配置周期目标设置服务")
            return

        team_id = int(self.current_team_id or 0)
        if team_id <= 0:
            QMessageBox.warning(self, "提示", "请先选择并保存团队")
            return
        if self.has_unsaved_changes():
            if not self.confirm_discard_or_save():
                return
            if self.has_unsaved_changes():
                self._load_team(team_id)

        dialog = WeeklyTargetDialog(
            weekly_target_service=self.weekly_target_service,
            team_id=team_id,
            settlement_cycle_code=self._cycle_code(),
            settlement_cycle_rule_key=self._cycle_rule_key(),
            parent=self,
        )
        dialog_exec(dialog)
        if dialog.was_saved:
            self.refresh_cycle_related()
            self.targets_saved.emit()

    def _operator(self) -> str:
        try:
            return str(self.operator_getter() or "admin")
        except Exception:  # noqa: BLE001
            return "admin"

    def on_delete_team(self) -> None:
        if self.admin_team_service is None:
            QMessageBox.warning(self, "提示", "当前未配置团队归档服务")
            return

        team_id = int(self.current_team_id or 0)
        if team_id <= 0:
            QMessageBox.warning(self, "提示", "请先选择团队")
            return
        if not self.confirm_discard_or_save():
            return

        team = self.team_service.get_team(team_id)
        if team is None:
            QMessageBox.warning(self, "提示", "当前团队不存在或已归档")
            self.current_team_id = None
            self._reload_teams()
            return

        team_name = str(team.get("team_name", "")).strip()
        confirm_text = (
            "删除团队将执行逻辑删除（归档停用），不会清除历史数据。\n\n"
            f"团队：{team.get('region', '')} / {team_name}\n"
            f"团队经理：{team.get('team_manager_name', '')}\n\n"
            "归档后：\n"
            "1. 该团队不再出现在可用团队列表中。\n"
            "2. 不能继续为该团队录入新日报。\n"
            "3. 历史数据和历史快照仍会保留并可查询。\n"
            "4. 团队下客户经理将一并停用。\n\n"
            "是否继续？"
        )
        answer = QMessageBox.question(
            self,
            "确认删除团队",
            confirm_text,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        typed, ok = QInputDialog.getText(
            self,
            "输入团队名称确认",
            f"请输入团队名称“{team_name}”以确认归档：",
        )
        if not ok:
            return
        if typed.strip() != team_name:
            QMessageBox.warning(self, "确认失败", "输入的团队名称不匹配，已取消删除。")
            return

        ok, message = self.admin_team_service.archive_team(
            team_id=team_id,
            operator=self._operator(),
            note="基础设置页删除团队（归档停用）",
        )
        if not ok:
            QMessageBox.warning(self, "删除失败", message)
            return

        QMessageBox.information(self, "删除成功", message)
        self.current_team_id = None
        self._set_mode(False)
        self._reload_teams()
        self.team_archived.emit()

    def _refresh_member_stats_from_table(self) -> None:
        total_target = 0.0
        member_count = 0
        for row in range(self.member_table.rowCount()):
            name_item = self.member_table.item(row, 0)
            target_item = self.member_table.item(row, 1)
            name = (name_item.text() if name_item else "").strip()
            if not name:
                continue
            member_count += 1
            raw_text = (target_item.text() if target_item else "0").strip().replace(",", "")
            ok, target, _ = validate_non_negative_decimal_input(raw_text)
            total_target += target if ok else 0.0

        self.total_members_label.setText(str(member_count))
        self.team_target_label.setText(format_money_display(total_target))

    def on_member_table_item_changed(self, _item: QTableWidgetItem) -> None:
        self._refresh_member_stats_from_table()
        self._refresh_dirty_badge()

    def _list_members_with_auto_targets(self, cycle_code: str) -> list[dict]:
        if self.weekly_target_service is None:
            return self.team_service.list_members_with_targets(
                self.current_team_id,
                cycle_code,
                self._cycle_rule_key(),
            )

        target_rows = self.weekly_target_service.get_account_manager_cycle_targets(
            team_id=int(self.current_team_id or 0),
            settlement_cycle_code=cycle_code,
            settlement_cycle_rule_key=self._cycle_rule_key(),
        )
        return [
            {
                "account_manager_id": int(row.get("account_manager_id", 0) or 0),
                "account_manager_name": str(row.get("account_manager_name", "")),
                "target_amount": float(row.get("repayment_target", 0) or 0),
                "is_active": 1,
            }
            for row in target_rows
        ]

    def refresh_cycle_related(self, *_args) -> None:
        self._refresh_cycle_related(preserve_roster=self.has_unsaved_changes())

    def _refresh_cycle_related(self, preserve_roster: bool) -> None:
        cycle_code = self._cycle_code()
        self.cycle_code_label.setText(cycle_code)

        if not self.current_team_id:
            self._refresh_member_stats_from_table()
            self._refresh_weekly_target_button_state()
            return

        rows = self._list_members_with_auto_targets(cycle_code)
        with batch_table_update(self.member_table):
            if preserve_roster:
                amounts = {row["account_manager_id"]: row.get("target_amount", 0) for row in rows}
                for i in range(self.member_table.rowCount()):
                    item = self.member_table.item(i, 0)
                    target = amounts.get(item.data(Qt.UserRole), 0) if item else 0
                    self.member_table.setItem(i, 1, create_readonly_target_item(float(target or 0)))
            else:
                self.member_table.setRowCount(len(rows))
                for i, row in enumerate(rows):
                    name = QTableWidgetItem(str(row.get("account_manager_name", "")))
                    name.setTextAlignment(Qt.AlignCenter)
                    name.setData(Qt.UserRole, row.get("account_manager_id"))
                    self.member_table.setItem(i, 0, name)
                    target = float(row.get("target_amount", 0) or 0)
                    self.member_table.setItem(i, 1, create_readonly_target_item(target))
                self._mark_clean()
        self._refresh_member_stats_from_table()
        self._apply_member_table_columns()
        self._refresh_remove_member_button_state()
        self._refresh_weekly_target_button_state()

    def on_add_member(self) -> None:
        row = self.member_table.rowCount()
        self.member_table.blockSignals(True)
        self.member_table.insertRow(row)
        name_item = QTableWidgetItem("")
        name_item.setTextAlignment(Qt.AlignCenter)
        self.member_table.setItem(row, 0, name_item)
        self.member_table.setItem(row, 1, create_readonly_target_item(0.0))
        self.member_table.blockSignals(False)
        self.member_table.setCurrentCell(row, 0)
        self._refresh_dirty_badge()
        self._refresh_member_stats_from_table()
        self._apply_member_table_columns()
        self._refresh_remove_member_button_state()

    def on_remove_member(self) -> None:
        row = self.member_table.currentRow()
        if row >= 0:
            self.member_table.blockSignals(True)
            self.member_table.removeRow(row)
            self.member_table.blockSignals(False)
            self._refresh_dirty_badge()
        self._refresh_member_stats_from_table()
        self._apply_member_table_columns()
        self._refresh_remove_member_button_state()

    def _collect_members(self) -> list[dict]:
        members: list[dict] = []
        seen_names: set[str] = set()
        for row in range(self.member_table.rowCount()):
            name_item = self.member_table.item(row, 0)
            name = (name_item.text() if name_item else "").strip()
            if not name:
                continue
            key = name.casefold()
            if key in seen_names:
                raise ValueError(f"第{row + 1}行客户经理姓名重复：{name}")
            seen_names.add(key)

            members.append({"account_manager_name": name})
        return members

    def on_save(self) -> bool:
        self.member_navigation.commit_active_editor()
        try:
            members = self._collect_members()
        except ValueError as exc:
            QMessageBox.warning(self, "校验失败", str(exc))
            return False

        if not members:
            QMessageBox.warning(self, "提示", "请至少保留一位客户经理")
            return False

        try:
            ok, message, team_id = self.team_service.save_team_config(
                team_id=self.current_team_id,
                region=self.region_edit.text().strip(),
                team_name=self.team_name_edit.text().strip(),
                team_manager_name=self.team_manager_edit.text().strip(),
                settlement_cycle_code=self._cycle_code(),
                members=members,
                sync_cycle_targets=False,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(exc))
            return False
        if not ok:
            QMessageBox.warning(self, "保存失败", message)
            return False

        self.current_team_id = team_id
        self._reload_teams(select_team_id=team_id)
        show_window_toast(self, message, "success")
        if team_id:
            self.config_saved.emit(team_id)
        return True

    def _scale(self, value: int, floor: int) -> int:
        factor = float(self.window().property("_view_scale_factor") or 1.0) if self.window() is not None else 1.0
        return max(floor, int(round(float(value) * factor)))

    def apply_layout_profile(self, profile: LayoutProfile) -> None:
        self._layout_profile = profile
        metrics = profile.metrics
        factor = float(self.window().property("_view_scale_factor") or 1.0) if self.window() is not None else 1.0

        configure_date_edit(self.cycle_base_date, factor)

        row_height = self._scale(metrics.table_row_height, 24)
        header_height = self._scale(metrics.table_header_height, 28)
        self.member_table.verticalHeader().setDefaultSectionSize(row_height)
        self.member_table.horizontalHeader().setMinimumHeight(header_height)
        self.member_table.horizontalHeader().resizeSection(1, self._scale(175, 130))

        nav_width = self._scale(264, 210)
        self.nav_panel.setMinimumWidth(nav_width)
        self.nav_panel.setMaximumWidth(nav_width)

        self.main_splitter.setSizes([nav_width, self._scale(1000, 640)])

    def apply_view_scale(self, factor: float) -> None:
        configure_date_edit(self.cycle_base_date, factor)
        if self._layout_profile is not None:
            self.apply_layout_profile(self._layout_profile)
            return

        row_height = max(24, int(round(30 * factor)))
        header_height = max(28, int(round(34 * factor)))
        self.member_table.verticalHeader().setDefaultSectionSize(row_height)
        self.member_table.horizontalHeader().setMinimumHeight(header_height)
        self.member_table.horizontalHeader().resizeSection(1, max(130, int(round(175 * factor))))
        nav_width = max(210, int(round(264 * factor)))
        self.nav_panel.setMinimumWidth(nav_width)
        self.nav_panel.setMaximumWidth(nav_width)
