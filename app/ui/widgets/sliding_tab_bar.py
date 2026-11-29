from __future__ import annotations

from app.ui.motion import is_motion_enabled
from app.ui.theme import BRAND_PRIMARY
from app.utils.qt_compat import (
    QAbstractAnimation, QColor, QEasingCurve, QFont, QFontMetrics, QPainter, QRectF, QSize, Qt, QTabBar, QVariantAnimation,
)


class SlidingTabBar(QTabBar):
    """Crisp bottom-bar tab indicator with zero-drift 140ms OutExpo slide."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._indicator_rect = QRectF()
        self._destination = QRectF()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutExpo)
        self._anim.valueChanged.connect(self._set_indicator)
        self._anim.finished.connect(self._lock_endpoint)
        self.currentChanged.connect(self._slide)
        self.setUsesScrollButtons(False)

    def tabSizeHint(self, index: int) -> QSize:  # noqa: N802
        base = super().tabSizeHint(index)
        text = self.tabText(index)
        if not text:
            return base
        font = QFont(self.font())
        font.setWeight(QFont.DemiBold)
        fm = QFontMetrics(font)
        # Measure with actual DemiBold font so mixed ASCII+CJK tabs (e.g. "JSON导出") fit cleanly
        # without overflowing 1366px @ 130% zoom or triggering ugly scroll buttons.
        pad_x = max(18, int(round(fm.height() * 1.25)))
        needed_w = fm.horizontalAdvance(text) + pad_x
        return QSize(needed_w, base.height())

    def _target(self) -> QRectF:
        index = self.currentIndex()
        if index < 0:
            return QRectF()
        rect = self.tabRect(index)
        if rect.isEmpty():
            return QRectF()
        inset = min(12, max(6, rect.width() // 5))
        width = max(12, rect.width() - 2 * inset)
        return QRectF(rect.left() + inset, rect.bottom() - 2.5, width, 2.5)

    def _set_indicator(self, rect) -> None:
        new_rect = QRectF(rect)
        previous = self._indicator_rect
        self._indicator_rect = new_rect
        dirty = previous.united(new_rect).toAlignedRect().adjusted(-2, -2, 2, 2)
        if not dirty.isEmpty():
            self.update(dirty)
        else:
            self.update()

    def _lock_endpoint(self) -> None:
        self._destination = self._target()
        self._set_indicator(self._destination)

    def _sync_idle(self) -> None:
        if self._anim.state() != QAbstractAnimation.Running:
            self._lock_endpoint()

    def _slide(self, _index: int) -> None:
        self._anim.stop()
        rect = self._target()
        self._destination = rect
        if (self._indicator_rect.isEmpty() or rect.isEmpty() or not self.isVisible()
                or not is_motion_enabled(self)):
            self._set_indicator(rect)
            return
        self._anim.setStartValue(QRectF(self._indicator_rect))
        self._anim.setEndValue(QRectF(rect))
        self._anim.start()

    def finish_transition(self) -> None:
        self._anim.stop()
        self._lock_endpoint()

    def tabLayoutChange(self) -> None:
        super().tabLayoutChange()
        self._sync_idle()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_idle()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_idle()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        rect = self._target()
        if not is_motion_enabled(self):
            self._anim.stop()
            self._destination = self._indicator_rect = rect
        elif self._anim.state() != QAbstractAnimation.Running and self._indicator_rect != rect:
            self._destination = self._indicator_rect = rect
        elif self._anim.state() == QAbstractAnimation.Running and rect != self._destination:
            # Layout shifted mid-flight (e.g. window resize): snap cleanly to avoid stale bar.
            self._anim.stop()
            self._destination = self._indicator_rect = rect

        if not self._indicator_rect.isEmpty():
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(BRAND_PRIMARY))
            painter.drawRoundedRect(self._indicator_rect, 1.25, 1.25)
            painter.end()
