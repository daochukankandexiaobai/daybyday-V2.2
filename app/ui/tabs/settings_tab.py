from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from app import APP_VERSION
from app.ui.primitives import AlertBanner, CardFrame, InputGroup, Separator
from app.ui.theme import DESTRUCTIVE, FG_MUTED, INFO_FG, SUCCESS_FG, WARNING_FG
from app.ui.ui_helpers import batch_table_update, configure_date_edit, fit_table_columns
from app.ui.widgets.toast import show_window_toast
from app.utils.qt_compat import (
    QAbstractItemView,
    QCheckBox,
    QColor,
    QComboBox,
    QDate,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    Qt,
    Signal,
    dialog_exec,
)


class _CycleRuleWarningDialog(QDialog):
    """High-visibility warning confirmation dialog for critical settlement cycle rule changes."""

    def __init__(
        self,
        title: str,
        action_summary: str,
        detail_lines: list[tuple[str, str]],
        impact_warning: str,
        confirm_text: str = "确认执行变更",
        danger: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        card = CardFrame(title, action_summary, margins=(16, 14, 16, 14), spacing=10, show_divider=True, parent=self)
        root.addWidget(card)

        banner = AlertBanner(impact_warning, variant="danger" if danger else "warning", parent=card)
        card.content_layout.addWidget(banner)

        detail_box = QFormLayout()
        detail_box.setContentsMargins(6, 4, 6, 4)
        detail_box.setHorizontalSpacing(14)
        detail_box.setVerticalSpacing(6)
        for label, value in detail_lines:
            lbl = QLabel(label, card)
            lbl.setObjectName("summaryTitle")
            val = QLabel(value, card)
            val.setWordWrap(True)
            val.setObjectName("summaryValue")
            detail_box.addRow(lbl, val)
        card.content_layout.addLayout(detail_box)
        card.content_layout.addWidget(Separator("horizontal", card))

        self.ack_check = QCheckBox("我已仔细核对上述周期规则变更内容与影响范围，确认执行", card)
        card.content_layout.addWidget(self.ack_check)

        self.cancel_btn = QPushButton("取消", card)
        self.cancel_btn.setProperty("buttonRole", "secondary")
        self.confirm_btn = QPushButton(confirm_text, card)
        self.confirm_btn.setProperty("buttonRole", "danger" if danger else "primary")
        self.confirm_btn.setEnabled(False)

        card.footer_layout.addStretch(1)
        card.footer_layout.addWidget(self.cancel_btn)
        card.footer_layout.addWidget(self.confirm_btn)

        self.ack_check.toggled.connect(self.confirm_btn.setEnabled)
        self.cancel_btn.clicked.connect(self.reject)
        self.confirm_btn.clicked.connect(self.accept)


class _CycleRuleEditDialog(QDialog):
    """Add or edit a settlement cycle rule with real-time cycle boundary preview."""

    def __init__(
        self,
        *,
        is_edit: bool,
        is_baseline: bool,
        min_date: QDate,
        initial_mode: str = "calendar_month",
        initial_start_day: int = 1,
        initial_effective_from: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._is_edit = is_edit
        self._is_baseline = is_baseline
        self._min_date = min_date
        self.setWindowTitle("编辑结算周期规则" if is_edit else "新增未来结算周期规则")
        self.setModal(True)
        self.setMinimumWidth(500)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        card = CardFrame(
            "编辑结算周期规则" if is_edit else "新增未来结算周期规则",
            "生效日期必须与周期起始日一致，且晚于已保存业务数据的最后日期。",
            margins=(16, 14, 16, 14),
            spacing=10,
            show_divider=True,
            parent=self,
        )
        root.addWidget(card)

        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self.mode_combo = QComboBox(card)
        self.mode_combo.addItem("自然月：每月1日至月底", "calendar_month")
        self.mode_combo.addItem("自定义：每月指定日期至次月前一日", "fixed_start_day")
        idx = self.mode_combo.findData(initial_mode)
        self.mode_combo.setCurrentIndex(max(0, idx))

        self.start_day_spin = QSpinBox(card)
        self.start_day_spin.setRange(1, 28)
        self.start_day_spin.setValue(max(1, min(28, int(initial_start_day or 1))))
        self.start_day_spin.setMaximumWidth(140)

        self.effective_edit = configure_date_edit(QDateEdit(card))
        if not is_baseline:
            self.effective_edit.setMinimumDate(min_date)
        parsed = QDate.fromString(str(initial_effective_from or "").strip(), "yyyy-MM-dd")
        if parsed.isValid():
            self.effective_edit.setDate(parsed)
        else:
            self.effective_edit.setDate(max(min_date, QDate.currentDate()))
        self.effective_edit.setEnabled(not is_baseline)

        self.preview_label = QLabel("-", card)
        self.preview_label.setWordWrap(True)
        self.preview_label.setObjectName("hintText")

        form.addRow("周期模式", self.mode_combo)
        form.addRow("周期起始日", self.start_day_spin)
        form.addRow("生效日期", self.effective_edit)
        form.addRow("首个周期预览", self.preview_label)
        card.content_layout.addLayout(form)

        self.cancel_btn = QPushButton("取消", card)
        self.cancel_btn.setProperty("buttonRole", "secondary")
        self.ok_btn = QPushButton("下一步（核对确认）", card)
        self.ok_btn.setProperty("buttonRole", "primary")
        card.footer_layout.addStretch(1)
        card.footer_layout.addWidget(self.cancel_btn)
        card.footer_layout.addWidget(self.ok_btn)

        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.start_day_spin.valueChanged.connect(self._on_start_day_changed)
        self.effective_edit.dateChanged.connect(self._refresh_preview)
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn.clicked.connect(self.accept)

        self._on_mode_changed(align=not is_edit)

    def _on_mode_changed(self, *_args, align: bool = True) -> None:
        mode = str(self.mode_combo.currentData() or "calendar_month")
        if mode == "calendar_month":
            self.start_day_spin.blockSignals(True)
            self.start_day_spin.setValue(1)
            self.start_day_spin.blockSignals(False)
        self.start_day_spin.setEnabled(mode == "fixed_start_day")
        if align and not self._is_baseline:
            self._align_effective_date()
        self._refresh_preview()

    def _on_start_day_changed(self, *_args) -> None:
        if not self._is_baseline:
            self._align_effective_date()
        self._refresh_preview()

    def _align_effective_date(self) -> None:
        mode = str(self.mode_combo.currentData() or "calendar_month")
        start_day = 1 if mode == "calendar_month" else int(self.start_day_spin.value())
        current = self.effective_edit.date()
        if not current.isValid():
            current = QDate.currentDate()
        aligned = QDate(current.year(), current.month(), min(start_day, current.daysInMonth()))
        if aligned < self._min_date:
            aligned = QDate(self._min_date.year(), self._min_date.month(), min(start_day, self._min_date.daysInMonth()))
            if aligned < self._min_date:
                nxt = self._min_date.addMonths(1)
                aligned = QDate(nxt.year(), nxt.month(), min(start_day, nxt.daysInMonth()))
        self.effective_edit.blockSignals(True)
        self.effective_edit.setDate(aligned)
        self.effective_edit.blockSignals(False)

    def _refresh_preview(self, *_args) -> None:
        mode = str(self.mode_combo.currentData() or "calendar_month")
        start_day = 1 if mode == "calendar_month" else int(self.start_day_spin.value())
        effective = self.effective_edit.date().toString("yyyy-MM-dd")
        try:
            from app.utils.date_utils import normalize_settlement_cycle_rule, settlement_cycle_for_date

            candidate = normalize_settlement_cycle_rule({"rule_mode": mode, "start_day": start_day})
            target_d = date.today() if self._is_baseline else date.fromisoformat(effective)
            if not self._is_baseline and target_d.day != candidate.start_day:
                self.preview_label.setText(f"生效日期需与周期起始日一致（每月{candidate.start_day}日）")
                return
            cycle = settlement_cycle_for_date(target_d, candidate)
            self.preview_label.setText(
                f"{effective} 生效后首个周期：{cycle.code}（{cycle.start.isoformat()} ~ {cycle.end_inclusive.isoformat()}）"
            )
        except (TypeError, ValueError):
            self.preview_label.setText("请输入有效的生效日期和周期起始日")

    def values(self) -> tuple[str, int, str]:
        mode = str(self.mode_combo.currentData() or "calendar_month")
        start_day = 1 if mode == "calendar_month" else int(self.start_day_spin.value())
        effective = self.effective_edit.date().toString("yyyy-MM-dd")
        return mode, start_day, effective


class SettingsTab(QWidget):
    view_scale_changed = Signal(str)
    settlement_cycle_rule_changed = Signal()

    def __init__(
        self,
        settings_service,
        auth_service,
        template_service,
        view_scale_service,
        db_path: str,
        settlement_cycle_service=None,
        operator_getter=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings_service = settings_service
        self.auth_service = auth_service
        self.template_service = template_service
        self.view_scale_service = view_scale_service
        self.db_path = db_path
        self.settlement_cycle_service = settlement_cycle_service
        self.operator_getter = operator_getter or (lambda: "admin")
        self._rule_records: list[dict[str, Any]] = []
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.page_scroll = QScrollArea(self)
        self.page_scroll.setWidgetResizable(True)
        self.page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.page_container = QWidget(self.page_scroll)
        container_h = QHBoxLayout(self.page_container)
        container_h.setContentsMargins(8, 8, 12, 16)
        container_h.setSpacing(0)

        self.content_column = QWidget(self.page_container)
        self.content_column.setMaximumWidth(1180)
        root = QVBoxLayout(self.content_column)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        container_h.addWidget(self.content_column, 1)
        container_h.addStretch(0)

        self.page_scroll.setWidget(self.page_container)
        outer.addWidget(self.page_scroll)

        def _btn_row(*buttons) -> QHBoxLayout:
            row = QHBoxLayout()
            row.setContentsMargins(0, 4, 0, 0)
            row.setSpacing(8)
            for b in buttons:
                row.addWidget(b)
            row.addStretch(1)
            return row

        # 1. Basic Settings Card
        basic_group = CardFrame("基础设置", "配置公司名称、默认导出路径、视图缩放与动效偏好。", show_divider=True, parent=self.content_column)
        basic_layout = QFormLayout()
        basic_layout.setContentsMargins(0, 4, 0, 0)
        basic_layout.setHorizontalSpacing(14)
        basic_layout.setVerticalSpacing(8)

        self.company_name_edit = QLineEdit(basic_group)

        self.default_export_dir_edit = QLineEdit(basic_group)
        self.export_dir_group = InputGroup(self.default_export_dir_edit, parent=basic_group)
        self.browse_export_btn = self.export_dir_group.add_addon_button("浏览…", tooltip="选择默认导出目录")

        self.app_version_edit = QLineEdit(basic_group)
        self.app_version_edit.setReadOnly(True)
        self.strict_mode_check = QCheckBox("启用严格模板版本校验", basic_group)
        self.animations_check = QCheckBox("启用界面平滑动效", basic_group)

        scale_row = QHBoxLayout()
        scale_row.setContentsMargins(0, 0, 0, 0)
        scale_row.setSpacing(8)
        self.view_scale_combo = QComboBox(basic_group)
        self.view_scale_combo.setMinimumWidth(140)
        self.view_scale_combo.addItem("自动", "auto")
        self.view_scale_combo.addItem("70%", "70%")
        self.view_scale_combo.addItem("100%", "100%")
        self.view_scale_combo.addItem("130%", "130%")
        self.apply_view_scale_btn = QPushButton("立即应用", basic_group)
        self.apply_view_scale_btn.setProperty("buttonRole", "secondary")
        scale_row.addWidget(self.view_scale_combo)
        scale_row.addWidget(self.apply_view_scale_btn)
        scale_row.addStretch(1)

        basic_layout.addRow("公司名称", self.company_name_edit)
        basic_layout.addRow("默认导出目录", self.export_dir_group)
        basic_layout.addRow("应用版本", self.app_version_edit)
        basic_layout.addRow("", self.strict_mode_check)
        basic_layout.addRow("", self.animations_check)
        basic_layout.addRow("视图缩放", scale_row)
        basic_group.content_layout.addLayout(basic_layout)

        self.save_basic_btn = QPushButton("保存基础设置", basic_group)
        self.save_basic_btn.setProperty("buttonRole", "primary")
        basic_group.footer_layout.addLayout(_btn_row(self.save_basic_btn))

        # 2. Settlement Cycle Rule Management Card (Full CRUD + High-Visibility Warning Dialog)
        self.cycle_rule_group = CardFrame(
            "结算周期规则管理",
            "支持按生效日期对结算周期规则进行查询、新增、编辑与删除；涉及规则变更均需二次警示确认。",
            show_divider=True,
            parent=self.content_column,
        )
        cycle_hint = AlertBanner(
            "安全边界：已关联历史业务数据的规则受保护不可改删；未生效的未来排期规则支持编辑或删除，所有变更均写入管理员审计日志。",
            variant="info",
            parent=self.cycle_rule_group,
        )
        self.cycle_rule_group.content_layout.addWidget(cycle_hint)

        status_form = QFormLayout()
        status_form.setContentsMargins(0, 4, 0, 0)
        status_form.setHorizontalSpacing(14)
        status_form.setVerticalSpacing(6)
        self.cycle_rule_status_label = QLabel("-", self.cycle_rule_group)
        self.cycle_rule_status_label.setProperty("pillRole", "info")
        self.cycle_rule_status_label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.cycle_rule_preview_label = QLabel("-", self.cycle_rule_group)
        self.cycle_rule_preview_label.setWordWrap(True)

        # Initial-rule quick controls (shown when initial rule is editable; kept for compatibility)
        self.initial_rule_panel = QWidget(self.cycle_rule_group)
        init_row = QHBoxLayout(self.initial_rule_panel)
        init_row.setContentsMargins(0, 0, 0, 0)
        init_row.setSpacing(8)
        self.cycle_mode_combo = QComboBox(self.initial_rule_panel)
        self.cycle_mode_combo.addItem("自然月：每月1日至月底", "calendar_month")
        self.cycle_mode_combo.addItem("自定义：每月指定日期至次月前一日", "fixed_start_day")
        self.cycle_start_day_spin = QSpinBox(self.initial_rule_panel)
        self.cycle_start_day_spin.setRange(1, 29)
        self.cycle_start_day_spin.setValue(1)
        self.cycle_start_day_spin.setMaximumWidth(96)
        self.save_cycle_rule_btn = QPushButton("保存初始规则", self.initial_rule_panel)
        self.save_cycle_rule_btn.setProperty("buttonRole", "accent")
        self.lock_cycle_rule_btn = QPushButton("确认并锁定", self.initial_rule_panel)
        self.lock_cycle_rule_btn.setProperty("buttonRole", "danger")
        init_row.addWidget(self.cycle_mode_combo, 1)
        init_row.addWidget(QLabel("起始日", self.initial_rule_panel))
        init_row.addWidget(self.cycle_start_day_spin)
        init_row.addWidget(self.save_cycle_rule_btn)
        init_row.addWidget(self.lock_cycle_rule_btn)

        status_form.addRow("当前状态", self.cycle_rule_status_label)
        status_form.addRow("近期周期预览", self.cycle_rule_preview_label)
        status_form.addRow("初始规则设置", self.initial_rule_panel)
        self.cycle_rule_group.content_layout.addLayout(status_form)
        self.cycle_rule_group.content_layout.addWidget(Separator("horizontal", self.cycle_rule_group))

        # CRUD Toolbar (Search / Refresh / Add / Edit / Delete)
        crud_bar = QHBoxLayout()
        crud_bar.setContentsMargins(0, 2, 0, 2)
        crud_bar.setSpacing(8)

        self.rule_search_group = InputGroup(parent=self.cycle_rule_group)
        self.rule_search_edit = self.rule_search_group.line_edit
        self.rule_search_edit.setPlaceholderText("搜索生效日期、周期模式或状态…")
        self.rule_search_clear_btn = self.rule_search_group.add_addon_button("×", tooltip="清空搜索")
        self.rule_search_clear_btn.hide()
        self.rule_search_clear_btn.clicked.connect(self.rule_search_edit.clear)

        self.refresh_rules_btn = QPushButton("刷新", self.cycle_rule_group)
        self.refresh_rules_btn.setProperty("buttonRole", "secondary")
        self.add_future_cycle_rule_btn = QPushButton("新增规则", self.cycle_rule_group)
        self.add_future_cycle_rule_btn.setProperty("buttonRole", "primary")
        self.edit_cycle_rule_btn = QPushButton("编辑选中", self.cycle_rule_group)
        self.edit_cycle_rule_btn.setProperty("buttonRole", "accent")
        self.delete_cycle_rule_btn = QPushButton("删除选中", self.cycle_rule_group)
        self.delete_cycle_rule_btn.setProperty("buttonRole", "danger")

        crud_bar.addWidget(self.rule_search_group, 1)
        crud_bar.addWidget(self.refresh_rules_btn)
        crud_bar.addWidget(self.add_future_cycle_rule_btn)
        crud_bar.addWidget(self.edit_cycle_rule_btn)
        crud_bar.addWidget(self.delete_cycle_rule_btn)
        self.cycle_rule_group.content_layout.addLayout(crud_bar)

        # Rules Timeline Table (Query View)
        self.cycle_rule_table = QTableWidget(0, 6, self.cycle_rule_group)
        self.cycle_rule_table.setHorizontalHeaderLabels(
            ["生效日期", "周期模式", "起始日", "规则说明", "状态", "最近更新"]
        )
        self.cycle_rule_table.setAlternatingRowColors(True)
        self.cycle_rule_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cycle_rule_table.setSelectionMode(QTableWidget.SingleSelection)
        self.cycle_rule_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cycle_rule_table.setMinimumHeight(180)
        self.cycle_rule_table.setMaximumHeight(280)
        self.cycle_rule_group.content_layout.addWidget(self.cycle_rule_table)

        # Keep hidden compatibility widgets for any external caller referencing future_* attributes
        self.future_cycle_mode_combo = QComboBox(self.cycle_rule_group)
        self.future_cycle_mode_combo.addItem("自然月：每月1日至月底", "calendar_month")
        self.future_cycle_mode_combo.addItem("自定义：每月指定日期至次月前一日", "fixed_start_day")
        self.future_cycle_mode_combo.hide()
        self.future_cycle_start_day_spin = QSpinBox(self.cycle_rule_group)
        self.future_cycle_start_day_spin.setRange(1, 28)
        self.future_cycle_start_day_spin.setValue(1)
        self.future_cycle_start_day_spin.hide()
        self.future_effective_date_edit = configure_date_edit(QDateEdit(self.cycle_rule_group))
        self.future_effective_date_edit.setDate(QDate.currentDate())
        self.future_effective_date_edit.hide()
        self.future_rule_preview_label = QLabel("", self.cycle_rule_group)
        self.future_rule_preview_label.hide()
        self.future_rule_history_label = QLabel("", self.cycle_rule_group)
        self.future_rule_history_label.hide()

        # 3. System Info Card
        info_group = CardFrame("系统信息", show_divider=True, parent=self.content_column)
        info_layout = QFormLayout()
        info_layout.setContentsMargins(0, 4, 0, 0)
        info_layout.setHorizontalSpacing(14)
        info_layout.setVerticalSpacing(6)
        self.db_path_label = QLabel(self.db_path, info_group)
        self.db_path_label.setWordWrap(True)
        self.current_template_label = QLabel("-", info_group)
        self.schema_version_label = QLabel("-", info_group)
        self.rules_version_label = QLabel("-", info_group)
        info_layout.addRow("数据库路径", self.db_path_label)
        info_layout.addRow("当前模板版本", self.current_template_label)
        info_layout.addRow("Schema版本", self.schema_version_label)
        info_layout.addRow("业务规则版本", self.rules_version_label)
        info_group.content_layout.addLayout(info_layout)

        # 4. Admin Password Card
        password_group = CardFrame("管理员密码", show_divider=True, parent=self.content_column)
        password_layout = QFormLayout()
        password_layout.setContentsMargins(0, 4, 0, 0)
        password_layout.setHorizontalSpacing(14)
        password_layout.setVerticalSpacing(8)

        self.username_edit = QLineEdit("admin", password_group)
        self.old_password_edit = QLineEdit(password_group)
        self.old_password_edit.setEchoMode(QLineEdit.Password)
        self.new_password_edit = QLineEdit(password_group)
        self.new_password_edit.setEchoMode(QLineEdit.Password)
        self.confirm_password_edit = QLineEdit(password_group)
        self.confirm_password_edit.setEchoMode(QLineEdit.Password)
        self.change_pwd_btn = QPushButton("修改密码", password_group)
        self.change_pwd_btn.setProperty("buttonRole", "primary")

        password_layout.addRow("用户名", self.username_edit)
        password_layout.addRow("旧密码", self.old_password_edit)
        password_layout.addRow("新密码", self.new_password_edit)
        password_layout.addRow("确认新密码", self.confirm_password_edit)
        password_group.content_layout.addLayout(password_layout)
        password_group.footer_layout.addLayout(_btn_row(self.change_pwd_btn))

        root.addWidget(basic_group)
        root.addWidget(self.cycle_rule_group)
        root.addWidget(info_group)
        root.addWidget(password_group)
        root.addStretch(1)

        self.browse_export_btn.clicked.connect(self.on_browse_export_dir)
        self.save_basic_btn.clicked.connect(self.on_save_basic)
        self.change_pwd_btn.clicked.connect(self.on_change_password)
        self.apply_view_scale_btn.clicked.connect(self.on_apply_view_scale)
        self.cycle_mode_combo.currentIndexChanged.connect(self.on_cycle_mode_changed)
        self.cycle_start_day_spin.valueChanged.connect(self._refresh_cycle_rule_preview)
        self.save_cycle_rule_btn.clicked.connect(self.on_save_cycle_rule)
        self.lock_cycle_rule_btn.clicked.connect(self.on_lock_cycle_rule)
        self.rule_search_edit.textChanged.connect(self._on_rule_search_changed)
        self.refresh_rules_btn.clicked.connect(self._load_cycle_rule)
        self.add_future_cycle_rule_btn.clicked.connect(self.on_add_future_cycle_rule)
        self.edit_cycle_rule_btn.clicked.connect(self.on_edit_selected_cycle_rule)
        self.delete_cycle_rule_btn.clicked.connect(self.on_delete_selected_cycle_rule)
        self.cycle_rule_table.itemSelectionChanged.connect(self._sync_rule_crud_buttons)
        self.cycle_rule_table.itemDoubleClicked.connect(lambda *_: self.on_edit_selected_cycle_rule())

    def load_settings(self) -> None:
        self.company_name_edit.setText(self.settings_service.get("company_name", "示例公司"))
        self.default_export_dir_edit.setText(self.settings_service.get("default_export_dir", ""))
        self.app_version_edit.setText(APP_VERSION)
        self.strict_mode_check.setChecked(self.settings_service.is_strict_template_mode())
        self.animations_check.setChecked(self.settings_service.is_ui_animations_enabled())
        mode = self.view_scale_service.get_mode()
        index = self.view_scale_combo.findData(mode)
        if index < 0:
            index = self.view_scale_combo.findData("auto")
        self.view_scale_combo.setCurrentIndex(max(0, index))
        self.current_template_label.setText(self.template_service.get_active_template_version())
        self.schema_version_label.setText(self.settings_service.get_schema_version() or "-")
        self.rules_version_label.setText(self.settings_service.get_business_rules_version() or "-")
        self._load_cycle_rule()

    def _operator(self) -> str:
        return str(self.operator_getter() or "admin")

    @staticmethod
    def _mode_display(mode: str, start_day: int) -> str:
        if mode == "calendar_month":
            return "自然月（每月1日至月底）"
        if mode == "legacy_29":
            return "历史兼容（每月29日至次月28日）"
        return f"自定义固定起始日（每月{int(start_day)}日）"

    def _next_allowed_future_min_date(self, status: dict, *, exclude_rule_id: int | None = None) -> QDate:
        min_date = QDate(1900, 1, 2)
        latest_business_date = str(status.get("latest_business_date", "") or "")
        if latest_business_date:
            latest = QDate.fromString(latest_business_date, "yyyy-MM-dd")
            if latest.isValid() and latest.addDays(1) > min_date:
                min_date = latest.addDays(1)
        if exclude_rule_id is None:
            for item in status.get("rules", []) or []:
                eff_str = str(item.get("effective_from", "") or "").strip()
                if eff_str and eff_str != "1900-01-01":
                    eff_qdate = QDate.fromString(eff_str, "yyyy-MM-dd")
                    if eff_qdate.isValid() and eff_qdate.addDays(1) > min_date:
                        min_date = eff_qdate.addDays(1)
        return min_date

    def _load_cycle_rule(self) -> None:
        if self.settlement_cycle_service is None:
            self.cycle_rule_group.setVisible(False)
            return

        status = self.settlement_cycle_service.get_rule_status()
        mode = str(status.get("rule_mode", "calendar_month") or "calendar_month")
        self.cycle_mode_combo.blockSignals(True)
        try:
            if mode == "legacy_29":
                self.cycle_mode_combo.clear()
                self.cycle_mode_combo.addItem("历史兼容：每月29日至次月28日", "legacy_29")
                self.cycle_mode_combo.addItem("自然月：每月1日至月底", "calendar_month")
                self.cycle_mode_combo.addItem("自定义：每月指定日期至次月前一日", "fixed_start_day")
            elif self.cycle_mode_combo.count() == 1:
                self.cycle_mode_combo.addItem("自然月：每月1日至月底", "calendar_month")
                self.cycle_mode_combo.addItem("自定义：每月指定日期至次月前一日", "fixed_start_day")
            index = self.cycle_mode_combo.findData(mode)
            self.cycle_mode_combo.setCurrentIndex(max(0, index))
        finally:
            self.cycle_mode_combo.blockSignals(False)

        self.cycle_start_day_spin.blockSignals(True)
        try:
            self.cycle_start_day_spin.setMaximum(29 if mode == "legacy_29" else 28)
            self.cycle_start_day_spin.setValue(int(status.get("start_day", 1) or 1))
        finally:
            self.cycle_start_day_spin.blockSignals(False)

        locked = bool(status.get("is_locked", False))
        has_business_data = bool(status.get("has_business_data", False))
        editable = bool(status.get("is_editable", False))
        label = str(status.get("label", "-") or "-")
        if locked:
            state_text = "已锁定：{}".format(label)
        elif has_business_data:
            state_text = "已有业务数据，规则已受保护：{}".format(label)
        else:
            state_text = "待确认：{}".format(label)
        self.cycle_rule_status_label.setText(state_text)
        self.cycle_mode_combo.setEnabled(editable and mode != "legacy_29")
        self.cycle_start_day_spin.setEnabled(editable and mode == "fixed_start_day")
        self.save_cycle_rule_btn.setEnabled(editable and mode != "legacy_29")
        self.lock_cycle_rule_btn.setEnabled(editable and mode != "legacy_29")

        self.future_effective_date_edit.setMinimumDate(self._next_allowed_future_min_date(status))
        self._refresh_cycle_rule_preview()
        self._refresh_rule_table()

    def _on_rule_search_changed(self, text: str) -> None:
        self.rule_search_clear_btn.setVisible(bool(text.strip()))
        self._refresh_rule_table()

    def _refresh_rule_table(self) -> None:
        if self.settlement_cycle_service is None:
            return
        keyword = self.rule_search_edit.text().strip()
        records = self.settlement_cycle_service.list_rule_records(keyword=keyword)
        self._rule_records = records
        mode_names = {
            "calendar_month": "自然月",
            "fixed_start_day": "自定义起始日",
            "legacy_29": "历史兼容(29日)",
        }
        with batch_table_update(self.cycle_rule_table):
            self.cycle_rule_table.setRowCount(len(records))
            for row_idx, rec in enumerate(records):
                updated_info = rec.get("updated_by") or "-"
                if rec.get("updated_at"):
                    updated_info = f"{updated_info} · {str(rec['updated_at'])[:16].replace('T', ' ')}"
                values = [
                    str(rec.get("effective_from", "")),
                    mode_names.get(str(rec.get("rule_mode", "")), str(rec.get("rule_mode", ""))),
                    f"每月 {int(rec.get('start_day', 1))} 日",
                    str(rec.get("label", "")),
                    str(rec.get("status_text", "")),
                    updated_info,
                ]
                for col_idx, val in enumerate(values):
                    item = QTableWidgetItem(val)
                    if col_idx == 0:
                        item.setData(Qt.UserRole, int(rec["id"]))
                        item.setTextAlignment(Qt.AlignCenter)
                    elif col_idx in (1, 2):
                        item.setTextAlignment(Qt.AlignCenter)
                    elif col_idx == 4:
                        if rec.get("can_delete"):
                            item.setForeground(QColor(SUCCESS_FG))
                        elif rec.get("can_edit"):
                            item.setForeground(QColor(WARNING_FG))
                        elif rec.get("is_current"):
                            item.setForeground(QColor(INFO_FG))
                        else:
                            item.setForeground(QColor(FG_MUTED))
                    self.cycle_rule_table.setItem(row_idx, col_idx, item)
            fit_table_columns(
                self.cycle_rule_table,
                min_width=86,
                max_width=280,
                padding=28,
                stretch_columns=(3,),
            )
        self._sync_rule_crud_buttons()

    def _selected_rule_record(self) -> dict[str, Any] | None:
        row = self.cycle_rule_table.currentRow()
        if row < 0 or row >= len(self._rule_records):
            return None
        return self._rule_records[row]

    def _sync_rule_crud_buttons(self) -> None:
        rec = self._selected_rule_record()
        self.edit_cycle_rule_btn.setEnabled(bool(rec and rec.get("can_edit")))
        self.delete_cycle_rule_btn.setEnabled(bool(rec and rec.get("can_delete")))

    def _confirm_cycle_rule_change(
        self,
        *,
        title: str,
        action_summary: str,
        detail_lines: list[tuple[str, str]],
        impact_warning: str,
        confirm_text: str = "确认执行变更",
        danger: bool = False,
    ) -> bool:
        dlg = _CycleRuleWarningDialog(
            title=title,
            action_summary=action_summary,
            detail_lines=detail_lines,
            impact_warning=impact_warning,
            confirm_text=confirm_text,
            danger=danger,
            parent=self,
        )
        return dialog_exec(dlg) == QDialog.Accepted

    def on_add_future_cycle_rule(self) -> None:
        if self.settlement_cycle_service is None:
            return
        status = self.settlement_cycle_service.get_rule_status()
        min_date = self._next_allowed_future_min_date(status)
        edit_dlg = _CycleRuleEditDialog(
            is_edit=False,
            is_baseline=False,
            min_date=min_date,
            initial_mode="calendar_month",
            initial_start_day=1,
            parent=self,
        )
        if dialog_exec(edit_dlg) != QDialog.Accepted:
            return
        mode, start_day, effective_from = edit_dlg.values()
        confirmed = self._confirm_cycle_rule_change(
            title="重要操作警示：新增结算周期规则",
            action_summary="结算周期规则属于核心统计口径，请再次核对即将新增的规则信息。",
            detail_lines=[
                ("操作类型", "新增未来结算周期规则"),
                ("新周期模式", self._mode_display(mode, start_day)),
                ("生效日期", f"{effective_from}（自该日起启用新周期边界）"),
                ("操作管理员", self._operator()),
            ],
            impact_warning="历史日报、历史周目标与历史统计不会重算；生效日期之后的新数据将严格按新周期规则归集与预警。",
            confirm_text="确认新增规则",
            danger=False,
        )
        if not confirmed:
            return
        ok, message, _status = self.settlement_cycle_service.schedule_successor_rule(
            rule_mode=mode,
            start_day=start_day,
            effective_from=effective_from,
            operator=self._operator(),
        )
        if not ok:
            QMessageBox.warning(self, "无法新增", message)
            self._load_cycle_rule()
            return
        show_window_toast(self, message, "success")
        self._load_cycle_rule()
        self.settlement_cycle_rule_changed.emit()

    def on_edit_selected_cycle_rule(self) -> None:
        if self.settlement_cycle_service is None:
            return
        rec = self._selected_rule_record()
        if rec is None:
            QMessageBox.information(self, "提示", "请先在规则列表中选择一条规则")
            return
        if not rec.get("can_edit"):
            QMessageBox.warning(
                self,
                "规则受保护",
                f"规则「{rec.get('effective_from')} · {rec.get('label')}」状态为【{rec.get('status_text')}】，"
                "为防止破坏历史业务报表口径，不允许直接修改。",
            )
            return

        status = self.settlement_cycle_service.get_rule_status()
        min_date = self._next_allowed_future_min_date(status, exclude_rule_id=int(rec["id"]))
        edit_dlg = _CycleRuleEditDialog(
            is_edit=True,
            is_baseline=bool(rec.get("is_baseline")),
            min_date=min_date,
            initial_mode=str(rec.get("rule_mode", "calendar_month")),
            initial_start_day=int(rec.get("start_day", 1)),
            initial_effective_from=str(rec.get("effective_from", "")),
            parent=self,
        )
        if dialog_exec(edit_dlg) != QDialog.Accepted:
            return

        new_mode, new_start_day, new_effective = edit_dlg.values()
        old_desc = f"{rec.get('effective_from')} 起 · {self._mode_display(str(rec.get('rule_mode')), int(rec.get('start_day', 1)))}"
        new_desc = f"{new_effective} 起 · {self._mode_display(new_mode, new_start_day)}"
        confirmed = self._confirm_cycle_rule_change(
            title="重要操作警示：修改结算周期规则",
            action_summary="即将修改结算周期规则，请仔细对比变更前后的核心信息。",
            detail_lines=[
                ("操作类型", "修改结算周期规则"),
                ("原规则信息", old_desc),
                ("修改后信息", new_desc),
                ("操作管理员", self._operator()),
            ],
            impact_warning="修改周期规则将影响对应生效日期后的所有结算周期边界、周目标分段与目标进度计算，请确认无误后再提交。",
            confirm_text="确认保存修改",
            danger=False,
        )
        if not confirmed:
            return

        ok, message, _status = self.settlement_cycle_service.update_rule_by_id(
            rule_id=int(rec["id"]),
            rule_mode=new_mode,
            start_day=new_start_day,
            effective_from=new_effective,
            operator=self._operator(),
        )
        if not ok:
            QMessageBox.warning(self, "修改失败", message)
            self._load_cycle_rule()
            return
        show_window_toast(self, message, "success")
        self._load_cycle_rule()
        self.settlement_cycle_rule_changed.emit()

    def on_delete_selected_cycle_rule(self) -> None:
        if self.settlement_cycle_service is None:
            return
        rec = self._selected_rule_record()
        if rec is None:
            QMessageBox.information(self, "提示", "请先在规则列表中选择一条规则")
            return
        if not rec.get("can_delete"):
            QMessageBox.warning(
                self,
                "无法删除",
                f"规则「{rec.get('effective_from')} · {rec.get('label')}」状态为【{rec.get('status_text')}】，"
                "基线规则或已关联历史数据的规则不可删除。",
            )
            return

        confirmed = self._confirm_cycle_rule_change(
            title="高危操作警示：删除结算周期规则",
            action_summary="您即将永久删除一条未来排期的结算周期规则，删除后不可恢复。",
            detail_lines=[
                ("操作类型", "删除未来排期规则"),
                ("待删除规则", f"{rec.get('effective_from')} 起 · {rec.get('label')}"),
                ("规则标识", str(rec.get("rule_key", ""))),
                ("操作管理员", self._operator()),
            ],
            impact_warning="删除后，该生效日期区间将回退沿用前一条结算周期规则，操作将被记录至管理员操作日志。",
            confirm_text="确认永久删除",
            danger=True,
        )
        if not confirmed:
            return

        ok, message, _status = self.settlement_cycle_service.delete_rule_by_id(
            rule_id=int(rec["id"]),
            operator=self._operator(),
        )
        if not ok:
            QMessageBox.warning(self, "删除失败", message)
            self._load_cycle_rule()
            return
        show_window_toast(self, message, "success")
        self._load_cycle_rule()
        self.settlement_cycle_rule_changed.emit()

    def on_cycle_mode_changed(self, *_args) -> None:
        mode = str(self.cycle_mode_combo.currentData() or "calendar_month")
        if mode == "calendar_month":
            self.cycle_start_day_spin.setValue(1)
        status = self.settlement_cycle_service.get_rule_status() if self.settlement_cycle_service else {}
        self.cycle_start_day_spin.setEnabled(mode == "fixed_start_day" and bool(status.get("is_editable", False)))
        self._refresh_cycle_rule_preview()

    def _refresh_cycle_rule_preview(self, *_args) -> None:
        if self.settlement_cycle_service is None:
            return
        mode = str(self.cycle_mode_combo.currentData() or "calendar_month")
        start_day = int(self.cycle_start_day_spin.value())
        status = self.settlement_cycle_service.get_rule_status()
        is_editable = bool(status.get("is_editable", False))
        try:
            if mode == "legacy_29" or not is_editable:
                preview = self.settlement_cycle_service.preview_cycles(date.today(), 3)
            else:
                from app.utils.date_utils import normalize_settlement_cycle_rule, settlement_cycle_for_date

                candidate = normalize_settlement_cycle_rule({"rule_mode": mode, "start_day": start_day})
                current = settlement_cycle_for_date(date.today(), candidate)
                preview = []
                for _index in range(3):
                    preview.append(
                        {
                            "cycle_code": current.code,
                            "start_date": current.start.isoformat(),
                            "end_date": current.end_inclusive.isoformat(),
                        }
                    )
                    current = settlement_cycle_for_date(current.end_exclusive, candidate)
            text = "； ".join(
                "{}（{} ~ {}）".format(item["cycle_code"], item["start_date"], item["end_date"])
                for item in preview
            )
        except (TypeError, ValueError):
            text = "请输入有效的周期起始日"
        self.cycle_rule_preview_label.setText(text)

    def on_save_cycle_rule(self) -> None:
        if self.settlement_cycle_service is None:
            return
        mode = str(self.cycle_mode_combo.currentData() or "calendar_month")
        start_day = int(self.cycle_start_day_spin.value())
        status = self.settlement_cycle_service.get_rule_status()
        confirmed = self._confirm_cycle_rule_change(
            title="重要操作警示：保存初始结算周期规则",
            action_summary="即将更新系统初始结算周期规则，请核对以下信息。",
            detail_lines=[
                ("原规则", str(status.get("label", "-"))),
                ("修改后规则", self._mode_display(mode, start_day)),
                ("周期预览", self.cycle_rule_preview_label.text()),
                ("操作管理员", self._operator()),
            ],
            impact_warning="一旦录入业务数据或执行锁定，初始规则将受到保护不可直接更改。",
            confirm_text="确认保存规则",
            danger=False,
        )
        if not confirmed:
            return
        ok, message, _status = self.settlement_cycle_service.update_initial_rule(
            mode,
            start_day,
            self._operator(),
        )
        if not ok:
            QMessageBox.warning(self, "无法保存", message)
            self._load_cycle_rule()
            return
        show_window_toast(self, message, "success")
        self._load_cycle_rule()
        self.settlement_cycle_rule_changed.emit()

    def on_lock_cycle_rule(self) -> None:
        if self.settlement_cycle_service is None:
            return
        status = self.settlement_cycle_service.get_rule_status()
        confirmed = self._confirm_cycle_rule_change(
            title="高危操作警示：确认并锁定周期规则",
            action_summary="锁定操作不可逆，锁定后初始周期规则将永久冻结。",
            detail_lines=[
                ("即将锁定规则", str(status.get("label", "-"))),
                ("周期预览", self.cycle_rule_preview_label.text()),
                ("操作管理员", self._operator()),
            ],
            impact_warning="锁定后不能直接修改初始结算周期规则，后续如需切换周期只能通过「新增规则」按未来生效日期排期。",
            confirm_text="确认永久锁定",
            danger=True,
        )
        if not confirmed:
            return
        ok, message, _status = self.settlement_cycle_service.lock_active_rule(self._operator())
        if ok:
            show_window_toast(self, message, "success")
            self._load_cycle_rule()
            self.settlement_cycle_rule_changed.emit()
        else:
            QMessageBox.warning(self, "锁定失败", message)

    def on_browse_export_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self,
            "选择默认导出目录",
            self.default_export_dir_edit.text().strip() or str(Path.cwd()),
        )
        if path:
            self.default_export_dir_edit.setText(path)

    def on_save_basic(self) -> None:
        self.settings_service.save_basic_settings(
            company_name=self.company_name_edit.text().strip(),
            default_export_dir=self.default_export_dir_edit.text().strip(),
        )
        self.settings_service.set_view_scale_mode(str(self.view_scale_combo.currentData() or "auto"))
        self.settings_service.set_strict_template_mode(self.strict_mode_check.isChecked())
        self.settings_service.set_ui_animations_enabled(self.animations_check.isChecked())
        show_window_toast(self, "基础设置已保存", "success")

    def on_apply_view_scale(self) -> None:
        mode = str(self.view_scale_combo.currentData() or "auto")
        self.view_scale_changed.emit(mode)
        show_window_toast(self, "视图缩放已应用", "success")

    def on_change_password(self) -> None:
        username = self.username_edit.text().strip()
        old_pwd = self.old_password_edit.text()
        new_pwd = self.new_password_edit.text()
        confirm_pwd = self.confirm_password_edit.text()

        if new_pwd != confirm_pwd:
            QMessageBox.warning(self, "提示", "两次输入的新密码不一致")
            return

        ok, message = self.auth_service.change_password(username, old_pwd, new_pwd)
        if ok:
            show_window_toast(self, message, "success")
            self.old_password_edit.clear()
            self.new_password_edit.clear()
            self.confirm_password_edit.clear()
        else:
            QMessageBox.warning(self, "修改失败", message)

    def apply_view_scale(self, factor: float) -> None:
        fit_table_columns(
            self.cycle_rule_table,
            min_width=86,
            max_width=280,
            padding=28,
            stretch_columns=(3,),
        )
