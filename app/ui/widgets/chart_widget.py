from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from app.ui.layout_profile import LayoutProfile
from app.ui.theme import (
    BG_CARD, BORDER_DEFAULT, BORDER_INPUT, BRAND_ACCENT_BORDER, BRAND_PRIMARY,
    CHART_PALETTE, FG_MUTED, FG_PRIMARY, FG_SECONDARY,
)
from app.utils.qt_compat import QLabel, QVBoxLayout, QWidget

try:
    import matplotlib
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    from matplotlib.font_manager import FontProperties
    from matplotlib.ticker import FuncFormatter

    matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    MATPLOTLIB_AVAILABLE = True
    MATPLOTLIB_ERROR = ""
except Exception as exc:  # noqa: BLE001
    MATPLOTLIB_AVAILABLE = False
    MATPLOTLIB_ERROR = str(exc)


def _format_axis_tick(value: float, _pos=None) -> str:
    if not math.isfinite(value):
        return ""
    abs_val = abs(value)
    if abs_val >= 10000:
        wan = value / 10000.0
        if abs(wan - round(wan)) < 1e-6:
            return f"{int(round(wan))}万"
        return f"{wan:.1f}万"
    if abs_val >= 1000:
        if abs(value - round(value)) < 1e-6:
            return f"{int(round(value)):,}"
        return f"{value:,.1f}"
    if abs(value - round(value)) < 1e-6:
        return str(int(round(value)))
    return f"{value:.1f}"


def _format_percent_tick(value: float, _pos=None) -> str:
    if not math.isfinite(value):
        return ""
    return f"{value * 100:.0f}%"


