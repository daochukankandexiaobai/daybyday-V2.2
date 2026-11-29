from __future__ import annotations

from typing import Callable, Optional, TypeVar

from app.utils.qt_compat import QApplication, QEventLoop, QPushButton, Qt, QWidget


T = TypeVar("T")


def run_with_busy_button(
    button: QPushButton,
    busy_text: str,
    action: Callable[[], T],
    host_widget: Optional[QWidget] = None,
) -> T:
    """Paint pending feedback before a synchronous operation, then restore its caller."""
    old_text = button.text()
    enabled = button.isEnabledTo(button.parentWidget())
    button.setEnabled(False)
    button.setText(busy_text)
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        (host_widget or button).update()
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
        return action()
    finally:
        QApplication.restoreOverrideCursor()
        button.setText(old_text)
        button.setEnabled(enabled)
