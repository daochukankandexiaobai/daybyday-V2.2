from __future__ import annotations

from typing import Iterable, Optional, Sequence, Tuple

from app.utils.qt_compat import (
    QButtonGroup,
    QEvent,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QObject,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Qt,
    Signal,
    is_qt_valid,
)


def repolish(widget: QWidget) -> None:
    """Re-apply dynamic-property QSS rules safely."""
    if not is_qt_valid(widget):
        return
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def set_field_invalid(widget: QWidget, invalid: bool) -> None:
    """Toggle shadcn-style invalid validation ring on any input or InputGroup."""
    if not is_qt_valid(widget):
        return
    widget.setProperty("invalid", bool(invalid))
    repolish(widget)


class Separator(QFrame):
    """Unified 1px hairline horizontal or vertical divider."""

    def __init__(self, orientation: str = "horizontal", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("separator")
        if orientation == "vertical":
            self.setFixedWidth(1)
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        else:
            self.setFixedHeight(1)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)


class CardFrame(QFrame):
    """Single-layer modern card primitive replacing notched Qt4 QGroupBox."""

    def __init__(
        self,
        title: str = "",
        description: str = "",
        *,
        margins: Tuple[int, int, int, int] = (14, 12, 14, 12),
        spacing: int = 8,
        show_divider: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("cardFrame")
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(*margins)
        self._root.setSpacing(spacing)

        self.header_widget: Optional[QWidget] = None
        self.header_actions_layout: Optional[QHBoxLayout] = None
        self.title_label: Optional[QLabel] = None
        self.description_label: Optional[QLabel] = None

        if title or description:
            self.header_widget = QWidget(self)
            header_row = QHBoxLayout(self.header_widget)
            header_row.setContentsMargins(0, 0, 0, 0)
            header_row.setSpacing(8)

            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(2)
            if title:
                self.title_label = QLabel(title, self.header_widget)
                self.title_label.setObjectName("cardTitle")
                text_col.addWidget(self.title_label)
            if description:
                self.description_label = QLabel(description, self.header_widget)
                self.description_label.setObjectName("cardDescription")
                self.description_label.setWordWrap(True)
                text_col.addWidget(self.description_label)
            header_row.addLayout(text_col, 1)

            self.header_actions_layout = QHBoxLayout()
            self.header_actions_layout.setContentsMargins(0, 0, 0, 0)
            self.header_actions_layout.setSpacing(6)
            header_row.addLayout(self.header_actions_layout)

            self._root.addWidget(self.header_widget)
            if show_divider:
                self._root.addWidget(Separator("horizontal", self))

        self.content_layout = QVBoxLayout()
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(spacing)
        self._root.addLayout(self.content_layout, 1)

        self.footer_layout = QHBoxLayout()
        self.footer_layout.setContentsMargins(0, 0, 0, 0)
        self.footer_layout.setSpacing(8)
        self._root.addLayout(self.footer_layout)


class ToggleGroup(QFrame):
    """Segmented mode selector with QComboBox-compatible text/index API."""

    currentTextChanged = Signal(str)
    currentIndexChanged = Signal(int)

    def __init__(
        self,
        options: Iterable[str | Tuple[str, object]] = (),
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toggleGroup")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setMinimumHeight(34)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(3, 3, 3, 3)
        self._layout.setSpacing(3)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QPushButton] = []
        self._texts: list[str] = []
        self._datas: list[object] = []
        self._current_index = -1

        self._group.buttonClicked.connect(self._on_button_clicked)
        if options:
            self.set_options(options)

    def set_options(self, options: Iterable[str | Tuple[str, object]]) -> None:
        for btn in self._buttons:
            self._group.removeButton(btn)
            self._layout.removeWidget(btn)
            btn.deleteLater()
        self._buttons.clear()
        self._texts.clear()
        self._datas.clear()
        self._current_index = -1

        for idx, item in enumerate(options):
            if isinstance(item, tuple):
                label, data = str(item[0]), item[1]
            else:
                label, data = str(item), str(item)
            btn = QPushButton(label, self)
            btn.setCheckable(True)
            btn.setProperty("toggleOption", True)
            btn.setProperty("_skip_scale_min_height", True)
            btn.setCursor(Qt.PointingHandCursor)
            self._group.addButton(btn, idx)
            self._layout.addWidget(btn)
            self._buttons.append(btn)
            self._texts.append(label)
            self._datas.append(data)

        if self._buttons:
            self.setCurrentIndex(0, emit=False)

    def addItems(self, items: Sequence[str]) -> None:  # noqa: N802
        self.set_options(items)

    def count(self) -> int:
        return len(self._buttons)

    def currentIndex(self) -> int:  # noqa: N802
        return self._current_index

    def currentText(self) -> str:  # noqa: N802
        if 0 <= self._current_index < len(self._texts):
            return self._texts[self._current_index]
        return ""

    def currentData(self) -> object:  # noqa: N802
        if 0 <= self._current_index < len(self._datas):
            return self._datas[self._current_index]
        return None

    def setCurrentIndex(self, index: int, emit: bool = True) -> None:  # noqa: N802
        if not (0 <= index < len(self._buttons)):
            return
        changed = index != self._current_index
        self._current_index = index
        self._buttons[index].setChecked(True)
        if changed and emit and not self.signalsBlocked():
            self.currentIndexChanged.emit(index)
            self.currentTextChanged.emit(self._texts[index])

    def setCurrentText(self, text: str) -> None:  # noqa: N802
        target = str(text or "")
        for idx, label in enumerate(self._texts):
            if label == target:
                self.setCurrentIndex(idx, emit=True)
                return

    def _on_button_clicked(self, button: QPushButton) -> None:
        idx = self._group.id(button)
        if idx >= 0 and idx != self._current_index:
            self._current_index = idx
            if not self.signalsBlocked():
                self.currentIndexChanged.emit(idx)
                self.currentTextChanged.emit(self._texts[idx])

    def apply_view_scale(self, factor: float) -> None:
        scale = max(0.7, float(factor or 1.0))
        self.setMinimumHeight(max(28, int(round(34 * scale))))
        for btn in self._buttons:
            btn.updateGeometry()
        self._layout.invalidate()
        self.updateGeometry()


class InputGroup(QFrame):
    """Single-bordered container pairing a borderless QLineEdit with inline addon buttons."""

    def __init__(
        self,
        line_edit: Optional[QLineEdit] = None,
        *,
        control_size: str = "md",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("inputGroup")
        self._control_size = control_size
        base_h = 36 if control_size == "lg" else (28 if control_size == "sm" else 32)
        self.setMinimumHeight(base_h)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(2, 1, 3, 1)
        self._layout.setSpacing(2)

        self.line_edit = line_edit if line_edit is not None else QLineEdit(self)
        self.line_edit.setParent(self)
        self.line_edit.setProperty("_in_input_group", True)
        self.line_edit.setProperty("_skip_scale_min_height", True)
        self.line_edit.installEventFilter(self)
        self._layout.addWidget(self.line_edit, 1)

    def add_addon_button(
        self,
        text: str,
        *,
        checkable: bool = False,
        tooltip: str = "",
        accessible_name: str = "",
    ) -> QToolButton:
        btn = QToolButton(self)
        btn.setText(text)
        btn.setCheckable(checkable)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setProperty("_skip_scale_min_height", True)
        if tooltip:
            btn.setToolTip(tooltip)
        if accessible_name:
            btn.setAccessibleName(accessible_name)
        self._layout.addWidget(btn)
        return btn

    def set_invalid(self, invalid: bool) -> None:
        set_field_invalid(self, invalid)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.line_edit:
            if event.type() == QEvent.FocusIn:
                self.setProperty("focused", True)
                repolish(self)
            elif event.type() == QEvent.FocusOut:
                self.setProperty("focused", False)
                repolish(self)
        return super().eventFilter(watched, event)

    def apply_view_scale(self, factor: float) -> None:
        scale = max(0.7, float(factor or 1.0))
        base_h = 36 if self._control_size == "lg" else (28 if self._control_size == "sm" else 32)
        self.setMinimumHeight(max(24, round(base_h * scale)))


_ALERT_ICONS = {
    "info": "i",
    "warning": "!",
    "danger": "×",
    "success": "✓",
}


class AlertBanner(QFrame):
    """Compact semantic inline alert bar (info / warning / danger / success)."""

    def __init__(
        self,
        message: str = "",
        variant: str = "info",
        *,
        action_text: str = "",
        action_callback=None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("alertBanner")
        self.setMinimumHeight(32)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(10, 5, 10, 5)
        self._layout.setSpacing(8)

        self.icon_label = QLabel("", self)
        self.icon_label.setFixedWidth(14)
        self.icon_label.setAlignment(Qt.AlignCenter)
        font = self.icon_label.font()
        font.setBold(True)
        self.icon_label.setFont(font)
        self._layout.addWidget(self.icon_label)

        self.message_label = QLabel(message, self)
        self.message_label.setWordWrap(True)
        self._layout.addWidget(self.message_label, 1)

        self.action_button = QPushButton(action_text, self)
        self.action_button.setProperty("buttonRole", "ghost")
        self.action_button.setProperty("buttonSize", "sm")
        self.action_button.setProperty("_skip_scale_min_height", True)
        self.action_button.setVisible(bool(action_text and action_callback))
        if action_callback is not None:
            self.action_button.clicked.connect(action_callback)
        self._layout.addWidget(self.action_button)

        self.set_variant(variant)

    def set_variant(self, variant: str) -> None:
        normalized = variant if variant in _ALERT_ICONS else "info"
        self.setProperty("alertVariant", normalized)
        self.icon_label.setText(_ALERT_ICONS[normalized])
        repolish(self)

    def set_message(self, message: str, variant: Optional[str] = None) -> None:
        self.message_label.setText(str(message or ""))
        if variant is not None:
            self.set_variant(variant)
