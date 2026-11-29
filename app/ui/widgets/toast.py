from __future__ import annotations

import os
import weakref
from typing import Callable, Optional

from app.ui.motion import is_motion_enabled
from app.ui.theme import (
    BG_POPOVER, BORDER_DEFAULT, DESTRUCTIVE, FG_MUTED, FG_PRIMARY, INFO_FG,
    SUCCESS_FG, WARNING_FG,
)
from app.utils.qt_compat import (
    QEasingCurve, QEvent, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QMessageBox, QObject, QPoint, QPushButton, QTimer, Qt, QVariantAnimation, QWidget,
    is_qt_valid,
)


_LEVELS = {
    "info": ("i", INFO_FG),
    "success": ("✓", SUCCESS_FG),
    "warning": ("!", WARNING_FG),
    "error": ("×", DESTRUCTIVE),
}


class ToastBanner(QFrame):
    def __init__(self, manager, message, level, duration_ms, action_text, action_callback):
        super().__init__(manager.host)
        self._manager_ref = weakref.ref(manager)
        self._action = action_callback
        self._remaining = max(0, int(duration_ms))
        self._expires = self._remaining > 0
        self.closing = False
        self._animation = None
        self._effect = None
        self._destination = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.hide()

        icon_char, accent = _LEVELS.get(level, _LEVELS["info"])
        self.setObjectName("toastBanner")
        self.setStyleSheet(
            "QFrame#toastBanner { background: %s; border: 1px solid %s; "
            "border-left: 4px solid %s; border-radius: 8px; } "
            "QFrame#toastBanner QLabel#toastIcon { background: %s; color: #FFFFFF; "
            "border-radius: 9px; font-weight: 700; font-size: 11px; } "
            "QFrame#toastBanner QLabel#toastMessage { background: transparent; color: %s; } "
            "QFrame#toastBanner QPushButton#toastClose { background: transparent; border: none; "
            "color: %s; font-weight: 700; padding: 0px 4px; min-height: 20px; } "
            "QFrame#toastBanner QPushButton#toastClose:hover { color: %s; }"
            % (BG_POPOVER, BORDER_DEFAULT, accent, accent, FG_PRIMARY, FG_MUTED, FG_PRIMARY)
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 8, 8)
        layout.setSpacing(8)

        icon_label = QLabel(icon_char, self)
        icon_label.setObjectName("toastIcon")
        icon_label.setFixedSize(18, 18)
        icon_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_label)

        self.message_label = QLabel(message, self)
        self.message_label.setObjectName("toastMessage")
        self.message_label.setTextFormat(Qt.PlainText)
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label, 1)

        self.action_button = QPushButton(action_text, self)
        self.action_button.setProperty("buttonRole", "accent")
        self.action_button.setProperty("buttonSize", "sm")
        self.action_button.setProperty("_skip_scale_min_height", True)
        self.action_button.setVisible(bool(action_text and action_callback))
        self.action_button.clicked.connect(self._invoke_action)
        layout.addWidget(self.action_button)

        self.close_button = QPushButton("×", self)
        self.close_button.setObjectName("toastClose")
        self.close_button.setProperty("_skip_scale_min_height", True)
        self.close_button.setFixedSize(20, 20)
        self.close_button.setCursor(Qt.PointingHandCursor)
        self.close_button.setToolTip("关闭提示")
        self.close_button.clicked.connect(self.dismiss)
        layout.addWidget(self.close_button)

    @property
    def manager(self):
        return self._manager_ref()

    def _invoke_action(self) -> None:
        if not self.closing and self._action is not None:
            callback = self._action
            self._action = None
            self.dismiss()
            callback()

    def enterEvent(self, event) -> None:
        if is_qt_valid(self.timer) and self.timer.isActive():
            self._remaining = max(1, self.timer.remainingTime())
            self.timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self._expires and not self.closing and is_qt_valid(self.timer):
            self.timer.start(self._remaining)
        super().leaveEvent(event)

    def _stop_transition(self) -> None:
        if self._animation is not None:
            if is_qt_valid(self._animation):
                try:
                    self._animation.stop()
                    self._animation.deleteLater()
                except RuntimeError:
                    pass
            self._animation = None
        if self._effect is not None:
            if is_qt_valid(self):
                try:
                    self.setGraphicsEffect(None)
                except RuntimeError:
                    pass
            self._effect = None

    def _transition(self, target, duration, opacity=None, finished=None) -> None:
        if not is_qt_valid(self):
            return
        self._stop_transition()
        self._destination = target
        if not is_motion_enabled(self):
            self.move(target)
            if finished:
                finished()
            return
        start = self.pos()
        if opacity:
            self._effect = QGraphicsOpacityEffect(self)
            self._effect.setOpacity(opacity[0])
            self.setGraphicsEffect(self._effect)
        animation = QVariantAnimation(self)
        self._animation = animation
        animation.setDuration(duration)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.InCubic if self.closing else QEasingCurve.OutCubic)

        def frame(fraction):
            if not is_qt_valid(self):
                return
            self.move(round(start.x() + (target.x() - start.x()) * fraction),
                      round(start.y() + (target.y() - start.y()) * fraction))
            if opacity and self._effect is not None and is_qt_valid(self._effect):
                self._effect.setOpacity(opacity[0] + (opacity[1] - opacity[0]) * fraction)

        def done():
            if not is_qt_valid(self):
                return
            self._stop_transition()
            self.move(target)
            if finished:
                finished()

        animation.valueChanged.connect(frame)
        animation.finished.connect(done)
        animation.start()

    def place(self, target: QPoint) -> None:
        if self.closing or not is_qt_valid(self):
            return
        if self.isHidden():
            self.move(target - QPoint(0, 12))
            self.show()
            self.raise_()
            self._transition(target, 200, (0.0, 1.0))
            if self._expires and not self.underMouse() and is_qt_valid(self.timer):
                self.timer.start(self._remaining)
        elif self._destination != target:
            self._transition(target, 160)

    def dismiss(self) -> None:
        if self.closing or not is_qt_valid(self):
            return
        self.closing = True
        if is_qt_valid(self.timer):
            self.timer.stop()
        opacity = self._effect.opacity() if (self._effect is not None and is_qt_valid(self._effect)) else 1.0

        def _finish():
            mgr = self.manager
            if mgr is not None and is_qt_valid(mgr):
                mgr._remove(self)

        self._transition(self.pos() - QPoint(0, 10), 160, (opacity, 0.0), _finish)


