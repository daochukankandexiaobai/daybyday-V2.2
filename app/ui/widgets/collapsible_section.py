from __future__ import annotations

from app.ui.motion import animate_max_height, is_motion_enabled
from app.ui.theme import FG_SECONDARY
from app.utils.qt_compat import (
    QColor,
    QEasingCurve,
    QHBoxLayout,
    QLabel,
    QPainter,
    QPainterPath,
    QPen,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QVariantAnimation,
    QWidget,
    Qt,
    Signal,
)


class _ChevronToggleButton(QToolButton):
    """Toggle button with a crisp anti-aliased rotating vector chevron (0° <-> 90°)."""

    def __init__(self, title: str, expanded: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("sectionToggle")
        self.setText(title)
        self.setCheckable(True)
        self.setChecked(bool(expanded))
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._angle = 90.0 if expanded else 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_angle)

    def _on_angle(self, value) -> None:
        self._angle = float(value)
        self.update()

    def set_chevron_expanded(self, expanded: bool) -> None:
        target = 90.0 if expanded else 0.0
        self._anim.stop()
        if not is_motion_enabled(self) or not self.isVisible():
            self._angle = target
            self.update()
            return
        self._anim.setStartValue(self._angle)
        self._anim.setEndValue(target)
        self._anim.start()

    def sizeHint(self):
        base = super().sizeHint()
        base.setWidth(base.width() + 20)
        return base

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx = self.width() - 14.0
        cy = self.height() / 2.0
        painter.translate(cx, cy)
        painter.rotate(self._angle)
        pen = QPen(QColor(FG_SECONDARY), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        path = QPainterPath()
        path.moveTo(-2.5, -4.0)
        path.lineTo(2.5, 0.0)
        path.lineTo(-2.5, 4.0)
        painter.drawPath(path)
        painter.end()


class AnimatedCollapsibleSection(QWidget):
    toggled = Signal(bool)

    def __init__(self, title, content=None, parent=None, expanded=True):
        super().__init__(parent)
        self._expanded = bool(expanded)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)
        header = QHBoxLayout()
        self.toggle_button = _ChevronToggleButton(title, expanded=self._expanded, parent=self)
        header.addWidget(self.toggle_button)
        self.summary_label = QLabel(self)
        self.summary_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.summary_label.setTextFormat(Qt.PlainText)
        header.addWidget(self.summary_label, 1)
        self._actions = QHBoxLayout()
        header.addLayout(self._actions)
        outer.addLayout(header)
        self.content = QWidget(self)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        if content is not None:
            self.content_layout.addWidget(content)
        outer.addWidget(self.content)
        self.toggle_button.clicked.connect(self.set_expanded)
        self._sync_header()
        self.content.setMaximumHeight(16777215 if expanded else 0)
        self.content.setVisible(bool(expanded))

    def add_action(self, widget):
        self._actions.addWidget(widget)

    def set_summary(self, text):
        self.summary_label.setText(text)
        self.summary_label.setToolTip(text)
        self.summary_label.setVisible(bool(text) and not self._expanded)

    def is_expanded(self):
        return self._expanded

    def _sync_header(self):
        self.toggle_button.setChecked(self._expanded)
        self.toggle_button.set_chevron_expanded(self._expanded)
        self.summary_label.setVisible(not self._expanded and bool(self.summary_label.text()))

    def set_expanded(self, expanded):
        expanded = bool(expanded)
        if self._expanded == expanded:
            return
        self._expanded = expanded
        self._sync_header()
        height = max(1, self.content_layout.sizeHint().height()) if expanded else 0

        def release_height():
            if self._expanded:
                self.content.setMaximumHeight(16777215)

        animate_max_height(self.content, height, on_finished=release_height)
        self.toggled.emit(expanded)
