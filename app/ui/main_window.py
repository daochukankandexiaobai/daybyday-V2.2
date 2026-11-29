from __future__ import annotations

from datetime import date, datetime, time, timedelta

from app import APP_VERSION
from app.utils.qt_compat import (
    QAction,
    QApplication,
    QHBoxLayout,
    QIcon,
    QKeySequence,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPixmap,
    QPushButton,
    QShortcut,
    QSize,
    QSizePolicy,
    QStatusBar,
    QTabWidget,
    QTimer,
    Qt,
    QVBoxLayout,
    QWidget,
    dialog_exec,
)

from app.ui.layout_profile import LayoutProfile
from app.ui.login_dialog import LoginDialog
from app.ui.motion import finish_widget_motion, is_motion_enabled
from app.ui.primitives import repolish
from app.ui.tabs.admin_action_logs_tab import AdminActionLogsTab
from app.ui.tabs.admin_center_tab import AdminCenterTab
from app.ui.tabs.admin_team_manage_tab import AdminTeamManageTab
from app.ui.tabs.analysis_tab import AnalysisTab
from app.ui.tabs.conflict_tab import ConflictTab
from app.ui.tabs.entry_tab import EntryTab
from app.ui.tabs.export_tab import ExportTab
from app.ui.tabs.field_report_config_tab import FieldReportConfigTab
from app.ui.tabs.import_tab import ImportTab
from app.ui.tabs.legacy_migration_tab import LegacyMigrationTab
from app.ui.tabs.local_data_manage_tab import LocalDataManageTab
from app.ui.tabs.logs_tab import LogsTab
from app.ui.tabs.missing_check_tab import MissingCheckTab
from app.ui.tabs.preview_tab import PreviewTab
from app.ui.tabs.query_tab import QueryTab
from app.ui.tabs.settings_tab import SettingsTab
from app.ui.tabs.summary_tab import SummaryTab
from app.ui.tabs.team_setup_tab import TeamSetupTab
from app.ui.tabs.template_tab import TemplateTab
from app.ui.theme import apply_calendar_styles, build_app_stylesheet
from app.ui.ui_adaptive import UIAdaptiveCoordinator
from app.ui.widgets.page_transition import play_page_transition
from app.ui.widgets.sliding_tab_bar import SlidingTabBar
from app.ui.widgets.smooth_scroll import install_smooth_scroll
from app.ui.widgets.toast import ToastManager
from app.utils.date_utils import settlement_cycle_rule_label
from app.utils.paths import brand_logo_path


