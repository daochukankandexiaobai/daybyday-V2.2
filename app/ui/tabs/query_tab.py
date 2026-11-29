from __future__ import annotations

from contextlib import contextmanager

from app.config.field_profiles import PROFILE_QUERY_SUMMARY_TABLE, get_profile_field_keys
from app.config.field_registry import get_field_spec
from app.ui.layout_profile import LayoutProfile
from app.ui.motion import animate_number_label
from app.ui.primitives import AlertBanner, CardFrame, Separator, ToggleGroup
from app.ui.ui_helpers import (
    alert_status_color,
    alert_status_label,
    apply_date_mode_visibility,
    batch_table_update,
    configure_date_edit,
    fit_table_columns,
    format_table_field_value,
    populate_week_combo,
    resolve_image_output_dir,
    sync_base_date_from_week_combo,
)
from app.ui.widgets.busy_feedback import run_with_busy_button
from app.ui.widgets.empty_state import EmptyStateOverlay
from app.ui.widgets.team_popover import TeamPopoverSelector
from app.ui.widgets.toast import show_export_toast
from app.utils.format_utils import format_int_display, format_money_display, format_percent
from app.utils.qt_compat import (
    QColor,
    QComboBox,
    QDate,
    QDateEdit,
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


class QueryTab(QWidget):
    MODE_DAY = "某日"
    MODE_WEEK = "周报"
    MODE_MONTH = "月报"
    MODE_CUSTOM = "自定义"

    DEFAULT_FIELD_KEYS = list(get_profile_field_keys(PROFILE_QUERY_SUMMARY_TABLE))
    DEFAULT_TABLE_HEADERS = [get_field_spec(key).label for key in DEFAULT_FIELD_KEYS]

    def __init__(
        self,
        record_service,
        team_service,
        analytics_service=None,
        target_alert_service=None,
        star_customer_alert_service=None,
        settings_service=None,
        report_image_service=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.record_service = record_service
        self.team_service = team_service
        self.target_alert_service = target_alert_service
        self.star_customer_alert_service = star_customer_alert_service
        self.settings_service = settings_service
        self.report_image_service = report_image_service
        self.week_options: list[dict[str, str]] = []
        self._updating_team_list = False
        self._layout_profile: LayoutProfile | None = None
        self._current_render_rows: list[list[str]] = []
        self._current_cell_styles: list[list[dict]] = []
        self._current_alert_summary: list[str] = []
        self._current_query_mode = ""
        self._current_query_start = ""
        self._current_query_end = ""
        self.field_definitions = self._load_field_definitions()
        self.field_keys = [str(row.get("field_key", "")) for row in self.field_definitions]
        self.table_headers = [str(row.get("label", "")) for row in self.field_definitions]
        self._field_def_map = {str(row.get("field_key", "")): row for row in self.field_definitions}

        self._build_ui()
        self.reload_teams()

    def _load_field_definitions(self) -> list[dict]:
        getter = getattr(self.record_service, "get_query_summary_field_definitions", None)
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
        self.table_headers = [str(row.get("label", "")) for row in self.field_definitions]
        self._field_def_map = {str(row.get("field_key", "")): row for row in self.field_definitions}
        with batch_table_update(self.table):
            self.table.clear()
            self.table.setColumnCount(len(self.table_headers))
            self.table.setHorizontalHeaderLabels(self.table_headers)
        if refresh:
            self.on_query()

    def _build_ui(self) -> None:
        self.page_layout = QVBoxLayout(self)
        self.page_layout.setContentsMargins(2, 2, 2, 2)
        self.page_layout.setSpacing(8)

        # Single-row filter toolbar card
        self.filter_card = CardFrame(margins=(10, 7, 10, 7), spacing=4, parent=self)
        self.filter_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(10)

        self.mode_combo = ToggleGroup([self.MODE_DAY, self.MODE_WEEK, self.MODE_MONTH, self.MODE_CUSTOM], self.filter_card)

        self.base_date_label = QLabel("基准日期", self.filter_card)
        self.base_date_label.setObjectName("summaryTitle")
        self.base_date = configure_date_edit(QDateEdit(self.filter_card))
        self.base_date.setDate(QDate.currentDate())

        self.custom_start_label = QLabel("起", self.filter_card)
        self.custom_start_label.setObjectName("summaryTitle")
        self.custom_start = configure_date_edit(QDateEdit(self.filter_card))
        self.custom_start.setDate(QDate.currentDate())
        self.custom_end_label = QLabel("止", self.filter_card)
        self.custom_end_label.setObjectName("summaryTitle")
        self.custom_end = configure_date_edit(QDateEdit(self.filter_card))
        self.custom_end.setDate(QDate.currentDate())

        self.week_prev_btn = QPushButton("◀", self.filter_card)
        self.week_prev_btn.setProperty("buttonRole", "icon")
        self.week_prev_btn.setProperty("buttonSize", "sm")
        self.week_prev_btn.setFixedWidth(28)
        self.week_prev_btn.setToolTip("上一周")
        self.week_combo = QComboBox(self.filter_card)
        self.week_combo.setMinimumWidth(148)
        self.week_next_btn = QPushButton("▶", self.filter_card)
        self.week_next_btn.setProperty("buttonRole", "icon")
        self.week_next_btn.setProperty("buttonSize", "sm")
        self.week_next_btn.setFixedWidth(28)
        self.week_next_btn.setToolTip("下一周")

        self.team_selector = TeamPopoverSelector(self.filter_card)
        self.team_list = self.team_selector.list_widget

        self.range_info = QLabel("", self.filter_card)
        self.range_info.setObjectName("hintText")

        self.reset_btn = QPushButton("重置", self.filter_card)
        self.reset_btn.setProperty("buttonRole", "secondary")
        self.export_png_btn = QPushButton("导出PNG", self.filter_card)
        self.export_png_btn.setProperty("buttonRole", "accent")
        self.export_png_btn.setEnabled(self.report_image_service is not None)
        self.query_btn = QPushButton("查询", self.filter_card)
        self.query_btn.setProperty("buttonRole", "primary")

        bar.addWidget(self.mode_combo)
        bar.addSpacing(4)
        bar.addWidget(self.base_date_label)
        bar.addWidget(self.base_date)
        bar.addWidget(self.custom_start_label)
        bar.addWidget(self.custom_start)
        bar.addWidget(self.custom_end_label)
        bar.addWidget(self.custom_end)
        bar.addWidget(self.week_prev_btn)
        bar.addWidget(self.week_combo)
        bar.addWidget(self.week_next_btn)
        bar.addWidget(self.team_selector)
        bar.addWidget(self.range_info)
        bar.addStretch(1)
        bar.addWidget(self.reset_btn)
        bar.addWidget(self.export_png_btn)
        bar.addWidget(self.query_btn)
        self.filter_card.content_layout.addLayout(bar)

        self.rule_banner = AlertBanner("", variant="warning", parent=self)
        self.rule_banner.hide()

        # Top compact 1-row 5-core KPI strip (expandable to 10; NO clipped bottom cards!)
        self.summary_strip = CardFrame(margins=(12, 8, 12, 8), spacing=6, parent=self)
        self.summary_strip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.summary_labels: dict[str, QLabel] = {}

        primary_defs = [
            ("repayment_amount_cumulative", "累计回款金额", True),
            ("loan_amount_cumulative", "累计放款金额", False),
            ("invitation_cumulative", "累计邀约", False),
            ("signing_count_cumulative", "累计签约量", False),
            ("target_progress", "目标完成进度", True),
        ]
        secondary_defs = [
            ("quality_visit_count_cumulative", "累计优质上门量", False),
            ("signing_rate", "签约率", False),
            ("quality_visit_rate", "优质上门率", False),
            ("approval_rate", "批复率", False),
            ("repayment_conversion_rate", "回款转化率", False),
        ]

        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(12)
        for idx, (key, title, emphasis) in enumerate(primary_defs):
            if idx > 0:
                row1.addWidget(Separator("vertical", self.summary_strip))
            row1.addWidget(self._build_kpi_cell(key, title, emphasis), 1)

        self.more_metrics_btn = QPushButton("更多指标 ▾", self.summary_strip)
        self.more_metrics_btn.setProperty("buttonRole", "ghost")
        self.more_metrics_btn.setProperty("buttonSize", "sm")
        self.more_metrics_btn.setCheckable(True)
        self.more_metrics_btn.setChecked(False)
        row1.addWidget(self.more_metrics_btn)
        self.summary_strip.content_layout.addLayout(row1)

        self.extra_metrics_panel = QWidget(self.summary_strip)
        extra_v = QVBoxLayout(self.extra_metrics_panel)
        extra_v.setContentsMargins(0, 2, 0, 0)
        extra_v.setSpacing(6)
        extra_v.addWidget(Separator("horizontal", self.extra_metrics_panel))
        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(12)
        for idx, (key, title, emphasis) in enumerate(secondary_defs):
            if idx > 0:
                row2.addWidget(Separator("vertical", self.extra_metrics_panel))
            row2.addWidget(self._build_kpi_cell(key, title, emphasis), 1)
        extra_v.addLayout(row2)
        self.extra_metrics_panel.hide()
        self.summary_strip.content_layout.addWidget(self.extra_metrics_panel)

        self.table = QTableWidget(0, len(self.table_headers), self)
        self.table.setHorizontalHeaderLabels(self.table_headers)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        self.table.setVerticalScrollMode(QTableWidget.ScrollPerPixel)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.empty_overlay = EmptyStateOverlay(
            self.table, "暂无查询结果", "请调整日期或团队筛选条件。", "重置筛选条件", self.on_reset
        )

        self.page_layout.addWidget(self.filter_card)
        self.page_layout.addWidget(self.rule_banner)
        self.page_layout.addWidget(self.summary_strip)
        self.page_layout.addWidget(self.table, 1)

        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        self.base_date.dateChanged.connect(self.on_base_date_changed)
        self.team_selector.selection_changed.connect(self.on_team_checked_changed)
        self.week_combo.currentIndexChanged.connect(self.on_week_selected)
        self.week_prev_btn.clicked.connect(self.on_prev_week)
        self.week_next_btn.clicked.connect(self.on_next_week)
        self.query_btn.clicked.connect(self.on_query)
        self.reset_btn.clicked.connect(self.on_reset)
        self.export_png_btn.clicked.connect(self.on_export_png_bundle)
        self.more_metrics_btn.toggled.connect(self._toggle_more_metrics)

    def _build_kpi_cell(self, key: str, title: str, emphasis: bool) -> QWidget:
        cell = QWidget(self.summary_strip)
        cell.setObjectName("kpiCell")
        cell.setAttribute(Qt.WA_StyledBackground, True)
        if emphasis:
            cell.setProperty("kpiEmphasis", True)
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(8 if emphasis else 2, 0, 2, 0)
        layout.setSpacing(1)
        t_lbl = QLabel(title, cell)
        t_lbl.setObjectName("kpiTitle")
        v_lbl = QLabel("-", cell)
        v_lbl.setObjectName("kpiValue")
        font = v_lbl.font()
        font.setPointSizeF(12.5 if emphasis else 11.0)
        font.setBold(True)
        v_lbl.setFont(font)
        self.summary_labels[key] = v_lbl
        layout.addWidget(t_lbl)
        layout.addWidget(v_lbl)
        return cell

    def _toggle_more_metrics(self, expanded: bool) -> None:
        self.extra_metrics_panel.setVisible(expanded)
        self.more_metrics_btn.setText("收起指标 ▴" if expanded else "更多指标 ▾")

    def _checked_team_ids(self) -> list[int]:
        return self.team_selector.checked_ids()

    @contextmanager
    def _batch_filters(self):
        previous = self._updating_team_list
        self._updating_team_list = True
        try:
            yield
        finally:
            self._updating_team_list = previous

    def _set_all_team_checked(self, checked: bool) -> None:
        with self._batch_filters():
            self.team_selector.set_all_checked(checked)

    def reload_teams(self, *, refresh: bool = True) -> None:
        teams = self.team_service.list_teams()
        selected = self._checked_team_ids()
        all_selected = len(selected) == self.team_list.count()
        with self._batch_filters():
            self.team_selector.set_teams(teams, None if all_selected else selected)
        if refresh:
            self.on_mode_changed(self.mode_combo.currentText())

    def _apply_mode_visibility(self, mode: str) -> None:
        apply_date_mode_visibility(
            mode=mode,
            mode_week=self.MODE_WEEK,
            mode_month=self.MODE_MONTH,
            mode_custom=self.MODE_CUSTOM,
            base_date_label=self.base_date_label,
            base_date=self.base_date,
            custom_start_label=self.custom_start_label,
            custom_start=self.custom_start,
            custom_end_label=self.custom_end_label,
            custom_end=self.custom_end,
            week_prev_btn=self.week_prev_btn,
            week_combo=self.week_combo,
            week_next_btn=self.week_next_btn,
        )

    def on_mode_changed(self, mode: str) -> None:
        if self._updating_team_list:
            return
        self._apply_mode_visibility(mode)
        if mode == self.MODE_WEEK:
            self.refresh_week_options()
        self.on_query()

    def on_base_date_changed(self, *_args) -> None:
        if self._updating_team_list:
            return
        if self.mode_combo.currentText() == self.MODE_WEEK:
            self.refresh_week_options()
        self.on_query()

    def on_team_checked_changed(self, *_args) -> None:
        if self._updating_team_list:
            return
        self.on_query()

    def refresh_week_options(self) -> None:
        base_str = self.base_date.date().toString("yyyy-MM-dd")
        self.week_options = self.record_service.list_week_options(base_str)
        populate_week_combo(self.week_combo, base_str, self.week_options)

    def on_prev_week(self) -> None:
        idx = self.week_combo.currentIndex()
        if idx > 0:
            self.week_combo.setCurrentIndex(idx - 1)

    def on_next_week(self) -> None:
        idx = self.week_combo.currentIndex()
        if idx < self.week_combo.count() - 1:
            self.week_combo.setCurrentIndex(idx + 1)

    def on_week_selected(self, *_args) -> None:
        if self.mode_combo.currentText() != self.MODE_WEEK:
            return
        sync_base_date_from_week_combo(self.week_combo, self.base_date)
        self.on_query()

    def _apply_summary(self, summary: dict, cross_cycle: bool) -> None:
        for key, label in self.summary_labels.items():
            if key in ("repayment_amount_cumulative", "loan_amount_cumulative"):
                formatter = format_money_display
            elif key in ("invitation_cumulative", "signing_count_cumulative", "quality_visit_count_cumulative"):
                formatter = format_int_display
            else:
                formatter = format_percent
            value = None if cross_cycle and key == "target_progress" else summary.get(key)
            animate_number_label(label, value, formatter)

    def _build_table_values(self, row: dict) -> list[str]:
        return [
            format_table_field_value(
                self._field_def_map,
                field_key,
                row,
                empty_if_none_keys=("cycle_target",),
                thousands=True,
            )
            for field_key in self.field_keys
        ]

    def _target_period_type(self, mode: str, cross_cycle: bool) -> str:
        if cross_cycle:
            return ""
        if mode == self.MODE_DAY:
            return "day"
        if mode == self.MODE_WEEK:
            return "week"
        if mode == self.MODE_MONTH:
            return "cycle"
        return ""

    def _build_star_alert_map(self, rows: list[dict], start_date: str, end_date: str) -> dict[str, dict]:
        if self.star_customer_alert_service is None:
            return {}
        team_ids = sorted({int(row.get("team_id", 0) or 0) for row in rows if int(row.get("team_id", 0) or 0) > 0})
        if not team_ids:
            return {}
        summary = self.star_customer_alert_service.get_star_alert_summary_for_range(
            start_date=start_date,
            end_date=end_date,
            team_ids=team_ids,
        )
        result: dict[str, dict] = {
            f"{int(item.get('team_id', 0) or 0)}:{int(item.get('account_manager_id', 0) or 0)}": item
            for item in summary.get("details", [])
        }
        for row in rows:
            team_id = int(row.get("team_id", 0) or 0)
            manager_id = int(row.get("account_manager_id", 0) or 0)
            if team_id <= 0 or manager_id <= 0:
                continue
            row_key = f"{team_id}:{manager_id}"
            if row_key not in result:
                result[row_key] = self.star_customer_alert_service.get_star_alert_status_for_range(
                    team_id=team_id,
                    account_manager_id=manager_id,
                    start_date=start_date,
                    end_date=end_date,
                )
        return result

    def _apply_alert_style(
        self,
        item: QTableWidgetItem,
        field_key: str,
        row: dict,
        target_alerts: dict[str, dict[str, dict]],
        star_alerts: dict[str, dict],
    ) -> None:
        team_id = int(row.get("team_id", 0) or 0)
        manager_id = int(row.get("account_manager_id", 0) or 0)
        row_key = f"{team_id}:{manager_id}"

        status = target_alerts.get(row_key, {}).get(field_key)
        if status:
            status_code = str(status.get("status_code", ""))
            color = alert_status_color(status_code)
            if color is not None:
                item.setData(Qt.BackgroundRole, color)
                item.setToolTip(
                    f"目标进度：{alert_status_label(status_code)}\n"
                    f"完成率：{format_percent(status.get('completion_rate'))}\n"
                    f"时间进度：{format_percent(status.get('time_progress'))}"
                )
                return

        star_status = star_alerts.get(row_key, {})
        if field_key == "four_star_customer_count" and star_status.get("four_star_alert"):
            item.setData(Qt.BackgroundRole, QColor("#FFE4E6"))
            item.setToolTip("截至查询区间末，四星客户数连续三工作日未达标，已触发预警")
        elif field_key == "five_star_customer_count" and star_status.get("five_star_alert"):
            item.setData(Qt.BackgroundRole, QColor("#FFE4E6"))
            item.setToolTip("截至查询区间末，五星客户数连续三工作日未达标，已触发预警")

    def _build_export_cell_style(
        self,
        field_key: str,
        row: dict,
        target_alerts: dict[str, dict[str, dict]],
        star_alerts: dict[str, dict],
    ) -> dict:
        team_id = int(row.get("team_id", 0) or 0)
        manager_id = int(row.get("account_manager_id", 0) or 0)
        row_key = f"{team_id}:{manager_id}"

        status = target_alerts.get(row_key, {}).get(field_key)
        if status:
            color = alert_status_color(str(status.get("status_code", "")))
            if color is not None:
                return {"background": color.name()}

        star_status = star_alerts.get(row_key, {})
        if field_key == "four_star_customer_count" and star_status.get("four_star_alert"):
            return {"background": "#FFE4E6"}
        if field_key == "five_star_customer_count" and star_status.get("five_star_alert"):
            return {"background": "#FFE4E6"}
        return {}

    def on_query(self, *_args) -> None:
        selected_team_ids = self._checked_team_ids()
        if len(selected_team_ids) == 1:
            self.team_service.set_current_team_id(selected_team_ids[0])

        mode = self.mode_combo.currentText()
        custom_start = ""
        custom_end = ""
        if mode == self.MODE_CUSTOM:
            custom_start = self.custom_start.date().toString("yyyy-MM-dd")
            custom_end = self.custom_end.date().toString("yyyy-MM-dd")
            if custom_start > custom_end:
                QMessageBox.warning(self, "提示", "开始日期不能晚于结束日期")
                return

        try:
            result = self.record_service.get_query_summary_grouped_by_account_manager(
                mode=mode,
                base_date=self.base_date.date().toString("yyyy-MM-dd"),
                team_id=None,
                team_ids=selected_team_ids,
                custom_start=custom_start,
                custom_end=custom_end,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "查询失败", str(exc))
            return

        rows = result.get("rows", [])
        cross_cycle = bool(result.get("cross_cycle"))
        self._current_query_mode = mode
        self._current_query_start = str(result.get("start_date", ""))
        self._current_query_end = str(result.get("end_date", ""))
        target_alerts = {}
        if self.target_alert_service is not None:
            period_type = self._target_period_type(mode, cross_cycle)
            target_alerts = self.target_alert_service.get_query_alerts(
                period_type=period_type,
                start_date=self._current_query_start,
                end_date=self._current_query_end,
                rows=rows,
            )
        star_alerts = self._build_star_alert_map(rows, self._current_query_start, self._current_query_end)
        if self.target_alert_service is not None:
            self._current_alert_summary = list(
                self.target_alert_service.summarize_alerts(target_alerts, star_alerts).get("lines", [])
            )
        else:
            self._current_alert_summary = []

        self._current_render_rows = []
        self._current_cell_styles = []
        with batch_table_update(self.table):
            self.table.setRowCount(len(rows))
            for row_idx, row in enumerate(rows):
                values = self._build_table_values(row)
                self._current_render_rows.append(values)
                row_styles: list[dict] = []
                for col_idx, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    field_key = self.field_keys[col_idx]
                    row_styles.append(self._build_export_cell_style(field_key, row, target_alerts, star_alerts))
                    item.setTextAlignment(Qt.AlignCenter)
                    self._apply_alert_style(item, field_key, row, target_alerts, star_alerts)
                    self.table.setItem(row_idx, col_idx, item)
                self._current_cell_styles.append(row_styles)
            fit_table_columns(self.table, min_width=76, max_width=240, padding=26)

        self.range_info.setText(f"{self._current_query_start} ~ {self._current_query_end}")
        notice = ""
        if not selected_team_ids:
            notice = "当前未勾选团队，查询结果为空"
        elif cross_cycle:
            notice = "跨结算周期区间：目标完成进度不参与计算（已置空）"
        self.rule_banner.set_message(notice, "warning")
        self.rule_banner.setVisible(bool(notice))
        self._apply_summary(result.get("summary", {}), cross_cycle)

    def on_export_png_bundle(self) -> None:
        if self.report_image_service is None:
            QMessageBox.warning(self, "提示", "当前导出服务不可用")
            return
        if not self._current_render_rows:
            QMessageBox.warning(self, "提示", "当前没有可导出的查询汇总数据")
            return

        try:
            result = run_with_busy_button(
                self.export_png_btn, "导出中…",
                lambda: self.report_image_service.export_query_summary_bundle(
                    output_dir=resolve_image_output_dir(self.settings_service),
                    title="查询汇总总图",
                    mode=self._current_query_mode or self.mode_combo.currentText(),
                    start_date=self._current_query_start,
                    end_date=self._current_query_end,
                    headers=self.table_headers,
                    rows=self._current_render_rows,
                    cell_styles=self._current_cell_styles,
                    alert_summary=self._current_alert_summary,
                ), self,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", f"导出PNG总图失败：{exc}")
            return

        show_export_toast(self, "已生成查询汇总 PNG 总图", result["output_dir"])

    def on_reset(self) -> None:
        with self._batch_filters():
            self.mode_combo.setCurrentText(self.MODE_DAY)
            self.base_date.setDate(QDate.currentDate())
            self.custom_start.setDate(QDate.currentDate())
            self.custom_end.setDate(QDate.currentDate())
            self.team_selector.search.clear()
            self.team_selector.set_all_checked(True)
        self.on_mode_changed(self.mode_combo.currentText())

    def apply_import_context(self, context: dict) -> None:
        team_names = {str(name).strip() for name in (context.get("team_names", []) or []) if str(name).strip()}
        start_date = str(context.get("start_date", "")).strip()
        end_date = str(context.get("end_date", "")).strip()
        with self._batch_filters():
            self.team_selector.search.clear()
            items = [self.team_list.item(i) for i in range(self.team_list.count())]
            match_names = {str(item.data(Qt.UserRole + 1) or "").strip() for item in items} & team_names
            if match_names:
                for item in items:
                    match = str(item.data(Qt.UserRole + 1) or "").strip() in match_names
                    item.setCheckState(Qt.Checked if match else Qt.Unchecked)
            else:
                self.team_selector.set_all_checked(True)
            self.team_selector._update_count()
            if start_date and end_date:
                if start_date == end_date:
                    self.mode_combo.setCurrentText(self.MODE_DAY)
                    self.base_date.setDate(QDate.fromString(start_date, "yyyy-MM-dd"))
                else:
                    self.mode_combo.setCurrentText(self.MODE_CUSTOM)
                    self.custom_start.setDate(QDate.fromString(start_date, "yyyy-MM-dd"))
                    self.custom_end.setDate(QDate.fromString(end_date, "yyyy-MM-dd"))
        self.on_mode_changed(self.mode_combo.currentText())

    def apply_layout_profile(self, profile: LayoutProfile) -> None:
        self._layout_profile = profile
        factor = float(self.window().property("_view_scale_factor") or 1.0) if self.window() is not None else 1.0
        for edit in (self.base_date, self.custom_start, self.custom_end):
            configure_date_edit(edit, factor)
        fit_table_columns(self.table, min_width=76, max_width=240, padding=26)

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.base_date, self.custom_start, self.custom_end):
            configure_date_edit(edit, factor)
        row_height = max(24, int(round(30 * factor)))
        self.table.verticalHeader().setDefaultSectionSize(row_height)
        fit_table_columns(self.table, min_width=76, max_width=240, padding=26)
