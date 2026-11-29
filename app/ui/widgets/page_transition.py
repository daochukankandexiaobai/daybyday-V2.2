from __future__ import annotations

from app.ui.motion import is_motion_enabled
from app.ui.theme import BG_CANVAS
from app.utils.qt_compat import (
    QColor,
    QEasingCurve,
    QPainter,
    QPixmap,
    Qt,
    QVariantAnimation,
    QWidget,
    is_qt_valid,
)


class _PageTransitionOverlay(QWidget):
    """Transient QPixmap fade+rise overlay — never attaches QGraphicsEffect to underlying tables/charts."""

    def __init__(self, target: QWidget, pixmap: QPixmap, duration_ms: int = 120) -> None:
        super().__init__(target)
        self._pixmap = pixmap
        self._progress = 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, False)
        self.setGeometry(target.rect())

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(max(60, int(duration_ms)))
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_tick)
        self._anim.finished.connect(self._finish)
        self.show()
        self.raise_()
        self._anim.start()

    def _on_tick(self, value) -> None:
        self._progress = float(value)
        if is_qt_valid(self):
            self.update()

    def _finish(self) -> None:
        if is_qt_valid(self):
            self.hide()
            self.deleteLater()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(BG_CANVAS))
        opacity = 0.72 + 0.28 * self._progress
        offset_y = round(4.0 * (1.0 - self._progress))
        painter.setOpacity(opacity)
        painter.drawPixmap(0, offset_y, self._pixmap)
        painter.end()


def play_page_transition(page: QWidget | None, duration_ms: int = 120) -> None:
    """Run a 120ms lightweight pixmap reveal on page switch; zero-op when motion is off."""
    if page is None or not is_qt_valid(page) or not is_motion_enabled(page):
        return
    if not page.isVisible() or page.width() < 40 or page.height() < 40:
        return
    prev = getattr(page, "_page_transition_overlay", None)
    if prev is not None and is_qt_valid(prev):
        try:
            prev._anim.stop()
            prev.hide()
            prev.deleteLater()
        except RuntimeError:
            pass
    pixmap = page.grab()
    if pixmap.isNull():
        return
    overlay = _PageTransitionOverlay(page, pixmap, duration_ms=duration_ms)
    page._page_transition_overlay = overlay
