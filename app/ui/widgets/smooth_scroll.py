from __future__ import annotations

import weakref

from app.ui.motion import is_motion_enabled
from app.utils.qt_compat import (
    QAbstractAnimation,
    QAbstractItemView,
    QEasingCurve,
    QEvent,
    QObject,
    QScrollArea,
    QVariantAnimation,
    Qt,
    is_qt_valid,
)


class SmoothScrollFilter(QObject):
    """Lightweight 110ms OutCubic wheel scroll smoothing (zero-op when motion is off)."""

    def __init__(self, scroll_widget, duration_ms: int = 110) -> None:
        super().__init__(scroll_widget)
        self._widget_ref = weakref.ref(scroll_widget)
        self._duration_ms = max(60, int(duration_ms))
        self._target_value: int | None = None
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(self._duration_ms)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._apply_value)
        self._anim.finished.connect(self._on_finished)

        viewport = scroll_widget.viewport() if hasattr(scroll_widget, "viewport") else None
        if viewport is not None:
            viewport.installEventFilter(self)

    def _widget(self):
        w = self._widget_ref()
        return w if (w is not None and is_qt_valid(w)) else None

    def _apply_value(self, value) -> None:
        widget = self._widget()
        if widget is None:
            self._anim.stop()
            return
        bar = widget.verticalScrollBar()
        if bar is not None and is_qt_valid(bar):
            bar.setValue(int(round(float(value))))

    def _on_finished(self) -> None:
        self._target_value = None

    def eventFilter(self, watched, event) -> bool:
        if event.type() != QEvent.Wheel:
            return False
        widget = self._widget()
        if widget is None or not is_motion_enabled(widget):
            return False
        if event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return False
        delta = event.angleDelta().y()
        if delta == 0:
            return False
        bar = widget.verticalScrollBar()
        if bar is None or not bar.isVisible() or bar.maximum() <= bar.minimum():
            return False

        steps = delta / 120.0
        step_px = max(24, bar.singleStep() * 3) if bar.singleStep() < 16 else max(32, bar.singleStep() * 2)
        if isinstance(widget, QAbstractItemView) and widget.verticalScrollMode() == QAbstractItemView.ScrollPerItem:
            step_px = max(1, bar.singleStep() * 2)
        base = self._target_value if (self._anim.state() == QAbstractAnimation.Running and self._target_value is not None) else bar.value()
        target = int(round(base - steps * step_px))
        target = max(bar.minimum(), min(bar.maximum(), target))
        if target == bar.value() and self._anim.state() != QAbstractAnimation.Running:
            return False

        self._target_value = target
        self._anim.stop()
        self._anim.setStartValue(float(bar.value()))
        self._anim.setEndValue(float(target))
        self._anim.start()
        event.accept()
        return True


def install_smooth_scroll(widget) -> SmoothScrollFilter | None:
    if widget is None or not is_qt_valid(widget):
        return None
    if not isinstance(widget, (QScrollArea, QAbstractItemView)):
        return None
    existing = getattr(widget, "_smooth_scroll_filter", None)
    if existing is not None:
        return existing
    flt = SmoothScrollFilter(widget)
    widget._smooth_scroll_filter = flt
    return flt
