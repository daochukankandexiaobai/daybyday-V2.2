from __future__ import annotations

import math
import os
from typing import Callable, Optional

from app.utils.qt_compat import (
    QAbstractAnimation, QApplication, QBrush, QColor, QEasingCurve, QGraphicsOpacityEffect,
    QLabel, QPalette, QPersistentModelIndex, QPoint, QPropertyAnimation, QTableView,
    QTableWidget, Qt, QVariantAnimation, QWidget, is_qt_valid,
)


def is_motion_enabled(widget: Optional[QWidget] = None) -> bool:
    platform = os.environ.get("QT_QPA_PLATFORM", "").split(":")[0].lower()
    if platform in ("offscreen", "minimal"):
        return False
    app = QApplication.instance()
    if app is not None:
        try:
            if app.platformName().lower() in ("offscreen", "minimal"):
                return False
        except RuntimeError:
            return False
    owner = widget
    if owner is None and app is not None:
        try:
            owner = QApplication.activeWindow()
        except RuntimeError:
            owner = None
    while owner is not None:
        if not is_qt_valid(owner):
            return False
        try:
            setting = getattr(owner, "_ui_animations_enabled", None)
            if setting is None:
                setting = owner.property("_ui_animations_enabled")
            if setting is not None:
                return setting not in (False, 0, "0")
            owner = owner.parentWidget()
        except RuntimeError:
            return False
    return True


def _stop(widget, key):
    if not is_qt_valid(widget):
        return
    state = getattr(widget, "_ui_motion", {}).get(key)
    if state and is_qt_valid(state[0]):
        try:
            state[0].stop()
        except RuntimeError:
            pass


def _start(widget, key, animation, duration, curve, finish, cleanup=None):
    if not is_qt_valid(widget):
        return None
    states = getattr(widget, "_ui_motion", None)
    if states is None:
        states = widget._ui_motion = {}
        # QWidget destruction retires attached effects and animations too.
        # Their stop notifications must no longer call into the dead owner.
        widget.destroyed.connect(lambda *_: states.clear())
    states[key] = (animation, finish)
    animation.setDuration(duration)
    animation.setEasingCurve(curve)

    def stopped(new, old):
        if new != QAbstractAnimation.Stopped or key not in states:
            return
        states.pop(key, None)
        if is_qt_valid(widget):
            if cleanup is not None:
                try:
                    cleanup()
                except RuntimeError:
                    pass
            try:
                if is_qt_valid(animation) and animation.currentTime() >= animation.duration():
                    finish()
            except RuntimeError:
                pass
        if is_qt_valid(animation):
            try:
                animation.deleteLater()
            except RuntimeError:
                pass

    animation.stateChanged.connect(stopped)
    animation.start()
    return animation


def finish_widget_motion(widget: QWidget) -> None:
    """Settle this widget's transitions immediately when motion is switched off."""
    if not is_qt_valid(widget):
        return
    for animation, _ in list(getattr(widget, "_ui_motion", {}).values()):
        if is_qt_valid(animation):
            try:
                animation.setCurrentTime(animation.duration())
            except RuntimeError:
                pass


def animate_max_height(widget: QWidget, target_height: int, duration_ms: int = 220,
                       on_finished: Optional[Callable[[], None]] = None):
    if not is_qt_valid(widget):
        return None
    _stop(widget, "height")
    height = max(0, int(target_height))
    start = 0 if widget.isHidden() else min(widget.height(), widget.maximumHeight())

    def finish():
        if not is_qt_valid(widget):
            return
        widget.setMaximumHeight(height)
        widget.setVisible(height > 0)
        if on_finished is not None:
            on_finished()

    if not is_motion_enabled(widget) or duration_ms <= 0 or height == start:
        finish()
        return None
    widget.setMaximumHeight(start)
    widget.show()
    anim = QPropertyAnimation(widget, b"maximumHeight", widget)
    anim.setStartValue(start)
    anim.setEndValue(height)
    return _start(widget, "height", anim, duration_ms, QEasingCurve.OutCubic, finish)


