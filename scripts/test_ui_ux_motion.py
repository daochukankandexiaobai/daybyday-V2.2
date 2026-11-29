from __future__ import annotations

import gc
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from app import APP_VERSION
from app.db.database import DatabaseManager
from app.services.view_scale_service import ViewScaleService
from app.ui.login_dialog import LoginDialog
from app.ui.main_window import MainWindow
from app.ui.motion import is_motion_enabled
from app.ui.primitives import ToggleGroup
from app.ui.theme import install_app_font
from app.ui.weekly_target_dialog import WeeklyTargetDialog
from app.ui.widgets.chart_widget import ChartWidget
from app.ui.widgets.team_popover import TeamPopoverSelector
from app.ui.widgets.toast import ToastManager
from app.utils.qt_compat import QApplication, QDateEdit, QLineEdit, QMessageBox, QWidget
from main import build_services


def check_toasts(app):
    host = QWidget()
    host.resize(600, 350)
    host.show()
    manager = ToastManager(host)
    called = []
    for index in range(4):
        manager.show(str(index), duration_ms=0, action_text="查看",
                     action_callback=lambda i=index: called.append(i))
    app.processEvents()
    assert [b.message_label.text() for b in manager.banners] == ["1", "2", "3"]
    assert all(b.graphicsEffect() is None for b in manager.banners)
    banner = manager.banners[-1]
    banner.action_button.click()
    assert called == [3] and len(manager.banners) == 2
    host.close()


def check_v3_design_system(app, window, services, team_id):
    # 1. Global sans-serif font (never SimSun) + global application stylesheet
    family = app.font().family()
    assert family and "simsun" not in family.lower() and "宋体" not in family, f"unexpected font: {family}"
    assert app.styleSheet().strip(), "QApplication stylesheet should be non-empty"

    # 2. ViewScaleService auto_factor V3 thresholds
    assert ViewScaleService.auto_factor(1920) == 1.0
    assert ViewScaleService.auto_factor(1366) == 1.0
    assert ViewScaleService.auto_factor(1280) == 0.85
    assert ViewScaleService.auto_factor(2560) == 1.15

    # 3. Unified top header height <= 60px at scale=1.0
    window.apply_view_scale("100%", persist_mode=False)
    app.processEvents()
    tab_bar = window.tabs.tabBar()
    assert tab_bar.height() <= 60, f"header bar too tall: {tab_bar.height()}px"

    # 4. AnalysisTab defaults to 月报
    assert window.analysis_tab.mode_combo.currentText() == "月报"

    # 5. ToggleGroup switching signal & state sync
    tg = ToggleGroup(["某日", "周报", "月报", "自定义"])
    received = []
    tg.currentTextChanged.connect(received.append)
    tg.setCurrentText("月报")
    assert tg.currentText() == "月报" and tg.currentIndex() == 2 and received == ["月报"]
    tg.close()

    # 6. TeamPopoverSelector filter & checked_ids sync
    pop = TeamPopoverSelector()
    pop.set_teams([
        {"id": 1, "region": "华东", "team_name": "精英一部", "is_active": 1},
        {"id": 2, "region": "华南", "team_name": "先锋二部", "is_active": 1},
    ])
    assert pop.checked_ids() == [1, 2]
    pop.search.setText("先锋")
    assert pop.list_widget.item(0).isHidden() and not pop.list_widget.item(1).isHidden()
    pop.set_all_checked(False)
    assert pop.checked_ids() == []
    pop.set_all_checked(True)
    assert pop.checked_ids() == [1, 2]
    pop.close()

    # 7. All QDateEdit widgets use yyyy-MM-dd and adequate minWidth
    date_edits = window.findChildren(QDateEdit)
    assert date_edits, "expected QDateEdit controls"
    for edit in date_edits:
        assert edit.displayFormat() == "yyyy-MM-dd", f"bad date format: {edit.displayFormat()}"
        assert edit.minimumWidth() >= 126, f"date edit too narrow: {edit.minimumWidth()}"

    # 8. SlidingTabBar indicator alignment after switch
    window.tabs.setCurrentIndex(2)
    app.processEvents()
    assert tab_bar._indicator_rect == tab_bar._target()

    # 9. Dialog open/close/GC zero RuntimeError
    login = LoginDialog(services["auth_service"], window)
    login.show()
    app.processEvents()
    login.password_edit.setText("wrong")
    login.on_login()
    assert login.error_banner.isVisible()
    login.close()
    login.deleteLater()

    cycle_code = services["settlement_cycle_service"].cycle_for_date(date.today()).code
    weekly = WeeklyTargetDialog(services["weekly_target_service"], team_id, cycle_code, parent=window)
    weekly.show()
    app.processEvents()
    weekly.toast_manager.show("测试提示", "info", duration_ms=100)
    app.processEvents()
    weekly.close()
    weekly.deleteLater()
    app.processEvents()
    gc.collect()
    window.activateWindow()
    app.processEvents()


