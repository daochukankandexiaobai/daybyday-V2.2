from __future__ import annotations

from app.config.field_profiles import PROFILE_PREVIEW_TABLE, get_profile_field_keys
from app.config.field_registry import get_field_spec
from app.ui.motion import flash_table_cell
from app.ui.primitives import CardFrame
from app.ui.ui_helpers import (
    alert_status_color,
    alert_status_label,
    batch_table_update,
    configure_date_edit,
    fit_table_columns,
    format_table_field_value,
    resolve_image_output_dir,
)
from app.ui.widgets.busy_feedback import run_with_busy_button
from app.ui.widgets.empty_state import EmptyStateOverlay
from app.ui.widgets.toast import show_export_toast
from app.utils.format_utils import format_percent
from app.utils.log_utils import get_logger
from app.utils.qt_compat import (
    QCheckBox,
    QColor,
    QComboBox,
    QDate,
    QDateEdit,
    QFont,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    Qt,
)


class PreviewTab(QWidget):
    DEFAULT_FIELD_KEYS = list(get_profile_field_keys(PROFILE_PREVIEW_TABLE))
    DEFAULT_HEADERS: list[str] = [get_field_spec(key).label for key in DEFAULT_FIELD_KEYS]
    SUMMARY_LABEL = "团队汇总"

    def __init__(
        self,
        record_service,
        team_service,
        settings_service,
        report_image_service,
        target_alert_service=None,
        star_customer_alert_service=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.record_service = record_service
        self.team_service = team_service
        self.settings_service = settings_service
        self.report_image_service = report_image_service
        self.target_alert_service = target_alert_service
        self.star_customer_alert_service = star_customer_alert_service

        self.logger = get_logger("preview_tab")

        self.field_definitions = self._load_field_definitions()
        self.field_keys = [str(row.get("field_key", "")) for row in self.field_definitions]
        self.headers = [str(row.get("label", "")) for row in self.field_definitions]
        self._field_def_map = {str(row.get("field_key", "")): row for row in self.field_definitions}

        self._current_cycle_code = ""
        self._has_day_data = False
        self._current_render_rows: list[list[str]] = []
        self._current_cell_styles: list[list[dict]] = []
        self._current_alert_summary: list[str] = []
        self._alert_hits: dict[str, list[tuple[int, int]]] = {}
        self._alert_cursor: dict[str, int] = {}

        self._build_ui()
        self.reload_teams()

    def _load_field_definitions(self) -> list[dict]:
        getter = getattr(self.record_service, "get_today_display_field_definitions", None)
        if callable(getter):
            rows = getter()
            if rows:
                return rows
        return [
            {
                "field_key": field_key,
                "label": get_field_spec(field_key).label,
                "data_type": get_field_spec(field_key).data_type,
            }
            for field_key in self.DEFAULT_FIELD_KEYS
        ]

    def reload_field_config(self, *, refresh: bool = True) -> None:
        self.field_definitions = self._load_field_definitions()
        self.field_keys = [str(row.get("field_key", "")) for row in self.field_definitions]
        self.headers = [str(row.get("label", "")) for row in self.field_definitions]
        self._field_def_map = {str(row.get("field_key", "")): row for row in self.field_definitions}
        with batch_table_update(self.table):
            self.table.clear()
            self.table.setColumnCount(len(self.headers))
            self.table.setHorizontalHeaderLabels(self.headers)
        if refresh:
            self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(8)

        # Single-row unified toolbar card (never wraps at 1366 or 1920!)
        self.toolbar_panel = CardFrame(margins=(10, 6, 10, 6), spacing=0, parent=self)
        self.toolbar_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        tools = QHBoxLayout()
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(8)

        self.team_combo = QComboBox(self.toolbar_panel)
        self.team_combo.setMinimumWidth(180)
        self.team_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.team_combo.setMinimumContentsLength(14)

        self.previous_day_btn = QPushButton("◀", self.toolbar_panel)
        self.previous_day_btn.setProperty("buttonRole", "icon")
        self.previous_day_btn.setProperty("buttonSize", "sm")
        self.previous_day_btn.setFixedWidth(28)
        self.previous_day_btn.setToolTip("前一天")
        self.previous_day_btn.setAccessibleName("前一天")

        self.date_edit = configure_date_edit(QDateEdit(self.toolbar_panel))
        self.date_edit.setDate(QDate.currentDate())

        self.today_btn = QPushButton("今天", self.toolbar_panel)
        self.today_btn.setProperty("buttonRole", "secondary")
        self.today_btn.setProperty("buttonSize", "sm")

        self.next_day_btn = QPushButton("▶", self.toolbar_panel)
        self.next_day_btn.setProperty("buttonRole", "icon")
        self.next_day_btn.setProperty("buttonSize", "sm")
        self.next_day_btn.setFixedWidth(28)
        self.next_day_btn.setToolTip("后一天")
        self.next_day_btn.setAccessibleName("后一天")

        self.query_btn = QPushButton("刷新", self.toolbar_panel)
        self.query_btn.setProperty("buttonRole", "secondary")

        self.cycle_label = QLabel("周期 -", self.toolbar_panel)
        self.cycle_label.setProperty("pillRole", "neutral")

        self.screenshot_mode = QCheckBox("截图友好", self.toolbar_panel)

        self.export_png_btn = QPushButton("导出PNG总图", self.toolbar_panel)
        self.export_png_btn.setProperty("buttonRole", "primary")

        tools.addWidget(QLabel("团队", self.toolbar_panel))
        tools.addWidget(self.team_combo)
        tools.addWidget(self.previous_day_btn)
        tools.addWidget(self.date_edit)
        tools.addWidget(self.today_btn)
        tools.addWidget(self.next_day_btn)
        tools.addWidget(self.query_btn)
        tools.addWidget(self.cycle_label)
        tools.addStretch(1)
        tools.addWidget(self.screenshot_mode)
        tools.addWidget(self.export_png_btn)
        self.toolbar_panel.content_layout.addLayout(tools)

        # Clickable alert legend pills (click to cycle-jump & pulse matching cells)
        self.legend_bar = QWidget(self)
        self.legend_bar.setAccessibleName("团队预警人数")
        legend = QHBoxLayout(self.legend_bar)
        legend.setContentsMargins(2, 0, 2, 0)
        legend.setSpacing(6)
        self.legend_counts: dict[str, QPushButton] = {}
        pill_roles = (
            ("lagging", "落后", "danger"),
            ("warning", "预警", "warning"),
            ("ok", "达标", "success"),
            ("excellent", "超常", "excellent"),
            ("stars", "四/五星连续三工作日未达标", "primary"),
        )
        for code, title, role in pill_roles:
            chip = QPushButton(f"{title}  —", self.legend_bar)
            chip.setProperty("pillRole", role)
            chip.setProperty("_skip_scale_min_height", True)
            chip.setAccessibleName(title)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setToolTip(f"点击快速定位并高亮「{title}」对应记录")
            chip.clicked.connect(lambda _checked=False, c=code: self._jump_to_alert(c))
            self.legend_counts[code] = chip
            legend.addWidget(chip)
        legend.addStretch(1)

        self.table = QTableWidget(0, len(self.headers), self)
        self.table.setHorizontalHeaderLabels(self.headers)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        self.table.setVerticalScrollMode(QTableWidget.ScrollPerPixel)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        root.addWidget(self.toolbar_panel)
        root.addWidget(self.legend_bar)
        root.addWidget(self.table, 1)

        self.empty_state = EmptyStateOverlay(
            self.table, "当日暂无录入数据", action_text="前往数据录入", action_callback=self._open_entry,
        )
        self.empty_state.setAutoFillBackground(True)

        self.query_btn.clicked.connect(self.refresh)
        self.today_btn.clicked.connect(self.on_today)
        self.previous_day_btn.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(-1)))
        self.next_day_btn.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(1)))
        self.export_png_btn.clicked.connect(self.on_export_png_bundle)
        self.screenshot_mode.toggled.connect(self.apply_screenshot_style)
        self.team_combo.currentIndexChanged.connect(self.refresh)
        self.date_edit.dateChanged.connect(self.refresh)

    def _jump_to_alert(self, code: str) -> None:
        hits = self._alert_hits.get(code) or []
        if not hits:
            return
        idx = self._alert_cursor.get(code, 0) % len(hits)
        self._alert_cursor[code] = idx + 1
        row, col = hits[idx]
        item = self.table.item(row, col)
        if item is not None:
            self.table.setCurrentCell(row, col)
            self.table.scrollToItem(item)
            flash_table_cell(self.table, row, col)

    def _current_team_id(self) -> int:
        return int(self.team_combo.currentData() or 0)

    def reload_teams(self) -> None:
        teams = self.team_service.list_teams()
        team_id = self.team_service.get_current_team_id()
        self.team_combo.blockSignals(True)
        try:
            self.team_combo.clear()
            for team in teams:
                label = f"{team['region']} / {team['team_name']}"
                self.team_combo.addItem(label, int(team["id"]))

            if self.team_combo.count() > 0:
                self.team_combo.setEnabled(True)
                idx = 0
                for i in range(self.team_combo.count()):
                    if int(self.team_combo.itemData(i) or 0) == team_id:
                        idx = i
                        break
                self.team_combo.setCurrentIndex(idx)
            else:
                self.team_combo.setEnabled(False)
        finally:
            self.team_combo.blockSignals(False)
        self.refresh()

    def apply_screenshot_style(self, enabled: bool) -> None:
        self.legend_bar.setVisible(not enabled)
        self._update_empty_state()
        if enabled:
            self.table.setStyleSheet(
                """
                QTableWidget {
                    font-size: 16px;
                    background: #ffffff;
                    alternate-background-color: #f1f5f9;
                    color: #0F172A;
                    gridline-color: #9aa4b2;
                }
                QHeaderView::section {
                    background: #7A111A;
                    color: #ffffff;
                    font-size: 15px;
                    font-weight: bold;
                    padding: 8px;
                    border: 1px solid #aeb8c2;
                }
                """
            )
            self.table.verticalHeader().setDefaultSectionSize(36)
            self.table.horizontalHeader().setMinimumHeight(38)
        else:
            self.table.setStyleSheet("")
            self.table.verticalHeader().setDefaultSectionSize(30)
            fit_table_columns(self.table, min_width=76, max_width=240, padding=26)

    def on_today(self) -> None:
        today = QDate.currentDate()
        if self.date_edit.date() == today:
            self.refresh()
        else:
            self.date_edit.setDate(today)

    def _open_entry(self) -> None:
        team_id = self._current_team_id()
        navigate = getattr(self.window(), "open_entry_for_date", None)
        if team_id > 0 and navigate is not None:
            navigate(team_id, self.date_edit.date().toString("yyyy-MM-dd"))

    def _update_empty_state(self) -> None:
        has_team = self._current_team_id() > 0
        self.empty_state.title_label.setText("当日暂无录入数据" if has_team else "暂无团队")
        self.empty_state.action_button.setVisible(has_team)
        self.empty_state.set_empty(not self._has_day_data and not self.screenshot_mode.isChecked())

    def _update_legend(self, summary: dict) -> None:
        for code in ("lagging", "warning", "ok", "excellent"):
            chip = self.legend_counts[code]
            count = summary.get("target_" + code + "_count", "—")
            chip.setText("{}  {}".format(chip.accessibleName(), count))
        stars = self.legend_counts["stars"]
        four = summary.get("four_star_low_streak_count", "—")
        five = summary.get("five_star_low_streak_count", "—")
        stars.setText("{}  {} / {}".format(stars.accessibleName(), four, five))
        stars.setToolTip("四星连续未达标人数：{}；五星连续未达标人数：{}（点击定位）".format(four, five))

    def _build_row_values(self, row: dict) -> list[str]:
        return [
            format_table_field_value(self._field_def_map, field_key, row, thousands=True)
            for field_key in self.field_keys
        ]

    def _build_summary_row(self, rows: list[dict], record_date: str) -> dict:
        return self.record_service.build_today_display_summary_row(
            rows,
            record_date,
            summary_label=self.SUMMARY_LABEL,
        )

    def _apply_summary_row_style(self, row_index: int) -> None:
        bg = QColor("#7A111A")
        fg = QColor("#FFFFFF")
        for col in range(self.table.columnCount()):
            item = self.table.item(row_index, col)
            if item is None:
                continue
            font = QFont(item.font())
            font.setBold(True)
            item.setFont(font)
            item.setData(Qt.BackgroundRole, bg)
            item.setData(Qt.ForegroundRole, fg)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)

    def _build_star_alert_map(self, team_id: int, rows: list[dict], record_date: str) -> dict[str, dict]:
        if self.star_customer_alert_service is None:
            return {}
        result: dict[str, dict] = {}
        for row in rows:
            manager_id = int(row.get("account_manager_id", 0) or 0)
            if manager_id <= 0:
                continue
            status = self.star_customer_alert_service.get_star_alert_status_for_date(
                team_id=team_id,
                account_manager_id=manager_id,
                record_date=record_date,
            )
            result[f"{team_id}:{manager_id}"] = status
        return result

    def _apply_alert_style(
        self,
        item: QTableWidgetItem,
        row_idx: int,
        col_idx: int,
        field_key: str,
        row: dict,
        target_alerts: dict[str, dict[str, dict]],
        star_alerts: dict[str, dict],
    ) -> None:
        if row.get("is_summary_row"):
            return

        team_id = int(row.get("team_id", self._current_team_id()) or 0)
        manager_id = int(row.get("account_manager_id", 0) or 0)
        row_key = f"{team_id}:{manager_id}"

        status = target_alerts.get(row_key, {}).get(field_key)
        if status:
            status_code = str(status.get("status_code", ""))
            color = alert_status_color(status_code)
            if color is not None:
                self._alert_hits.setdefault(status_code, []).append((row_idx, col_idx))
                item.setData(Qt.BackgroundRole, color)
                item.setToolTip(
                    f"目标进度：{alert_status_label(status_code)}\n"
                    f"完成率：{format_percent(status.get('completion_rate'))}\n"
                    f"时间进度：{format_percent(status.get('time_progress'))}"
                )
                return

        star_status = star_alerts.get(row_key, {})
        if field_key == "four_star_customer_count_daily" and star_status.get("four_star_alert"):
            self._alert_hits.setdefault("stars", []).append((row_idx, col_idx))
            item.setData(Qt.BackgroundRole, QColor("#FFE4E6"))
            item.setToolTip("四星客户数连续三工作日未达标，已触发预警")
        elif field_key == "five_star_customer_count_daily" and star_status.get("five_star_alert"):
            self._alert_hits.setdefault("stars", []).append((row_idx, col_idx))
            item.setData(Qt.BackgroundRole, QColor("#FFE4E6"))
            item.setToolTip("五星客户数连续三工作日未达标，已触发预警")

    def _build_export_cell_style(
        self,
        field_key: str,
        row: dict,
        target_alerts: dict[str, dict[str, dict]],
        star_alerts: dict[str, dict],
    ) -> dict:
        if row.get("is_summary_row"):
            return {}

        team_id = int(row.get("team_id", self._current_team_id()) or 0)
        manager_id = int(row.get("account_manager_id", 0) or 0)
        row_key = f"{team_id}:{manager_id}"

        status = target_alerts.get(row_key, {}).get(field_key)
        if status:
            color = alert_status_color(str(status.get("status_code", "")))
            if color is not None:
                return {"background": color.name()}

        star_status = star_alerts.get(row_key, {})
        if field_key == "four_star_customer_count_daily" and star_status.get("four_star_alert"):
            return {"background": "#FFE4E6"}
        if field_key == "five_star_customer_count_daily" and star_status.get("five_star_alert"):
            return {"background": "#FFE4E6"}
        return {}

    def refresh(self) -> None:
        team_id = self._current_team_id()
        self._alert_hits.clear()
        self._alert_cursor.clear()
        if team_id <= 0:
            with batch_table_update(self.table):
                self.table.setRowCount(0)
            self._has_day_data = False
            self._update_empty_state()
            self._update_legend({})
            self._current_cycle_code = ""
            self._current_render_rows = []
            self._current_cell_styles = []
            self._current_alert_summary = []
            self.cycle_label.setText("周期 -")
            return

        self.team_service.set_current_team_id(team_id)
        record_date = self.date_edit.date().toString("yyyy-MM-dd")
        self._current_record_date = record_date
        rows = self.record_service.get_preview_rows(team_id, record_date)
        self._has_day_data = self.record_service.has_team_day_data(team_id, record_date)
        render_rows = list(rows)
        render_rows.append(self._build_summary_row(rows, record_date))
        manager_ids = sorted({int(row.get("account_manager_id", 0) or 0) for row in rows if int(row.get("account_manager_id", 0) or 0) > 0})
        target_alerts = {}
        if self.target_alert_service is not None:
            target_alerts = self.target_alert_service.get_daily_alerts(team_id, record_date, manager_ids)
        star_alerts = self._build_star_alert_map(team_id, rows, record_date)
        summary = (self.target_alert_service.summarize_alerts(target_alerts, star_alerts)
                   if self.target_alert_service is not None else {})
        self._current_alert_summary = list(summary.get("lines", []))
        self._update_legend(summary)

        cycle_code = (
            rows[0].get("settlement_cycle_code", "")
            if rows
            else self.record_service.settlement_cycle_service.cycle_display_code(record_date=record_date)
        )
        self._current_cycle_code = str(cycle_code or "")
        cycle_text = self._current_cycle_code or "-"
        if cycle_text != "-" and not cycle_text.endswith("期"):
            cycle_text = f"{cycle_text}期"
        self.cycle_label.setText(cycle_text)

        with batch_table_update(self.table):
            self._fill_table(render_rows, target_alerts, star_alerts)
        self._update_empty_state()

    def _fill_table(self, render_rows, target_alerts, star_alerts) -> None:
        self.table.setRowCount(len(render_rows))
        self._current_render_rows = []
        self._current_cell_styles = []
        summary_row_idx = len(render_rows) - 1
        for row_idx, row in enumerate(render_rows):
            values = self._build_row_values(row)
            self._current_render_rows.append(values)
            row_styles: list[dict] = []
            for col_idx, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                field_key = self.field_keys[col_idx]
                row_styles.append(self._build_export_cell_style(field_key, row, target_alerts, star_alerts))
                item.setTextAlignment(Qt.AlignCenter)
                self._apply_alert_style(item, row_idx, col_idx, field_key, row, target_alerts, star_alerts)
                self.table.setItem(row_idx, col_idx, item)
            self._current_cell_styles.append(row_styles)
            if row_idx == summary_row_idx:
                self._apply_summary_row_style(row_idx)

        fit_table_columns(self.table, min_width=76, max_width=240, padding=26)

    def apply_view_scale(self, factor: float) -> None:
        configure_date_edit(self.date_edit, factor)
        row_height = max(24, int(round(30 * factor)))
        self.table.verticalHeader().setDefaultSectionSize(row_height)
        fit_table_columns(self.table, min_width=76, max_width=240, padding=26)
        self.legend_bar.setMinimumHeight(max(24, round(30 * factor)))

    def on_export_png_bundle(self) -> None:
        team_id = self._current_team_id()
        if team_id <= 0:
            QMessageBox.warning(self, "提示", "请先选择团队")
            return

        record_date = self.date_edit.date().toString("yyyy-MM-dd")
        if getattr(self, "_current_record_date", "") != record_date:
            self.refresh()

        if not self._current_render_rows:
            QMessageBox.warning(self, "提示", "当前没有可导出的今日展示数据")
            return

        team = self.team_service.get_team(team_id) or {}
        region = str(team.get("region", ""))
        team_name = str(team.get("team_name", ""))
        team_manager_name = str(team.get("team_manager_name", ""))
        cycle_code = self._current_cycle_code or self.record_service.settlement_cycle_service.cycle_display_code(
            record_date=record_date
        )

        try:
            result = run_with_busy_button(
                self.export_png_btn, "导出中…",
                lambda: self.report_image_service.export_today_preview_bundle(
                    output_dir=resolve_image_output_dir(self.settings_service),
                    record_date=record_date,
                    settlement_cycle_code=cycle_code,
                    region=region,
                    team_name=team_name,
                    team_manager_name=team_manager_name,
                    headers=self.headers,
                    rows=self._current_render_rows,
                    field_keys=self.field_keys,
                    cell_styles=self._current_cell_styles,
                    alert_summary=self._current_alert_summary,
                ), self,
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.exception(
                "今日展示PNG导出失败 team_id=%s date=%s cycle=%s",
                team_id,
                record_date,
                cycle_code,
            )
            QMessageBox.warning(self, "导出失败", f"导出PNG总图失败：{exc}")
            return

        count = len(result["part_paths"]) + int(bool(result["total_path"]))
        show_export_toast(self, "已导出 {} 张今日展示图片".format(count), result["output_dir"])