def fade_in_once(widget: QWidget, duration_ms: int = 160):
    if not is_qt_valid(widget):
        return None
    _stop(widget, "fade")
    if not is_motion_enabled(widget) or duration_ms <= 0 or widget.isWindow():
        return None
    if widget.graphicsEffect() is not None or isinstance(widget, QTableView) or widget.findChild(QTableView):
        return None
    if any("ChartWidget" in (cls.__name__ for cls in type(child).__mro__)
           for child in [widget] + widget.findChildren(QWidget)):
        return None
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)

    def detach():
        if is_qt_valid(widget) and widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)

    return _start(widget, "fade", anim, max(120, min(240, duration_ms)),
                  QEasingCurve.OutCubic, lambda: None, detach)


def animate_number_label(label: QLabel, target_value: Optional[float],
                         formatter: Callable[[Optional[float]], str], duration_ms: int = 260) -> None:
    if not is_qt_valid(label):
        return
    _stop(label, "number")
    old = label.property("_anim_numeric_value")

    def display(value):
        if not is_qt_valid(label):
            return
        label.setProperty("_anim_numeric_value", value)
        label.setText(formatter(value))

    def finish():
        display(target_value)

    if (not is_motion_enabled(label) or duration_ms <= 0 or old is None or target_value is None
            or not math.isfinite(old) or not math.isfinite(target_value) or old == target_value):
        finish()
        return
    anim = QVariantAnimation(label)
    anim.setStartValue(float(old))
    anim.setEndValue(float(target_value))
    anim.valueChanged.connect(display)
    _start(label, "number", anim, duration_ms, QEasingCurve.OutQuart, finish)


def shake_widget(widget: QWidget, amplitude: int = 6, duration_ms: int = 180) -> None:
    if not is_qt_valid(widget):
        return
    _stop(widget, "shake")
    if not is_motion_enabled(widget) or duration_ms <= 0 or not amplitude:
        return
    origin = widget.pos()
    anim = QPropertyAnimation(widget, b"pos", widget)
    anim.setStartValue(origin)
    for step, offset in ((.2, amplitude), (.4, -amplitude), (.6, amplitude // 2), (.8, -(amplitude // 2))):
        anim.setKeyValueAt(step, origin + QPoint(offset, 0))
    anim.setEndValue(origin)
    _start(widget, "shake", anim, duration_ms, QEasingCurve.Linear, lambda: None, lambda: widget.move(origin))


def flash_table_cell(table: QTableWidget, row: int, col: int, color_hex: str = "#FCA5A5",
                     duration_ms: int = 600) -> None:
    if not is_qt_valid(table):
        return
    _stop(table, "cell")
    item = table.item(row, col)
    if item is None or not is_motion_enabled(table) or duration_ms <= 0:
        return
    index = QPersistentModelIndex(table.model().index(row, col))
    original = item.data(Qt.BackgroundRole)
    base = item.background()
    end_color = (base.color() if base.style() != Qt.NoBrush else
                 table.palette().color(QPalette.AlternateBase if table.alternatingRowColors() and row % 2 else QPalette.Base))

    def paint(brush):
        if not is_qt_valid(table) or not index.isValid() or table.item(index.row(), index.column()) is not item:
            return
        blocked = table.blockSignals(True)
        try:
            item.setData(Qt.BackgroundRole, brush)
        finally:
            table.blockSignals(blocked)

    anim = QVariantAnimation(table)
    anim.setStartValue(QColor(color_hex))
    anim.setEndValue(end_color)
    anim.valueChanged.connect(lambda color: paint(QBrush(color)))
    paint(QBrush(QColor(color_hex)))
    _start(table, "cell", anim, duration_ms, QEasingCurve.OutCubic, lambda: None, lambda: paint(original))