def check_admin(window):
    pages = (window.admin_team_manage_tab, window.local_data_manage_tab, window.summary_tab,
             window.import_tab, window.legacy_migration_tab, window.conflict_tab,
             window.missing_check_tab, window.field_report_config_tab, window.template_tab,
             window.settings_tab, window.logs_tab, window.admin_action_logs_tab)
    assert window.tabs.count() == 6 and window.tabs.indexOf(window.admin_center) < 0
    for _ in range(2):
        window.unlock_admin_tabs()
        assert window.tabs.count() == 7 and window.admin_center.stack.count() == len(pages)
        window.tabs.setCurrentWidget(window.admin_center)
        for page in pages:
            assert window.admin_center.select_page(page)
            assert window.admin_center.current_page() is page and page.isVisible()
        # Verify AdminNavListWidget indicator stays aligned with current item
        nav = window.admin_center.navigation
        assert nav._indicator_rect == nav._target_rect()
        window.settings_tab.animations_check.click()
        expected = window.settings_tab.animations_check.isChecked()
        assert window.motion_action.isChecked() == expected
        assert window.services["settings_service"].is_ui_animations_enabled() == expected
        window.motion_action.trigger()
        assert window.settings_tab.animations_check.isChecked() != expected
        window.lock_admin_tabs()
        assert window.tabs.count() == 6 and not window.admin_center.isVisible()


def check_entry_and_refresh(app, window, db, team_id):
    entry = window.entry_tab
    window.tabs.setCurrentWidget(entry)
    assert entry.switch_context(team_id, "2026-05-12")
    column = next(i for i, field in enumerate(entry.COLUMN_CONFIGS) if field.field_key == "wechat_count_daily")
    table = entry.table
    cell = table.item(0, column)
    table.setCurrentCell(0, column)
    table.editItem(cell)
    app.processEvents()
    editor = QApplication.focusWidget()
    assert isinstance(editor, QLineEdit) and editor.selectedText() == "0"
    editor.insert("-2")
    assert entry.has_unsaved_changes()
    entry.on_save_shortcut()
    assert entry.has_unsaved_changes() and (table.currentRow(), table.currentColumn()) == (0, column)
    assert "第1行" in window.toast_manager.banners[-1].message_label.text()
    with db.get_connection() as conn:
        assert conn.execute("SELECT count(*) FROM daily_records").fetchone()[0] == 0

    analytics = window.analysis_tab
    with patch.object(analytics, "on_query", wraps=analytics.on_query) as query:
        cell.setText("3")
        entry.on_save_shortcut()
        assert not entry.has_unsaved_changes()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            table.item(0, column).setText("7")
            entry.on_save_shortcut()
        app.processEvents()
        assert query.call_count == 0
        window.tabs.setCurrentWidget(analytics)
        app.processEvents()
        assert query.call_count == 1
    with db.get_connection() as conn:
        rows = conn.execute("SELECT record_date, team_id, wechat_count_daily FROM daily_records").fetchall()
        assert list(map(tuple, rows)) == [("2026-05-12", team_id, 7)]