class ToastManager(QObject):
    """Window-owned notification stack. At most three banners occupy the window."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._host_ref = weakref.ref(window)
        self._visible = []
        self._waiting = []
        self._destroyed = False
        window.installEventFilter(self)

    @property
    def host(self) -> Optional[QWidget]:
        if self._destroyed:
            return None
        w = self._host_ref()
        if w is None or not is_qt_valid(w):
            return None
        return w

    def _cleanup_all(self) -> None:
        self._destroyed = True
        for banner in list(self._visible) + list(self._waiting):
            if is_qt_valid(banner):
                try:
                    banner._stop_transition()
                    if is_qt_valid(banner.timer):
                        banner.timer.stop()
                except RuntimeError:
                    pass
        self._visible.clear()
        self._waiting.clear()

    @property
    def banners(self):
        return tuple(b for b in self._visible if is_qt_valid(b))

    def show(self, message: str, level: str = "info", duration_ms: int = 3000,
             action_text: str = "", action_callback: Optional[Callable[[], None]] = None):
        host = self.host
        if host is None:
            return None
        banner = ToastBanner(self, message, level, duration_ms, action_text, action_callback)
        self._waiting.append(banner)
        if len(self._waiting) > 3:
            dropped = self._waiting.pop(0)
            if is_qt_valid(dropped):
                dropped.deleteLater()
        self._advance()
        return banner

    def _remove(self, banner) -> None:
        if banner in self._visible:
            self._visible.remove(banner)
        elif banner in self._waiting:
            self._waiting.remove(banner)
        if is_qt_valid(banner):
            try:
                banner.hide()
                banner.deleteLater()
            except RuntimeError:
                pass
        if self.host is not None:
            self._advance()

    def _advance(self) -> None:
        if self.host is None:
            return
        self._visible = [b for b in self._visible if is_qt_valid(b)]
        self._waiting = [b for b in self._waiting if is_qt_valid(b)]
        while self._waiting and len(self._visible) < 3:
            self._visible.append(self._waiting.pop(0))
        self._layout()
        if self._waiting and self._visible:
            self._visible[0].dismiss()

    def _layout(self) -> None:
        host = self.host
        if host is None:
            return
        try:
            host_width = host.width()
            top_offset = 12
            brand = host.findChild(QWidget, "brandBar")
            if brand is not None and is_qt_valid(brand) and brand.isVisible():
                top_offset = 10 + brand.mapTo(host, QPoint(0, brand.height())).y()
            else:
                nav_bar = host.findChild(QWidget, "mainNavTabBar")
                if nav_bar is not None and is_qt_valid(nav_bar) and nav_bar.isVisible():
                    top_offset = 10 + nav_bar.mapTo(host, QPoint(0, nav_bar.height())).y()
        except RuntimeError:
            return
        y = top_offset
        for banner in list(self._visible):
            if not is_qt_valid(banner):
                continue
            try:
                width = min(max(120, host_width - 24), max(300, min(520, banner.sizeHint().width() + 32)))
                height = max(banner.minimumSizeHint().height(), banner.layout().heightForWidth(width))
                banner.resize(width, height)
                banner.place(QPoint(max(0, host_width - width - 14), y))
                y += height + 8
            except RuntimeError:
                continue

    def finish_transitions(self) -> None:
        """Apply a changed motion preference to banners already on screen."""
        for banner in self.banners:
            animation = banner._animation
            if animation is not None and is_qt_valid(animation):
                try:
                    animation.setCurrentTime(animation.duration())
                except RuntimeError:
                    pass

    def eventFilter(self, watched, event):
        if self._destroyed:
            return False
        try:
            etype = event.type()
            if etype == QEvent.Destroy:
                self._cleanup_all()
                return False
            host = self.host
            if host is None or not is_qt_valid(watched):
                return False
            if self._visible and etype in (QEvent.Resize, QEvent.Show, QEvent.LayoutRequest):
                self._layout()
            if etype == QEvent.DynamicPropertyChange and not is_motion_enabled(host):
                self.finish_transitions()
        except RuntimeError:
            return False
        return super().eventFilter(watched, event)


def show_window_toast(widget, message, level="info", duration_ms=3000,
                      action_text="", action_callback=None):
    current = widget
    while current is not None and is_qt_valid(current):
        manager = getattr(current, "toast_manager", None)
        if manager is not None and is_qt_valid(manager):
            return manager.show(message, level, duration_ms, action_text, action_callback)
        if hasattr(current, "statusBar"):
            try:
                current.statusBar().showMessage(message, duration_ms)
            except RuntimeError:
                pass
            return None
        try:
            current = current.parentWidget()
        except RuntimeError:
            return None
    return None


def show_export_toast(widget, message: str, output_dir) -> None:
    def open_directory():
        try:
            os.startfile(os.fspath(output_dir))
        except OSError as error:
            QMessageBox.warning(widget, "无法打开目录", str(error))

    show_window_toast(widget, message, "success", action_text="打开所在目录",
                      action_callback=open_directory)
