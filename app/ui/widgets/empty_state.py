from __future__ import annotations

from typing import Callable, Optional

from app.ui.motion import fade_in_once
from app.ui.theme import BG_CARD, BORDER_DEFAULT, FG_MUTED, FG_PRIMARY
from app.utils.qt_compat import (
    QColor, QEvent, QFrame, QLabel, QPainter, QPen, QPushButton, Qt, QVBoxLayout, QWidget,
)


class _EmptyIcon(QWidget):
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(FG_MUTED), 1.6))
        painter.drawRoundedRect(5, 4, 30, 24, 4, 4)
        painter.drawLine(11, 12, 29, 12)
        painter.drawLine(11, 19, 23, 19)
        painter.end()


class EmptyStateOverlay(QWidget):
    """Full-viewport translucent backdrop with a centered crisp empty-state card."""

    def __init__(
        self, view, title: str, description: str = "", action_text: str = "",
        action_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(view.viewport())
        self._view = view
        self._empty_override: Optional[bool] = None
        self.hide()
        self.setObjectName("emptyStateOverlay")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not (action_text and action_callback))
        self.setStyleSheet(
            "QWidget#emptyStateOverlay { background: rgba(248, 250, 252, 236); } "
            "QFrame#emptyStateCard { background: %s; border: 1px solid %s; border-radius: 8px; } "
            "QFrame#emptyStateCard QLabel#emptyTitle { color: %s; font-weight: 600; font-size: 14px; background: transparent; } "
            "QFrame#emptyStateCard QLabel#emptyDesc { color: %s; font-size: 12px; background: transparent; }"
            % (BG_CARD, BORDER_DEFAULT, FG_PRIMARY, FG_MUTED)
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setAlignment(Qt.AlignCenter)

        self.card = QFrame(self)
        self.card.setObjectName("emptyStateCard")
        self.card.setMinimumWidth(240)
        self.card.setMaximumWidth(380)
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(8)

        icon = _EmptyIcon(self.card)
        icon.setFixedSize(40, 32)
        layout.addWidget(icon, 0, Qt.AlignHCenter)

        self.title_label = QLabel(title, self.card)
        self.title_label.setObjectName("emptyTitle")
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        self.description_label = QLabel(description, self.card)
        self.description_label.setObjectName("emptyDesc")
        self.description_label.setAlignment(Qt.AlignCenter)
        self.description_label.setWordWrap(True)
        self.description_label.setVisible(bool(description))
        layout.addWidget(self.description_label)

        self.action_button = QPushButton(action_text, self.card)
        self.action_button.setProperty("buttonRole", "accent")
        self.action_button.setVisible(bool(action_text and action_callback))
        if action_callback:
            self.action_button.clicked.connect(lambda checked=False: action_callback())
        layout.addWidget(self.action_button, 0, Qt.AlignHCenter)
        outer.addWidget(self.card, 0, Qt.AlignCenter)

        view.viewport().installEventFilter(self)
        model = view.model()
        model.modelReset.connect(self.refresh)
        model.rowsInserted.connect(self.refresh)
        model.rowsRemoved.connect(self.refresh)
        self.refresh()

    def set_empty(self, empty: Optional[bool]) -> None:
        """Override placeholder/total rows; None resumes automatic row detection."""
        self._empty_override = empty
        self.refresh()

    def refresh(self, *unused) -> None:
        empty = self._empty_override
        if empty is None:
            empty = self._view.model().rowCount() == 0
        if not empty:
            self.hide()
            return
        self._center()
        if self.isHidden():
            self.show()
            self.raise_()
            if self.isVisible():
                fade_in_once(self)

    def _center(self) -> None:
        viewport = self.parentWidget()
        if viewport is not None:
            self.setGeometry(viewport.rect())

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Resize, QEvent.Show) and not self.isHidden():
            self._center()
        return super().eventFilter(watched, event)