class ChartWidget(QWidget):
    """BI-grade trend, ranking and conversion charts drawn on the Qt5 raster canvas."""

    LINE_COLORS = CHART_PALETTE[:4]
    RANK_COLORS = (BRAND_PRIMARY, "#B8323E", "#CF5863")
    FUNNEL_COLORS = (BRAND_PRIMARY, "#BC5D60", "#A48369", "#56867E", "#0D9488")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._font_scale = 1.0
        self._last_plot = None
        self._pending_redraw = False
        self._chart_min_height = 240
        self.setMinimumHeight(self._chart_min_height)
        self._hover_lines = []
        self._hover_bars = []
        self._tooltip = None
        self._crosshair = None
        self._highlight_dot = None
        self._hover_key = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._message_label = QLabel(self)
        self._message_label.setWordWrap(True)
        self._message_label.hide()
        layout.addWidget(self._message_label)
        self.figure = self.canvas = self.axes = None
        if MATPLOTLIB_AVAILABLE:
            self.figure = Figure(figsize=(7.2, 4.0), dpi=100, facecolor=BG_CARD)
            self.canvas = FigureCanvas(self.figure)
            self.axes = self.figure.add_subplot(111)
            layout.addWidget(self.canvas, 1)
            self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
            self.canvas.mpl_connect("figure_leave_event", self._hide_tooltip)
            self.clear_chart()
        else:
            self._message_label.setText("未安装或未正确加载 matplotlib，图表不可用（{}）".format(MATPLOTLIB_ERROR))
            self._message_label.show()

    @property
    def is_available(self) -> bool:
        return MATPLOTLIB_AVAILABLE

    @property
    def unavailable_reason(self) -> str:
        return MATPLOTLIB_ERROR

    @staticmethod
    def _number(value) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return math.nan
        return number if math.isfinite(number) else math.nan

    @staticmethod
    def _fmt_number(value: float, as_percent: bool = False) -> str:
        if not math.isfinite(value):
            return "—"
        if as_percent:
            return f"{value * 100:.2f}%"
        if abs(value) >= 1000:
            if float(value).is_integer():
                return f"{int(value):,}"
            return f"{value:,.2f}"
        return str(int(value)) if float(value).is_integer() else f"{value:.2f}"

    def _base_font(self, default_size: float) -> float:
        return max(8.0, default_size * min(1.22, self._font_scale))

    @staticmethod
    def _tooltip_number(value: float, as_percent: bool = False) -> str:
        if not math.isfinite(value):
            return "—"
        number = Decimal(str(value))
        if as_percent:
            number *= 100
        return format(number.normalize(), ",f") + ("%" if as_percent else "")

    def clear_chart(self, message: str = "暂无数据") -> None:
        self._set_plot("clear", {"message": message})

    def plot_line(self, dates: list[str], series: list[dict[str, Any]], title: str, y_label: str = "") -> None:
        lines = [(str(item.get("label", "")), list(item.get("values") or [])) for item in (series or [])]
        self._set_plot("line", dict(dates=list(dates or []), series=lines, title=title, y_label=y_label))

    def plot_horizontal_bar(
        self, labels: list[str], values: list[float], title: str, x_label: str = "", as_percent: bool = False,
    ) -> None:
        self._set_plot("barh", dict(labels=list(labels or []), values=list(values or []),
                                    title=title, x_label=x_label, as_percent=as_percent))

    def plot_funnel(self, labels: list[str], values: list[float], title: str) -> None:
        self._set_plot("funnel", dict(labels=list(labels or []), values=list(values or []), title=title))

    def _set_plot(self, kind, data) -> None:
        self._last_plot = (kind, data)
        self._request_redraw()

    def _request_redraw(self) -> None:
        if self.canvas is None or self._last_plot is None:
            return
        self._pending_redraw = True
        if self.isVisible():
            self._render_cached()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._pending_redraw:
            self._render_cached()

    def _render_cached(self) -> None:
        kind, payload = self._last_plot
        self._pending_redraw = False
        self._hover_lines.clear()
        self._hover_bars.clear()
        self._tooltip = self._crosshair = self._highlight_dot = self._hover_key = None
        ax = self.axes
        ax.clear()
        ax.set_facecolor(BG_CARD)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("bottom", "left"):
            ax.spines[side].set_color(BORDER_INPUT)
        ax.tick_params(colors=FG_SECONDARY, labelsize=self._base_font(8.5))
        ax.set_axisbelow(True)
        ax.set_title(payload.get("title", ""), fontsize=self._base_font(11), fontweight="bold",
                     color=FG_PRIMARY, pad=12, loc="left")
        if kind == "clear":
            self._draw_empty(payload["message"])
        elif kind == "line":
            self._draw_lines(**payload)
        elif kind == "barh":
            self._draw_ranking(**payload)
        else:
            self._draw_funnel(**payload)
        self.canvas.draw_idle()

    def _draw_empty(self, message) -> None:
        self.axes.set_axis_off()
        self.axes.text(.5, .5, message, ha="center", va="center", fontsize=self._base_font(11),
                       color=FG_MUTED, transform=self.axes.transAxes)

    def _grid(self, axis: str) -> None:
        self.axes.grid(axis=axis, color=BORDER_DEFAULT, linestyle="--", linewidth=.8, alpha=.75)

    def _draw_lines(self, dates, series, title, y_label) -> None:
        single_point = len(dates) == 1
        for index, (name, data) in enumerate(series):
            values = [self._number(value) for value in data[:len(dates)]]
            if not any(math.isfinite(value) for value in values):
                continue
            x = list(range(len(values)))
            color = self.LINE_COLORS[index % len(self.LINE_COLORS)]
            self.axes.plot(
                x, values,
                marker="o",
                markersize=8 if single_point else 5,
                markeredgecolor=BG_CARD,
                markeredgewidth=1.4,
                linewidth=2.2,
                color=color,
                label=name,
            )
            if not single_point:
                self.axes.fill_between(x, values, color=color, alpha=.08)
            elif math.isfinite(values[0]):
                self.axes.annotate(
                    self._fmt_number(values[0]),
                    (0, values[0]),
                    xytext=(0, 10),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=self._base_font(9),
                    fontweight="bold",
                    color=FG_PRIMARY,
                )
            self._hover_lines.append((name, dates, values, color))
        if not self._hover_lines:
            self._draw_empty("当前条件下暂无趋势数据")
            return
        self._grid("y")
        self.axes.yaxis.set_major_formatter(FuncFormatter(_format_axis_tick))
        self.axes.set_ylabel(y_label, fontsize=self._base_font(9), color=FG_SECONDARY)
        if single_point:
            self.axes.set_xlim(-0.5, 0.5)
            self.axes.set_xticks([0])
            self.axes.set_xticklabels([dates[0]])
        else:
            step = max(1, math.ceil(len(dates) / 8)) if len(dates) > 10 else 1
            ticks = list(range(0, len(dates), step))
            if ticks[-1] != len(dates) - 1:
                ticks.append(len(dates) - 1)
            self.axes.set_xticks(ticks)
            self.axes.set_xticklabels([dates[i] for i in ticks], rotation=28 if step > 1 else 0,
                                      ha="right" if step > 1 else "center")
        self.axes.margins(y=0.14)
        if len(self._hover_lines) > 1:
            self.axes.legend(loc="best", fontsize=self._base_font(8.5), frameon=False)
        self.figure.tight_layout(pad=1.2, rect=[0.0, 0.0, 1.0, 0.96])

    def _draw_ranking(self, labels, values, title, x_label, as_percent) -> None:
        pairs = [(idx + 1, label, self._number(value)) for idx, (label, value) in enumerate(zip(labels, values))]
        if not pairs or not any(math.isfinite(n) for _, _, n in pairs):
            self._draw_empty("当前条件下暂无排行数据")
            return
        palette = [self.RANK_COLORS[i] if i < 3 else ("#64748B", "#94A3B8")[i % 2]
                   for i in range(len(pairs))]
        pairs.reverse()
        y = range(len(pairs))
        bars = self.axes.barh(y, [n if math.isfinite(n) else 0 for _, _, n in pairs], color=palette[::-1], height=0.62)
        ranked_labels = [f"{rank}. {label}" for rank, label, _ in pairs]
        self.axes.set_yticks(y)
        self.axes.set_yticklabels(ranked_labels)
        self.axes.set_xlabel(x_label, fontsize=self._base_font(9), color=FG_SECONDARY)
        self.axes.xaxis.set_major_formatter(FuncFormatter(_format_percent_tick if as_percent else _format_axis_tick))
        self._grid("x")
        left = min(.42, max(.18, .12 + max(len(str(lbl)) for lbl in ranked_labels) * .014))
        self.figure.subplots_adjust(left=left, right=.96, top=.88, bottom=.15)
        texts = []
        for i, (bar, (rank, label, n)) in enumerate(zip(bars, pairs)):
            text = self._fmt_number(n, as_percent)
            texts.append(text)
            x = bar.get_width()
            self.axes.annotate(text, (x, i), xytext=(5, 0), textcoords="offset points",
                               va="center", fontsize=self._base_font(8.5), color=FG_SECONDARY)
            self._hover_bars.append((bar, (x, i), f"#{rank} {label}\n{self._tooltip_number(n, as_percent)}"))
        lo = min(0, min(n for _, _, n in pairs if math.isfinite(n)))
        hi = max(0, max(n for _, _, n in pairs if math.isfinite(n)))
        renderer = self.canvas.get_renderer()
        font = FontProperties(size=self._base_font(8.5))
        text_width = max(renderer.get_text_width_height_descent(t, font, False)[0] for t in texts) + 12
        fraction = min(.8, max(.16, text_width / max(1, self.axes.bbox.width)))
        span = hi - lo or 1.
        self.axes.set_xlim(lo, hi + span * fraction / (1. - fraction))

    def _draw_funnel(self, labels, values, title) -> None:
        pairs = [(label, self._number(value)) for label, value in zip(labels, values)]
        if not pairs or not any(math.isfinite(n) for _, n in pairs):
            self._draw_empty("当前条件下暂无转化数据")
            return
        x = range(len(pairs))
        colors = [self.FUNNEL_COLORS[round(i * (len(self.FUNNEL_COLORS) - 1) / max(1, len(pairs) - 1))]
                  for i in x]
        bars = self.axes.bar(x, [n if math.isfinite(n) else 0 for _, n in pairs], color=colors, width=0.56)
        self.axes.set_xticks(x)
        self.axes.set_xticklabels([label for label, _ in pairs])
        self.axes.yaxis.set_major_formatter(FuncFormatter(_format_axis_tick))
        self._grid("y")
        for i, (bar, (label, n)) in enumerate(zip(bars, pairs)):
            text = self._fmt_number(n)
            hover = self._tooltip_number(n)
            if i:
                previous = pairs[i - 1][1]
                ratio = n / previous if previous > 0 and math.isfinite(n) else math.nan
                text += "\n" + self._fmt_number(ratio, True)
                hover += "\n较上一环节 " + self._fmt_number(ratio, True)
            anchor = (i, bar.get_height())
            self.axes.annotate(text, anchor, xytext=(0, 5), textcoords="offset points", ha="center",
                               va="bottom", fontsize=self._base_font(8.5), color=FG_SECONDARY)
            self._hover_bars.append((bar, anchor, "{}\n{}".format(label, hover)))
        self.axes.margins(y=.22)
        self.figure.tight_layout(pad=1.2, rect=[0.0, 0.0, 1.0, 0.96])

    def _hover_hit(self, event):
        if any(getattr(event, key, None) is None for key in ("xdata", "ydata", "x", "y")):
            return None
        if not math.isfinite(event.xdata) or not math.isfinite(event.ydata):
            return None
        if self._hover_lines:
            i = int(round(event.xdata))
            closest, distance = None, 16. ** 2
            for name, dates, values, color in self._hover_lines:
                if 0 <= i < len(values) and math.isfinite(values[i]):
                    px, py = self.axes.transData.transform((i, values[i]))
                    candidate = (px - event.x) ** 2 + (py - event.y) ** 2
                    if candidate < distance:
                        distance = candidate
                        closest = (
                            (i, values[i]),
                            "{}  {}\n{}".format(dates[i], name, self._tooltip_number(values[i])),
                            color,
                        )
            return closest
        for bar, anchor, text in self._hover_bars:
            if bar.contains_point((event.x, event.y)):
                return anchor, text, None
            if not bar.get_height() or not bar.get_width():
                px, py = self.axes.transData.transform(anchor)
                if (px - event.x) ** 2 + (py - event.y) ** 2 <= 25:
                    return anchor, text, None
        return None

    def _on_mouse_move(self, event) -> None:
        if self.axes is None or getattr(event, "inaxes", None) is not self.axes:
            self._hide_tooltip()
            return
        hit = self._hover_hit(event)
        if hit is None:
            self._hide_tooltip()
            return
        anchor, text, line_color = hit
        key = (anchor, text)
        if key == self._hover_key:
            return
        self._hover_key = key

        if line_color is not None:
            if self._crosshair is None:
                self._crosshair = self.axes.axvline(
                    anchor[0], color=BRAND_ACCENT_BORDER, linestyle="--", linewidth=1.0, zorder=15
                )
            else:
                self._crosshair.set_xdata([anchor[0], anchor[0]])
                self._crosshair.set_visible(True)
            if self._highlight_dot is None:
                (self._highlight_dot,) = self.axes.plot(
                    [anchor[0]], [anchor[1]],
                    marker="o", markersize=9, markerfacecolor=line_color,
                    markeredgecolor=BRAND_ACCENT_BORDER, markeredgewidth=3.0, zorder=18,
                )
            else:
                self._highlight_dot.set_data([anchor[0]], [anchor[1]])
                self._highlight_dot.set_markerfacecolor(line_color)
                self._highlight_dot.set_visible(True)

        if self._tooltip is None:
            self._tooltip = self.axes.annotate(
                "", anchor, xytext=(10, 10), textcoords="offset points",
                fontsize=self._base_font(9), color=BG_CARD, zorder=20,
                bbox=dict(boxstyle="round,pad=0.45", facecolor=FG_PRIMARY, edgecolor="none"),
            )
            self._tooltip.set_in_layout(False)
        left = event.x > self.axes.bbox.x0 + self.axes.bbox.width * .6
        below = event.y > self.axes.bbox.y0 + self.axes.bbox.height * .65
        self._tooltip.xy = anchor
        self._tooltip.set_position((-10 if left else 10, -10 if below else 10))
        self._tooltip.set_ha("right" if left else "left")
        self._tooltip.set_va("top" if below else "bottom")
        self._tooltip.set_text(text)
        self._tooltip.set_visible(True)
        self.canvas.draw_idle()

    def _hide_tooltip(self, event=None) -> None:
        changed = False
        if self._tooltip is not None and self._tooltip.get_visible():
            self._tooltip.set_visible(False)
            changed = True
        if self._crosshair is not None and self._crosshair.get_visible():
            self._crosshair.set_visible(False)
            changed = True
        if self._highlight_dot is not None and self._highlight_dot.get_visible():
            self._highlight_dot.set_visible(False)
            changed = True
        self._hover_key = None
        if changed and self.canvas is not None:
            self.canvas.draw_idle()

    def apply_layout_profile(self, profile: LayoutProfile) -> None:
        factor = float(self.window().property("_view_scale_factor") or 1.)
        height = max(210, round(profile.metrics.chart_min_height * factor))
        if height != self._chart_min_height:
            self._chart_min_height = height
            self.setMinimumHeight(height)
            self._request_redraw()

    def apply_view_scale(self, factor: float) -> None:
        scale = max(.7, float(factor))
        if self._font_scale != scale:
            self._font_scale = scale
            self._request_redraw()