def check_import_navigation(app, window, team_id):
    query = window.query_tab
    service = query.record_service
    method = "get_query_summary_grouped_by_account_manager"
    with patch.object(service, method, wraps=getattr(service, method)) as read:
        window._schedule_tab_refresh(query, "reload_teams", "reload_field_config", "on_query")
        window.on_view_import_data_requested({
            "team_names": ["测试团队"], "start_date": "2026-05-10", "end_date": "2026-05-12",
        })
        app.processEvents()
        read.assert_called_once()
        params = read.call_args.kwargs
        assert params["team_ids"] == [team_id]
        assert (params["custom_start"], params["custom_end"]) == ("2026-05-10", "2026-05-12")


def check_charts(app):
    from matplotlib.backend_bases import MouseEvent

    chart = ChartWidget()
    assert chart.is_available
    chart.resize(720, 420)
    chart.show()
    app.processEvents()

    def point(x, y):
        chart.canvas.draw()
        px, py = chart.axes.transData.transform((x, y))
        event = MouseEvent("motion_notify_event", chart.canvas, px, py)
        chart.canvas.callbacks.process("motion_notify_event", event)
        assert chart._tooltip is not None and chart._tooltip.get_visible()

    chart.clear_chart()
    chart._on_mouse_move(None)
    chart._on_mouse_move(SimpleNamespace(inaxes=chart.axes, xdata=None, ydata=None))
    chart.plot_line(["第一天", "第二天", "第三天"], [{"label": "合计", "values": [1, 2, 1]}], "趋势")
    point(1, 2)
    assert "第二天" in chart._tooltip.get_text()
    outside = MouseEvent("motion_notify_event", chart.canvas, -2, -2)
    chart.canvas.callbacks.process("motion_notify_event", outside)
    assert not chart._tooltip.get_visible()
    chart.plot_horizontal_bar(["团队甲", "团队乙"], [8, 4], "排行")
    point(4, 0)
    chart.plot_funnel(["意向", "上门", "签约"], [3, 0, 0], "转化")
    point(0, 1)
    chart.hide()
    with patch.object(chart, "_render_cached", wraps=chart._render_cached) as render:
        chart.apply_view_scale(1.3)
        chart.plot_line([], [], "无数据")
        chart.plot_funnel([], [], "无数据")
        assert render.call_count == 0
        chart.show()
        app.processEvents()
        assert render.call_count == 1
    chart.close()


def main():
    with tempfile.TemporaryDirectory(prefix="daybyday-ui-test-") as directory:
        with patch.dict(os.environ, APPDATA=directory, LOCALAPPDATA=directory, MPLCONFIGDIR=directory):
            app = QApplication.instance() or QApplication([])
            app.setStyle("Fusion")
            install_app_font(app, 1.0)
            assert not is_motion_enabled()
            check_toasts(app)
            db = DatabaseManager(str(Path(directory) / "reports.db"))
            db.initialize()
            services = build_services(db)
            assert services["settings_service"].get("app_version") == APP_VERSION
            services["settings_service"].set("app_version", "1.1-win7")
            team, _ = services["team_service"].ensure_team_and_member("测试区域", "测试团队", "测试主管", "测试成员")
            window = MainWindow(services, str(db.db_path))
            assert window.windowTitle() == f"day by day V{APP_VERSION}"
            assert window.settings_tab.app_version_edit.text() == APP_VERSION
            assert window.settings_tab.app_version_edit.isReadOnly()
            window.show()
            app.processEvents()
            check_v3_design_system(app, window, services, team)
            check_admin(window)
            check_entry_and_refresh(app, window, db, team)
            check_import_navigation(app, window, team)
            window.close()
            check_charts(app)
    print("[ui_ux_motion] V3 design system, offscreen, toast, lazy refresh, admin, entry and chart PASS")


if __name__ == "__main__":
    main()
