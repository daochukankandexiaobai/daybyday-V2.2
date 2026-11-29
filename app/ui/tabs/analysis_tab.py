from __future__ import annotations

from contextlib import contextmanager

from app.fields.analysis_config_service import ANALYSIS_TYPE_RANKING, ANALYSIS_TYPE_TREND
from app.services.analytics_service import AnalyticsService
from app.ui.layout_profile import LayoutProfile
from app.ui.motion import animate_number_label
from app.ui.primitives import AlertBanner, CardFrame, Separator, ToggleGroup
from app.ui.ui_helpers import (
    apply_date_mode_visibility,
    configure_date_edit,
    populate_week_combo,
    sync_base_date_from_week_combo,
)
from app.ui.widgets.chart_widget import ChartWidget
from app.ui.widgets.sliding_tab_bar import SlidingTabBar
from app.ui.widgets.team_popover import TeamPopoverSelector
from app.utils.format_utils import format_int_display, format_money_display, format_percent
from app.utils.qt_compat import (
    QComboBox,
    QDate,
    QDateEdit,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    Qt,
)


class AnalysisTab(QWidget):
    MODE_DAY = "某日"
    MODE_WEEK = "周报"
    MODE_MONTH = "月报"
    MODE_CUSTOM = "自定义"
    TREND_CHART_KEY = "trend"

    def __init__(
        self,
        record_service,
        team_service,
        analytics_service: AnalyticsService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.record_service = record_service
        self.team_service = team_service
        self.analytics_service = analytics_service or AnalyticsService(record_service)

        self.week_options: list[dict[str, str]] = []
        self._updating_team_list = False
        self._current_query_rows: list[dict] = []
        self._current_trend_points: list[dict] = []
        self._kpi_value_labels: dict[str, QLabel] = {}
        self._funnel_rate_labels: dict[str, QLabel] = {}
        self._kpi_cells: list[QWidget] = []
        self._charts_available = True
        self._layout_profile: LayoutProfile | None = None

        self._build_ui()
        self.reload_teams()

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
        self.mode_combo.setCurrentText(self.MODE_MONTH)

        self.base_date_label = QLabel("锚点日期", self.filter_card)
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

        self.query_btn = QPushButton("查询", self.filter_card)
        self.query_btn.setProperty("buttonRole", "primary")
        self.reset_btn = QPushButton("重置", self.filter_card)
        self.reset_btn.setProperty("buttonRole", "secondary")
        self.toggle_kpi_btn = QPushButton("隐藏概览", self.filter_card)
        self.toggle_kpi_btn.setProperty("buttonRole", "ghost")
        self.toggle_kpi_btn.setCheckable(True)
        self.toggle_kpi_btn.setChecked(False)

        self.range_info = QLabel("", self.filter_card)
        self.range_info.setObjectName("hintText")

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
        bar.addWidget(self.toggle_kpi_btn)
        bar.addWidget(self.reset_btn)
        bar.addWidget(self.query_btn)
        self.filter_card.content_layout.addLayout(bar)

        self.rule_banner = AlertBanner("", variant="warning", parent=self)
        self.rule_banner.hide()

        # Single-layer 5x2 KPI grid inside ONE CardFrame (NO Card-in-Card)
        self.kpi_card = CardFrame(margins=(14, 10, 14, 10), spacing=6, parent=self)
        self.kpi_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.kpi_grid = QGridLayout()
        self.kpi_grid.setContentsMargins(0, 0, 0, 0)
        self.kpi_grid.setHorizontalSpacing(14)
        self.kpi_grid.setVerticalSpacing(8)
        self._build_kpi_cells()
        self.kpi_card.content_layout.addLayout(self.kpi_grid)

        # Charts occupy 65%+ of 1366x728 first screen
        self.chart_tabs = QTabWidget(self)
        self.chart_tabs.setTabBar(SlidingTabBar(self.chart_tabs))
        self.chart_tabs.setObjectName("chartTabs")
        self.chart_tabs.setDocumentMode(True)
        self.chart_tabs.setUsesScrollButtons(False)
        self.chart_tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._build_chart_tabs()

        self.page_layout.addWidget(self.filter_card)
        self.page_layout.addWidget(self.rule_banner)
        self.page_layout.addWidget(self.kpi_card)
        self.page_layout.addWidget(self.chart_tabs, 1)

        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        self.base_date.dateChanged.connect(self.on_base_date_changed)
        self.team_selector.selection_changed.connect(self.on_team_checked_changed)
        self.week_combo.currentIndexChanged.connect(self.on_week_selected)
        self.week_prev_btn.clicked.connect(self.on_prev_week)
        self.week_next_btn.clicked.connect(self.on_next_week)
        self.query_btn.clicked.connect(self.on_query)
        self.reset_btn.clicked.connect(self.on_reset)
        self.toggle_kpi_btn.toggled.connect(self.on_toggle_kpi_panel)
        self.trend_metric_combo.currentIndexChanged.connect(self._render_trend_chart)
        self.ranking_metric_combo.currentIndexChanged.connect(self._render_ranking_chart)
        self.ranking_top_n_combo.currentIndexChanged.connect(self._render_ranking_chart)

    def _build_kpi_cells(self) -> None:
        self._kpi_defs = [
            ("repayment_amount_total", "回款金额总计", True),
            ("loan_amount_total", "放款金额总计", False),
            ("visit_total", "上门量总计", False),
            ("signing_total", "签约量总计", False),
            ("repayment_customer_total", "回款客户数", False),
            ("signing_rate", "签约率", False),
            ("quality_visit_rate", "优质上门率", False),
            ("sales_conversion_rate", "销售转化率", False),
            ("warrant_conversion_rate", "权证转化率", False),
            ("target_progress", "目标完成进度", True),
        ]
        for idx, (key, title, emphasis) in enumerate(self._kpi_defs):
            cell = QWidget(self.kpi_card)
            cell.setObjectName("kpiCell")
            cell.setAttribute(Qt.WA_StyledBackground, True)
            if emphasis:
                cell.setProperty("kpiEmphasis", True)
            layout = QVBoxLayout(cell)
            layout.setContentsMargins(10 if emphasis else 2, 2, 4, 3)
            layout.setSpacing(3)
            t_lbl = QLabel(title, cell)
            t_lbl.setObjectName("kpiTitle")
            v_lbl = QLabel("-", cell)
            v_lbl.setObjectName("kpiValue")
            v_lbl.setProperty("_kpi_emphasis", bool(emphasis))
            font = v_lbl.font()
            font.setPointSizeF(12.0 if emphasis else 10.5)
            font.setBold(True)
            v_lbl.setFont(font)
            layout.addWidget(t_lbl)
            layout.addWidget(v_lbl)
            self._kpi_value_labels[key] = v_lbl
            self._kpi_cells.append(cell)
            row = 0 if idx < 5 else 2
            col = idx % 5
            self.kpi_grid.addWidget(cell, row, col)
            self.kpi_grid.setColumnStretch(col, 1)

        self.kpi_grid.addWidget(Separator("horizontal", self.kpi_card), 1, 0, 1, 5)

    def _build_chart_tabs(self) -> None:
        self._build_trend_tab()
        self._build_ranking_tab()
        self._build_funnel_tab()
        self._charts_available = (
            bool(getattr(self.trend_chart, "is_available", True))
            and bool(getattr(self.ranking_chart, "is_available", True))
            and bool(getattr(self.funnel_chart, "is_available", True))
        )

    def _build_trend_tab(self) -> None:
        trend_tab = QWidget(self.chart_tabs)
        layout = QVBoxLayout(trend_tab)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        lbl = QLabel("趋势指标", trend_tab)
        lbl.setObjectName("summaryTitle")
        bar.addWidget(lbl)
        self.trend_metric_combo = QComboBox(trend_tab)
        self.trend_metric_combo.setMinimumWidth(160)
        for text, key in self._trend_metric_options():
            self.trend_metric_combo.addItem(text, key)
        bar.addWidget(self.trend_metric_combo)
        bar.addStretch(1)

        self.trend_chart = ChartWidget(trend_tab)
        layout.addLayout(bar)
        layout.addWidget(self.trend_chart, 1)
        self.chart_tabs.addTab(trend_tab, "趋势")

    def _trend_metric_options(self) -> list[tuple[str, str]]:
        options: list[tuple[str, str]] = []
        for label, field_key in self.analytics_service.get_analysis_metric_options(ANALYSIS_TYPE_TREND):
            label = self._normalize_analysis_metric_label(label)
            options.append((f"{label}趋势", field_key))
        if not options:
            options.append(("回款金额趋势", "repayment_amount_daily"))
        return options

    @staticmethod
    def _normalize_analysis_metric_label(label: str) -> str:
        if label.startswith("当日"):
            label = label[2:]
        return label

    def _analysis_metric_label(self, field_key: str) -> str:
        return self._normalize_analysis_metric_label(self.analytics_service.get_metric_label(field_key))

    def _build_ranking_tab(self) -> None:
        ranking_tab = QWidget(self.chart_tabs)
        layout = QVBoxLayout(ranking_tab)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        lbl = QLabel("排行指标", ranking_tab)
        lbl.setObjectName("summaryTitle")
        bar.addWidget(lbl)
        self.ranking_metric_combo = QComboBox(ranking_tab)
        self.ranking_metric_combo.setMinimumWidth(160)
        for text, key in self._ranking_metric_options():
            self.ranking_metric_combo.addItem(text, key)
        bar.addWidget(self.ranking_metric_combo)

        top_lbl = QLabel("Top", ranking_tab)
        top_lbl.setObjectName("summaryTitle")
        bar.addWidget(top_lbl)
        self.ranking_top_n_combo = QComboBox(ranking_tab)
        for value in [5, 10, 20]:
            self.ranking_top_n_combo.addItem(str(value), value)
        self.ranking_top_n_combo.setCurrentIndex(1)
        bar.addWidget(self.ranking_top_n_combo)
        bar.addStretch(1)

        self.ranking_chart = ChartWidget(ranking_tab)
        layout.addLayout(bar)
        layout.addWidget(self.ranking_chart, 1)
        self.chart_tabs.addTab(ranking_tab, "排行")

    def _ranking_metric_options(self) -> list[tuple[str, str]]:
        options: list[tuple[str, str]] = []
        for label, field_key in self.analytics_service.get_analysis_metric_options(ANALYSIS_TYPE_RANKING):
            label = self._normalize_analysis_metric_label(label)
            options.append((f"{label} Top N", field_key))
        if not options:
            options.append(("回款金额 Top N", "repayment_amount"))
        return options

    def reload_field_config(self, *, refresh: bool = True) -> None:
        trend_current = str(self.trend_metric_combo.currentData() or "")
        ranking_current = str(self.ranking_metric_combo.currentData() or "")

        self.trend_metric_combo.blockSignals(True)
        self.trend_metric_combo.clear()
        trend_index = 0
        for idx, (text, key) in enumerate(self._trend_metric_options()):
            self.trend_metric_combo.addItem(text, key)
            if key == trend_current:
                trend_index = idx
        self.trend_metric_combo.setCurrentIndex(trend_index)
        self.trend_metric_combo.blockSignals(False)

        self.ranking_metric_combo.blockSignals(True)
        self.ranking_metric_combo.clear()
        ranking_index = 0
        for idx, (text, key) in enumerate(self._ranking_metric_options()):
            self.ranking_metric_combo.addItem(text, key)
            if key == ranking_current:
                ranking_index = idx
        self.ranking_metric_combo.setCurrentIndex(ranking_index)
        self.ranking_metric_combo.blockSignals(False)

        if refresh:
            self.on_query()

    def _build_funnel_tab(self) -> None:
        funnel_tab = QWidget(self.chart_tabs)
        layout = QHBoxLayout(funnel_tab)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(10)

        self.funnel_chart = ChartWidget(funnel_tab)
        self.funnel_chart.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.funnel_rate_group = CardFrame("关键转化率", margins=(14, 12, 14, 12), spacing=8, show_divider=True, parent=funnel_tab)
        self.funnel_rate_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.funnel_rate_group.setMinimumWidth(190)
        rate_form = QFormLayout()
        rate_form.setContentsMargins(0, 4, 0, 0)
        rate_form.setVerticalSpacing(10)
        for key, text in [
            ("signing_rate", "签约率"),
            ("sales_conversion_rate", "销售转化率"),
            ("warrant_conversion_rate", "权证转化率"),
        ]:
            label = QLabel("-")
            label.setObjectName("kpiValue")
            self._funnel_rate_labels[key] = label
            rate_form.addRow(text, label)
        self.funnel_rate_group.content_layout.addLayout(rate_form)
        self.funnel_rate_group.content_layout.addStretch(1)

        layout.addWidget(self.funnel_chart, 1)
        layout.addWidget(self.funnel_rate_group)
        self.chart_tabs.addTab(funnel_tab, "转化")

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

    def reload_teams(self) -> None:
        teams = self.team_service.list_teams()
        selected = self._checked_team_ids()
        all_selected = len(selected) == self.team_list.count()
        with self._batch_filters():
            self.team_selector.set_teams(teams, None if all_selected else selected)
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

    def _apply_kpi_cards(self, kpis: dict) -> None:
        money_keys = {"repayment_amount_total", "loan_amount_total"}
        int_keys = {"visit_total", "signing_total", "repayment_customer_total"}
        for key, label in self._kpi_value_labels.items():
            value = kpis.get(key)
            if key in money_keys:
                formatter = format_money_display
            elif key in int_keys:
                formatter = format_int_display
            else:
                formatter = format_percent
                if key == "target_progress" and kpis.get("cross_cycle"):
                    value = None
            animate_number_label(label, value, formatter)

    def _render_trend_chart(self, *_args) -> None:
        if not self._charts_available:
            self.trend_chart.clear_chart("未安装或未正确加载 matplotlib，图表不可用")
            return
        metric_key = str(self.trend_metric_combo.currentData() or "repayment_amount")
        y_label = self._analysis_metric_label(metric_key) if metric_key else "回款金额"
        title = f"{y_label}趋势（按天）"
        if not self._current_trend_points:
            self.trend_chart.clear_chart("当前条件下暂无趋势数据")
            return

        dates = [str(item.get("date", ""))[5:] for item in self._current_trend_points]
        values = [float(item.get(metric_key, 0) or 0) for item in self._current_trend_points]
        try:
            self.trend_chart.plot_line(
                dates=dates,
                series=[{"label": y_label, "values": values}],
                title=title,
                y_label=y_label,
            )
        except Exception as exc:  # noqa: BLE001
            self.trend_chart.clear_chart("趋势图渲染失败")
            self._set_rule_info(f"趋势图渲染失败：{exc}")

    def _render_ranking_chart(self, *_args, ranking=None) -> None:
        if not self._charts_available:
            self.ranking_chart.clear_chart("未安装或未正确加载 matplotlib，图表不可用")
            return
        metric_key = str(self.ranking_metric_combo.currentData() or "repayment_amount")
        top_n = int(self.ranking_top_n_combo.currentData() or 10)
        if ranking is None:
            ranking = self.analytics_service.get_ranking_by_account_manager(
                query_rows=self._current_query_rows,
                metric_key=metric_key,
                top_n=top_n,
            )
        if not ranking:
            self.ranking_chart.clear_chart("当前条件下暂无排行数据")
            return

        labels = [str(item.get("account_manager_name", "")) for item in ranking]
        values = [float(item.get("value", 0) or 0) for item in ranking]
        as_percent = self.analytics_service.is_percent_metric(metric_key)
        title = f"{self.ranking_metric_combo.currentText()}（Top {len(ranking)}）"
        try:
            self.ranking_chart.plot_horizontal_bar(
                labels=labels,
                values=values,
                title=title,
                x_label="占比" if as_percent else "数值",
                as_percent=as_percent,
            )
        except Exception as exc:  # noqa: BLE001
            self.ranking_chart.clear_chart("排行图渲染失败")
            self._set_rule_info(f"排行图渲染失败：{exc}")

    def _render_funnel_chart(self, *_args, funnel=None) -> None:
        if not self._charts_available:
            self.funnel_chart.clear_chart("未安装或未正确加载 matplotlib，图表不可用")
            for label in self._funnel_rate_labels.values():
                label.setText("-")
            return
        if funnel is None:
            funnel = self.analytics_service.get_funnel_metrics(self._current_query_rows)
        labels = ["上门量", "有效上门量", "签约量", "回款客户数"]
        values = [
            float(funnel.get("visit_count", 0) or 0),
            float(funnel.get("valid_visit_count", 0) or 0),
            float(funnel.get("signing_count", 0) or 0),
            float(funnel.get("repayment_customer_count", 0) or 0),
        ]
        if sum(values) <= 0:
            self.funnel_chart.clear_chart("当前条件下暂无转化数据")
            for label in self._funnel_rate_labels.values():
                label.setText("-")
            return

        try:
            self.funnel_chart.plot_funnel(labels=labels, values=values, title="转化分析")
            self._funnel_rate_labels["signing_rate"].setText(format_percent(funnel.get("signing_rate")) or "-")
            self._funnel_rate_labels["sales_conversion_rate"].setText(format_percent(funnel.get("sales_conversion_rate")) or "-")
            self._funnel_rate_labels["warrant_conversion_rate"].setText(format_percent(funnel.get("warrant_conversion_rate")) or "-")
        except Exception as exc:  # noqa: BLE001
            self.funnel_chart.clear_chart("转化图渲染失败")
            self._set_rule_info(f"转化图渲染失败：{exc}")

    def _set_rule_info(self, text: str) -> None:
        self.rule_banner.set_message(text, "warning")
        self.rule_banner.setVisible(bool(text))

    def on_toggle_kpi_panel(self, hidden: bool) -> None:
        self.kpi_card.setVisible(not hidden)
        self.toggle_kpi_btn.setText("显示概览" if hidden else "隐藏概览")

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
            query_result = self.record_service.get_query_summary_grouped_by_account_manager(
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

        cross_cycle = bool(query_result.get("cross_cycle"))
        self.range_info.setText(f"{query_result.get('start_date', '')} ~ {query_result.get('end_date', '')}")
        if not self._charts_available:
            self._set_rule_info("未安装或未正确加载 matplotlib，图表不可用")
        elif not selected_team_ids:
            self._set_rule_info("当前未勾选团队，分析结果为空")
        else:
            self._set_rule_info("跨结算周期区间：目标完成进度已置空" if cross_cycle else "")

        bundle = self.analytics_service.build_analysis_bundle(
            mode=mode,
            base_date=self.base_date.date().toString("yyyy-MM-dd"),
            team_ids=selected_team_ids,
            custom_start=custom_start,
            custom_end=custom_end,
            ranking_metric=str(self.ranking_metric_combo.currentData() or "repayment_amount"),
            top_n=int(self.ranking_top_n_combo.currentData() or 10),
            query_result=query_result,
        )
        self._current_query_rows = list(query_result.get("rows", []))
        self._current_trend_points = list(bundle.get("trend", []))
        self._apply_kpi_cards(bundle.get("kpis", {}))
        self._render_trend_chart()
        self._render_ranking_chart(ranking=bundle.get("ranking"))
        self._render_funnel_chart(funnel=bundle.get("funnel"))

    def on_reset(self) -> None:
        with self._batch_filters():
            self.mode_combo.setCurrentText(self.MODE_MONTH)
            self.base_date.setDate(QDate.currentDate())
            self.custom_start.setDate(QDate.currentDate())
            self.custom_end.setDate(QDate.currentDate())
            self.team_selector.search.clear()
            self.team_selector.set_all_checked(True)
        self.on_mode_changed(self.mode_combo.currentText())

    def apply_layout_profile(self, profile: LayoutProfile) -> None:
        self._layout_profile = profile
        factor = float(self.window().property("_view_scale_factor") or 1.0) if self.window() is not None else 1.0
        for edit in (self.base_date, self.custom_start, self.custom_end):
            configure_date_edit(edit, factor)

    def apply_view_scale(self, factor: float) -> None:
        scale = max(0.7, float(factor or 1.0))
        for edit in (self.base_date, self.custom_start, self.custom_end):
            configure_date_edit(edit, scale)
        kpi_scale = min(1.22, max(0.85, scale))
        for label in self._kpi_value_labels.values():
            emphasis = bool(label.property("_kpi_emphasis"))
            font = label.font()
            font.setPointSizeF((12.0 if emphasis else 10.5) * kpi_scale)
            font.setBold(True)
            label.setFont(font)
        self.filter_card.updateGeometry()
        self.kpi_card.updateGeometry()
        for chart in (self.trend_chart, self.ranking_chart, self.funnel_chart):
            chart.apply_view_scale(scale)