class _HeaderCornerWidget(QWidget):
    """Corner widget whose sizeHint height matches the unified QTabBar height so Qt5 places it at y=0."""

    def __init__(self, target_height: int = 50, parent=None) -> None:
        super().__init__(parent)
        self._target_height = max(44, int(target_height))
        self.setFixedHeight(self._target_height)

    def set_target_height(self, height: int) -> None:
        self._target_height = max(44, int(height))
        self.setFixedHeight(self._target_height)
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        base = super().sizeHint()
        return QSize(base.width(), self._target_height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        base = super().minimumSizeHint()
        return QSize(base.width(), self._target_height)


class MainWindow(QMainWindow):
    def __init__(self, services: dict, db_path: str, parent=None) -> None:
        super().__init__(parent)
        self.services = services
        self.db_path = db_path
        self.admin_unlocked = False
        self.admin_username = ""
        self.view_scale_service = self.services["view_scale_service"]
        self.ui_scale_manager = self.services["ui_scale_manager"]
        self.view_actions: dict[str, QAction] = {}
        self.ui_adaptive = UIAdaptiveCoordinator(self)
        self._layout_profile: LayoutProfile | None = None

        self._ui_animations_enabled = self.services["settings_service"].is_ui_animations_enabled()
        self.setProperty("_ui_animations_enabled", self._ui_animations_enabled)
        self._resize_debounce_timer = QTimer(self)
        self._resize_debounce_timer.setSingleShot(True)
        self._resize_debounce_timer.setInterval(80)
        self._resize_debounce_timer.timeout.connect(lambda: self._apply_layout_profile(force=False))

        self.setWindowTitle(f"day by day V{APP_VERSION}")
        self.resize(1366, 768)
        self.setProperty("_view_scale_factor", float(self.services["settings_service"].get_view_scale_factor() or 1.0))

        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("mainTabs")
        self.tabs.setAttribute(Qt.WA_StyledBackground, True)
        self.tabs.setTabBar(SlidingTabBar(self.tabs))
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setElideMode(Qt.ElideNone)
        tab_bar = self.tabs.tabBar()
        tab_bar.setObjectName("mainNavTabBar")
        tab_bar.setUsesScrollButtons(False)
        tab_bar.setExpanding(False)
        tab_bar.setElideMode(Qt.ElideNone)
        tab_bar.setDrawBase(False)
        tab_bar.setDocumentMode(True)

        self.header_left = self._build_header_left()
        self.header_right = self._build_header_right()
        self.tabs.setCornerWidget(self.header_left, Qt.TopLeftCorner)
        self.tabs.setCornerWidget(self.header_right, Qt.TopRightCorner)

        self.central = QWidget(self)
        self.central_layout = QVBoxLayout(self.central)
        self.central_layout.setContentsMargins(0, 0, 0, 0)
        self.central_layout.setSpacing(0)
        self.central_layout.addWidget(self.tabs, 1)
        self.setCentralWidget(self.central)

        self.status = QStatusBar(self)
        self.status.setSizeGripEnabled(False)
        self.status_meta_label = QLabel("", self)
        self.status_meta_label.setObjectName("statusText")
        self.status.addPermanentWidget(self.status_meta_label)
        self.setStatusBar(self.status)

        self.toast_manager = ToastManager(self)
        self._apply_window_branding()
        self._build_tabs()
        self._build_menu()
        self.menuBar().setVisible(False)
        for index in range(7):
            shortcut = QShortcut(QKeySequence("Ctrl+{}".format(index + 1)), self)
            shortcut.activated.connect(lambda i=index: self._switch_shortcut(i))
        self._refresh_admin_status()

        self._install_smooth_scrolling()

        self.apply_view_scale(self.view_scale_service.get_mode(), persist_mode=False)
        self._apply_layout_profile(force=True)

    def _install_smooth_scrolling(self) -> None:
        targets = (
            self.entry_tab.table,
            self.preview_tab.table,
            self.query_tab.table,
            self.team_setup_tab.member_table,
            self.team_setup_tab.team_list,
            self.settings_tab.page_scroll,
            self.summary_tab.table,
            self.admin_team_manage_tab.member_table,
        )
        for widget in targets:
            install_smooth_scroll(widget)

    def _build_header_left(self) -> QWidget:
        container = _HeaderCornerWidget(50, self.tabs)
        container.setObjectName("headerCornerLeft")
        container.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        row = QHBoxLayout(container)
        row.setContentsMargins(12, 0, 8, 0)
        row.setSpacing(6)
        row.setAlignment(Qt.AlignVCenter)

        self.brand_logo = QLabel(container)
        self.brand_logo.setObjectName("brandLogo")
        self.brand_logo.setFixedSize(24, 24)
        self.brand_logo.setAlignment(Qt.AlignCenter)

        self.brand_title = QLabel("银税日报", container)
        self.brand_title.setObjectName("brandTitle")
        self.brand_title.setAlignment(Qt.AlignVCenter)

        self.mode_badge = QLabel("管理员 · admin", container)
        self.mode_badge.setProperty("pillRole", "primary")
        self.mode_badge.setAlignment(Qt.AlignCenter)
        self.mode_badge.hide()

        row.addWidget(self.brand_logo, 0, Qt.AlignVCenter)
        row.addWidget(self.brand_title, 0, Qt.AlignVCenter)
        row.addWidget(self.mode_badge, 0, Qt.AlignVCenter)
        return container

    def _build_header_right(self) -> QWidget:
        container = _HeaderCornerWidget(50, self.tabs)
        container.setObjectName("headerCornerRight")
        container.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        row = QHBoxLayout(container)
        row.setContentsMargins(6, 0, 12, 0)
        row.setSpacing(6)
        row.setAlignment(Qt.AlignVCenter)

        self.cycle_badge = QPushButton(container)
        self.cycle_badge.setProperty("pillRole", "neutral")
        self.cycle_badge.setProperty("_skip_scale_min_height", True)
        self.cycle_badge.setAccessibleName("当前结算周期")
        self.cycle_badge.clicked.connect(self._open_cycle_settings)
        row.addWidget(self.cycle_badge, 0, Qt.AlignVCenter)

        self._cycle_timer = QTimer(self)
        self._cycle_timer.setSingleShot(True)
        self._cycle_timer.timeout.connect(self._refresh_cycle_badge)
        self._refresh_cycle_badge()

        self.view_menu_button = QPushButton("自动", container)
        self.view_menu_button.setProperty("buttonRole", "secondary")
        self.view_menu_button.setProperty("buttonSize", "sm")
        self.view_menu_button.setProperty("_skip_scale_min_height", True)
        self.view_menu_button.setFixedHeight(30)
        self.view_menu_button.setMinimumWidth(72)
        self.view_menu_button.setAccessibleName("视图缩放与动效")
        self.view_menu_button.setToolTip("切换界面缩放比例与平滑动效")
        row.addWidget(self.view_menu_button, 0, Qt.AlignVCenter)

        self.admin_button = QPushButton("管理员登录", container)
        self.admin_button.setProperty("buttonRole", "secondary")
        self.admin_button.setProperty("buttonSize", "sm")
        self.admin_button.setProperty("_skip_scale_min_height", True)
        self.admin_button.setFixedHeight(30)
        self.admin_button.clicked.connect(self._toggle_admin)
        row.addWidget(self.admin_button, 0, Qt.AlignVCenter)
        return container

    def _refresh_cycle_badge(self) -> None:
        service = self.services.get("settlement_cycle_service")
        if service is None:
            self.cycle_badge.hide()
            return
        today = date.today()
        cycle = service.cycle_for_date(today)
        rule = settlement_cycle_rule_label(service.get_rule_for_date(today))
        cycle_text = cycle.code if str(cycle.code).endswith("期") else f"{cycle.code}期"
        self.cycle_badge.setText(cycle_text)
        tip_suffix = "\n点击前往周期规则设置" if self.admin_unlocked else ""
        self.cycle_badge.setToolTip("{}\n{} 至 {}{}".format(rule, cycle.start, cycle.end_inclusive, tip_suffix))
        tomorrow = datetime.combine(today + timedelta(days=1), time.min)
        self._cycle_timer.start(max(1000, int((tomorrow - datetime.now()).total_seconds() * 1000) + 100))

    def _open_cycle_settings(self) -> None:
        if self.admin_unlocked:
            self.tabs.setCurrentWidget(self.admin_center)
            self.admin_center.select_page(self.settings_tab)
            self.settings_tab.page_scroll.ensureWidgetVisible(self.settings_tab.cycle_mode_combo)

    def _toggle_admin(self) -> None:
        if self.admin_unlocked:
            self.lock_admin_tabs()
        else:
            self.on_admin_login()

    def _apply_window_branding(self) -> None:
        logo_path = brand_logo_path()
        if not logo_path.exists():
            return

        icon = QIcon(str(logo_path))
        self.setWindowIcon(icon)
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)

        pixmap = QPixmap(str(logo_path))
        if pixmap.isNull():
            return
        self._refresh_brand_logo(24)

    def _refresh_brand_logo(self, side: int) -> None:
        logo_path = brand_logo_path()
        if not logo_path.exists():
            self.brand_logo.clear()
            return
        pixmap = QPixmap(str(logo_path))
        if pixmap.isNull():
            self.brand_logo.clear()
            return
        side_px = max(20, min(28, int(side)))
        self.brand_logo.setFixedSize(side_px, side_px)
        scaled = pixmap.scaled(side_px - 2, side_px - 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.brand_logo.setPixmap(scaled)

    def _switch_shortcut(self, index):
        if index < self.tabs.count():
            self.tabs.setCurrentIndex(index)

    def show_toast(self, message, level="info", duration_ms=3000, action_text="", action_callback=None):
        return self.toast_manager.show(message, level, duration_ms, action_text, action_callback)

    def set_motion_enabled(self, enabled):
        enabled = bool(enabled)
        self.services["settings_service"].set_ui_animations_enabled(enabled)
        self._ui_animations_enabled = enabled
        self.setProperty("_ui_animations_enabled", enabled)
        blocked = self.motion_action.blockSignals(True)
        try:
            self.motion_action.setChecked(enabled)
        finally:
            self.motion_action.blockSignals(blocked)
        setting = getattr(self.settings_tab, "animations_check", None)
        if setting is not None:
            blocked = setting.blockSignals(True)
            try:
                setting.setChecked(enabled)
            finally:
                setting.blockSignals(blocked)
        if not enabled:
            self.toast_manager.finish_transitions()
            self.admin_center.finish_transition()
            for widget in self.findChildren(QWidget):
                finish_widget_motion(widget)
                if isinstance(widget, SlidingTabBar):
                    widget.finish_transition()

    def _build_tabs(self) -> None:
        self.team_setup_tab = TeamSetupTab(
            self.services["team_service"],
            weekly_target_service=self.services.get("weekly_target_service"),
            admin_team_service=self.services["admin_team_service"],
            operator_getter=self.get_admin_operator,
            settlement_cycle_service=self.services.get("settlement_cycle_service"),
        )
        self.entry_tab = EntryTab(self.services["record_service"], self.services["team_service"])
        self.preview_tab = PreviewTab(
            self.services["record_service"],
            self.services["team_service"],
            self.services["settings_service"],
            self.services["report_image_service"],
            target_alert_service=self.services.get("target_alert_service"),
            star_customer_alert_service=self.services.get("star_customer_alert_service"),
        )
        self.query_tab = QueryTab(
            self.services["record_service"],
            self.services["team_service"],
            self.services["analytics_service"],
            target_alert_service=self.services.get("target_alert_service"),
            star_customer_alert_service=self.services.get("star_customer_alert_service"),
            settings_service=self.services.get("settings_service"),
            report_image_service=self.services.get("report_image_service"),
        )
        self.analysis_tab = AnalysisTab(
            self.services["record_service"],
            self.services["team_service"],
            self.services["analytics_service"],
        )
        self.export_tab = ExportTab(
            self.services["export_service"],
            self.services["settings_service"],
            self.services["team_service"],
        )

        self.import_tab = ImportTab(self.services["import_service"])
        self.legacy_migration_tab = LegacyMigrationTab(
            self.services["legacy_migration_service"],
            operator_getter=self.get_admin_operator,
        )
        self.conflict_tab = ConflictTab(self.services["import_service"])
        self.missing_check_tab = MissingCheckTab(self.services["import_service"], self.services["settings_service"])
        self.summary_tab = SummaryTab(
            self.services["summary_service"],
            self.services["excel_service"],
            self.services["settings_service"],
        )
        self.template_tab = TemplateTab(self.services["template_service"])
        self.settings_tab = SettingsTab(
            self.services["settings_service"],
            self.services["auth_service"],
            self.services["template_service"],
            self.services["view_scale_service"],
            db_path=self.db_path,
            settlement_cycle_service=self.services.get("settlement_cycle_service"),
            operator_getter=self.get_admin_operator,
        )
        self.logs_tab = LogsTab(self.services["import_service"])
        self.admin_team_manage_tab = AdminTeamManageTab(
            admin_team_service=self.services["admin_team_service"],
            team_service=self.services["team_service"],
            operator_getter=self.get_admin_operator,
            settlement_cycle_service=self.services.get("settlement_cycle_service"),
            weekly_target_service=self.services.get("weekly_target_service"),
        )
        self.local_data_manage_tab = LocalDataManageTab(
            admin_data_service=self.services["admin_data_service"],
            operator_getter=self.get_admin_operator,
        )
        self.admin_action_logs_tab = AdminActionLogsTab(self.services["admin_action_log_service"])
        self.field_report_config_tab = FieldReportConfigTab(
            self.services["field_admin_config_service"],
            config_pack_service=self.services.get("config_pack_service"),
            operator_getter=self.get_admin_operator,
        )

        self.manager_tabs = [
            ("基础设置", self.team_setup_tab),
            ("数据录入", self.entry_tab),
            ("今日展示", self.preview_tab),
            ("查询汇总", self.query_tab),
            ("数据分析", self.analysis_tab),
            ("JSON导出", self.export_tab),
        ]
        self.admin_tabs = [
            ("团队配置管理", self.admin_team_manage_tab),
            ("字段与报表配置", self.field_report_config_tab),
            ("本地数据管理", self.local_data_manage_tab),
            ("JSON导入", self.import_tab),
            ("数据迁移（旧版JSON）", self.legacy_migration_tab),
            ("冲突记录", self.conflict_tab),
            ("导入缺失检查", self.missing_check_tab),
            ("公司汇总", self.summary_tab),
            ("模板配置", self.template_tab),
            ("系统设置", self.settings_tab),
            ("导入日志", self.logs_tab),
            ("管理员操作日志", self.admin_action_logs_tab),
        ]

        self.admin_center = AdminCenterTab(self.admin_tabs, self.tabs)
        self.admin_center.hide()
        for title, widget in self.manager_tabs:
            self.tabs.addTab(widget, title)
        self._refresh_tab_tooltips()

        self._dirty_tabs = {}
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self._flush_visible_page)
        self.tabs.currentChanged.connect(self._page_selected)
        self.admin_center.page_changed.connect(self._page_selected)

        self.team_setup_tab.config_saved.connect(self.on_team_config_saved)
        self.team_setup_tab.team_archived.connect(self.on_admin_team_changed)
        self.team_setup_tab.targets_saved.connect(self.on_targets_saved)
        self.entry_tab.record_saved.connect(self._record_saved)
        self.import_tab.import_finished.connect(self._import_finished)
        self.legacy_migration_tab.migration_finished.connect(self._import_finished)
        self.import_tab.view_import_data_requested.connect(self.on_view_import_data_requested)
        self.admin_team_manage_tab.team_changed.connect(self.on_admin_team_changed)
        self.admin_team_manage_tab.targets_saved.connect(self.on_targets_saved)
        self.local_data_manage_tab.records_changed.connect(self._records_corrected)
        self.field_report_config_tab.config_changed.connect(self.on_field_config_changed)
        self.template_tab.template_changed.connect(
            lambda: self._schedule_tab_refresh(self.settings_tab, "load_settings")
        )
        self.settings_tab.view_scale_changed.connect(self.on_view_scale_changed_from_settings)
        self.settings_tab.animations_check.toggled.connect(self.set_motion_enabled)
        self.settings_tab.settlement_cycle_rule_changed.connect(self.on_settlement_cycle_rule_changed)

    def _visible_page(self):
        page = self.tabs.currentWidget()
        return self.admin_center.current_page() if page is self.admin_center else page

    def _page_selected(self, *_args) -> None:
        page = self._visible_page()
        if page in self._dirty_tabs:
            self._refresh_timer.start(16 if is_motion_enabled(self) else 0)
        current_tab = self.tabs.currentWidget()
        if current_tab is not None and current_tab is not self.admin_center:
            play_page_transition(current_tab)

    def _schedule_tab_refresh(self, widget, *actions: str) -> None:
        self._dirty_tabs.setdefault(widget, set()).update(actions)
        if widget is self._visible_page():
            self._flush_visible_page()

    def _flush_visible_page(self) -> None:
        self._flush_page(self._visible_page())

    def _flush_page(self, widget, *, import_context=None) -> None:
        if widget not in self._dirty_tabs and import_context is None:
            return
        has_edits = getattr(widget, "has_unsaved_changes", None)
        if has_edits is not None and has_edits():
            return
        actions = self._dirty_tabs.pop(widget, set())
        if "reload_teams" in actions or "reload_field_config" in actions or import_context is not None:
            actions.difference_update(("on_query", "refresh", "load_sheet"))
        if "reload_teams" in actions:
            actions.discard("refresh_cycle_related")
        if "reload_teams" in actions or import_context is not None:
            actions.discard("refresh_week_options")
        order = ("reload_field_config", "reload_teams", "reload_team_filters",
                 "refresh_week_options", "refresh_cycle_related", "load_settings",
                 "load_sheet", "refresh", "on_query")
        for action in order:
            if action not in actions:
                continue
            if action == "reload_field_config" and ("reload_teams" in actions or import_context is not None):
                widget.reload_field_config(refresh=False)
            elif action == "reload_teams" and import_context is not None:
                widget.reload_teams(refresh=False)
            else:
                getattr(widget, action)()
        if import_context is not None:
            widget.apply_import_context(import_context)

    def _reports_changed(self) -> None:
        self._schedule_tab_refresh(self.preview_tab, "refresh")
        self._schedule_tab_refresh(self.query_tab, "on_query")
        self._schedule_tab_refresh(self.analysis_tab, "on_query")
        self._schedule_tab_refresh(self.summary_tab, "on_query")

    def _record_saved(self) -> None:
        self._reports_changed()
        self._schedule_tab_refresh(self.settings_tab, "load_settings")
        self._page_selected()

    def _records_corrected(self) -> None:
        self._schedule_tab_refresh(self.entry_tab, "load_sheet")
        self._reports_changed()
        self._schedule_tab_refresh(self.admin_action_logs_tab, "on_query")

    def _reload_team_lists(self) -> None:
        for page in (self.entry_tab, self.preview_tab, self.query_tab, self.analysis_tab, self.export_tab):
            self._schedule_tab_refresh(page, "reload_teams")

    def _import_finished(self) -> None:
        self._reload_team_lists()
        self._schedule_tab_refresh(self.team_setup_tab, "reload_teams")
        self._schedule_tab_refresh(self.admin_team_manage_tab, "reload_teams")
        self._schedule_tab_refresh(self.local_data_manage_tab, "reload_team_filters", "on_query")
        for page in (self.logs_tab, self.conflict_tab, self.missing_check_tab, self.summary_tab):
            self._schedule_tab_refresh(page, "on_query")
        self._schedule_tab_refresh(self.settings_tab, "load_settings")

    def on_team_config_saved(self, team_id: int) -> None:
        self.services["team_service"].set_current_team_id(team_id)
        self._reload_team_lists()
        self._schedule_tab_refresh(self.admin_team_manage_tab, "reload_teams")
        self._schedule_tab_refresh(self.local_data_manage_tab, "reload_team_filters")
        self._page_selected()

    def on_admin_team_changed(self) -> None:
        self._reload_team_lists()
        self._schedule_tab_refresh(self.team_setup_tab, "reload_teams")
        self._schedule_tab_refresh(self.local_data_manage_tab, "reload_team_filters")
        self._schedule_tab_refresh(self.admin_action_logs_tab, "on_query")

    def on_field_config_changed(self) -> None:
        for page in (self.entry_tab, self.preview_tab, self.query_tab, self.analysis_tab):
            self._schedule_tab_refresh(page, "reload_field_config")
        self._schedule_tab_refresh(self.admin_action_logs_tab, "on_query")

    def on_targets_saved(self) -> None:
        self._schedule_tab_refresh(self.entry_tab, "load_sheet")
        self._reports_changed()
        self._schedule_tab_refresh(self.team_setup_tab, "refresh_cycle_related")
        self._schedule_tab_refresh(self.admin_team_manage_tab, "refresh_cycle_related")

    def on_settlement_cycle_rule_changed(self) -> None:
        service = self.services.get("settlement_cycle_service")
        if service is not None:
            service.clear_cache()
        self._refresh_cycle_badge()
        self._schedule_tab_refresh(self.team_setup_tab, "refresh_cycle_related")
        self._schedule_tab_refresh(self.admin_team_manage_tab, "refresh_cycle_related")
        self._schedule_tab_refresh(self.entry_tab, "reload_teams")
        self._schedule_tab_refresh(self.preview_tab, "refresh")
        for page in (self.query_tab, self.analysis_tab):
            self._schedule_tab_refresh(page, "refresh_week_options", "on_query")
        self._schedule_tab_refresh(self.summary_tab, "on_query")
        self._schedule_tab_refresh(self.admin_action_logs_tab, "on_query")

    def on_view_import_data_requested(self, context: dict) -> None:
        self.tabs.setCurrentWidget(self.query_tab)
        self._flush_page(self.query_tab, import_context=context)

    def open_entry_for_date(self, team_id: int, record_date: str) -> bool:
        entry = self.entry_tab
        if entry in self._dirty_tabs:
            if entry.has_unsaved_changes() and not entry.load_sheet():
                return False
            self._flush_page(entry)
        if not entry.switch_context(team_id, record_date):
            return False
        self.tabs.setCurrentWidget(entry)
        return True

    def _build_menu(self) -> None:
        # Actions kept intact for tests & keyboard accessibility; mounted in unified header popup menu
        self.login_action = QAction("管理员登录", self)
        self.lock_action = QAction("锁定管理员功能", self)
        self.login_action.triggered.connect(self.on_admin_login)
        self.lock_action.triggered.connect(self.lock_admin_tabs)

        self.view_popup_menu = QMenu(self)
        mode_items = [
            ("自动", "auto"),
            ("70%", "70%"),
            ("100%", "100%"),
            ("130%", "130%"),
        ]
        for text, mode in mode_items:
            action = QAction(text, self)
            action.setCheckable(True)
            action.triggered.connect(lambda *_, m=mode: self.on_view_mode_selected(m))
            self.view_popup_menu.addAction(action)
            self.view_actions[mode] = action
        self.view_popup_menu.addSeparator()
        self.motion_action = QAction("启用平滑动效", self)
        self.motion_action.setCheckable(True)
        self.motion_action.setChecked(self.services["settings_service"].is_ui_animations_enabled())
        self.motion_action.toggled.connect(self.set_motion_enabled)
        self.view_popup_menu.addAction(self.motion_action)

        self.view_menu_button.setMenu(self.view_popup_menu)
        self._update_view_menu_checks(self.view_scale_service.get_mode())

    def on_admin_login(self) -> None:
        if self.admin_unlocked:
            QMessageBox.information(self, "提示", "管理员功能已解锁")
            return

        dialog = LoginDialog(self.services["auth_service"], self)
        if dialog_exec(dialog) == LoginDialog.Accepted:
            self.admin_username = dialog.username_edit.text().strip() or "admin"
            self.unlock_admin_tabs()

    def unlock_admin_tabs(self) -> None:
        if self.admin_unlocked:
            return
        self.tabs.addTab(self.admin_center, "管理中心")
        self._refresh_tab_tooltips()
        self.admin_unlocked = True
        self._refresh_admin_status()
        self.apply_view_scale(self.view_scale_service.get_mode(), persist_mode=False)
        self._apply_layout_profile(force=True)

    def lock_admin_tabs(self) -> None:
        if not self.admin_unlocked:
            return

        index = self.tabs.indexOf(self.admin_center)
        if index >= 0:
            self.tabs.removeTab(index)
        self.admin_center.hide()
        self.admin_unlocked = False
        self.admin_username = ""
        self._refresh_admin_status()

    def get_admin_operator(self) -> str:
        return self.admin_username or "admin"

    def _refresh_admin_status(self) -> None:
        if self.admin_unlocked:
            self.mode_badge.setText("管理员 · " + self.get_admin_operator())
            self.mode_badge.setProperty("pillRole", "primary")
            self.mode_badge.show()
            self.admin_button.setText("锁定管理员")
            self.admin_button.setProperty("buttonRole", "accent")
            self.cycle_badge.setProperty("pillRole", "info")
            self.cycle_badge.setCursor(Qt.PointingHandCursor)
        else:
            self.mode_badge.hide()
            self.admin_button.setText("管理员登录")
            self.admin_button.setProperty("buttonRole", "secondary")
            self.cycle_badge.setProperty("pillRole", "neutral")
            self.cycle_badge.setCursor(Qt.ArrowCursor)

        # Keep cycle_badge ALWAYS enabled so it never renders as a broken grayed-out button
        self.cycle_badge.setEnabled(True)
        self._refresh_cycle_badge()

        for control in (self.mode_badge, self.admin_button, self.cycle_badge):
            repolish(control)
        self._show_mode_status()
        if self.admin_unlocked:
            self.login_action.setEnabled(False)
            self.lock_action.setEnabled(True)
        else:
            self.login_action.setEnabled(True)
            self.lock_action.setEnabled(False)

    def _show_mode_status(self) -> None:
        factor = float(self.property("_view_scale_factor") or 1.0)
        role = f"管理员 · {self.get_admin_operator()}" if self.admin_unlocked else "经理模式"
        self.status_meta_label.setText(f"{role}  ·  缩放 {factor:.2f}x  ·  Ctrl+1~6 切页 · Ctrl+S 保存")
        if not self.status.currentMessage():
            self.status.showMessage("就绪")

    def _persist_view_preferences(self) -> None:
        for widget in [getattr(self, "entry_tab", None)]:
            persist = getattr(widget, "persist_table_view_state", None)
            if callable(persist):
                try:
                    persist()
                except Exception:  # noqa: BLE001
                    pass

    def closeEvent(self, event) -> None:  # noqa: N802
        for tab in (self.entry_tab, self.team_setup_tab):
            confirm = getattr(tab, "confirm_discard_or_save", None)
            if confirm is not None and not confirm():
                event.ignore()
                return
        self._persist_view_preferences()
        self.lock_admin_tabs()
        super().closeEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._resize_debounce_timer.start()

    def _update_view_menu_checks(self, mode: str) -> None:
        for key, action in self.view_actions.items():
            action.blockSignals(True)
            action.setChecked(key == mode)
            action.blockSignals(False)
        label = "自动" if mode == "auto" else mode
        self.view_menu_button.setText(label)
        combo = self.settings_tab.view_scale_combo
        index = combo.findData(mode)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _refresh_tab_tooltips(self) -> None:
        for i in range(self.tabs.count()):
            self.tabs.setTabToolTip(i, self.tabs.tabText(i))

    def on_view_mode_selected(self, mode: str) -> None:
        self.apply_view_scale(mode, persist_mode=True)
        self.show_toast("视图缩放已设为 " + ("自动" if mode == "auto" else mode), level="success")

    def on_view_scale_changed_from_settings(self, mode: str) -> None:
        self.apply_view_scale(mode, persist_mode=True)

    def apply_view_scale(self, mode: str, persist_mode: bool) -> None:
        updates = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            def _apply_sheet(scale_factor: float) -> None:
                self.setProperty("_view_scale_factor", float(scale_factor))
                app = QApplication.instance()
                sheet = build_app_stylesheet(scale_factor)
                if app is not None:
                    self.setStyleSheet("")
                    app.setStyleSheet(sheet)
                else:
                    self.setStyleSheet(sheet)
                apply_calendar_styles(self)

            factor = self.ui_scale_manager.apply(
                self,
                mode=mode,
                persist_mode=persist_mode,
                on_font_applied=_apply_sheet,
            )
            self.setProperty("_view_scale_factor", float(factor))
            self._show_mode_status()
            self._apply_layout_profile(force=True)
            self._update_view_menu_checks(self.view_scale_service.normalize_mode(mode))
        finally:
            self.setUpdatesEnabled(updates)
            if updates:
                self.update()

    def _apply_layout_profile(self, force: bool) -> None:
        self.ui_adaptive.apply_for_width(self.width(), force=force)

    @staticmethod
    def _scaled(value: int, factor: float, floor: int) -> int:
        return max(floor, int(round(float(value) * float(factor))))

    def apply_layout_profile(self, profile: LayoutProfile) -> None:
        self._layout_profile = profile
        factor = float(self.property("_view_scale_factor") or 1.0)
        header_h = self._scaled(50, factor, floor=44)
        self.header_left.set_target_height(header_h)
        self.header_right.set_target_height(header_h)
        self.tabs.tabBar().setFixedHeight(header_h)
        self._refresh_brand_logo(self._scaled(24, factor, floor=20))
        ctrl_h = self._scaled(30, factor, floor=26)
        self.cycle_badge.setFixedHeight(ctrl_h)
        self.view_menu_button.setFixedHeight(ctrl_h)
        self.view_menu_button.setMinimumWidth(self._scaled(72, factor, floor=64))
        self.admin_button.setFixedHeight(ctrl_h)
        self.mode_badge.setFixedHeight(self._scaled(24, factor, floor=20))
        self.tabs.updateGeometry()
        if hasattr(self.tabs.tabBar(), "finish_transition"):
            self.tabs.tabBar().finish_transition()
        self._refresh_tab_tooltips()
