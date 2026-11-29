from __future__ import annotations

from app.ui.motion import is_motion_enabled
from app.ui.theme import BORDER_DEFAULT, BRAND_PRIMARY, FG_MUTED
from app.ui.widgets.page_transition import play_page_transition
from app.ui.widgets.smooth_scroll import install_smooth_scroll
from app.utils.qt_compat import (
    QAbstractAnimation, QColor, QEasingCurve, QFont, QFrame, QHBoxLayout, QListWidget,
    QListWidgetItem, QPainter, QPen, QRect, QRectF, QScrollArea, QSize, QStackedWidget,
    QStyledItemDelegate, Qt, QVariantAnimation, QWidget, Signal,
)


_GROUPS = (
    ("组织与数据", ("团队配置管理", "本地数据管理")),
    ("数据汇总与接入", ("公司汇总", "JSON导入", "数据迁移（旧版JSON）", "冲突记录", "导入缺失检查")),
    ("字段与模板", ("字段与报表配置", "模板配置")),
    ("系统与审计", ("系统设置", "导入日志", "管理员操作日志")),
)

_GROUP_ROLE = Qt.UserRole + 1
_TOP_GAP_ROLE = Qt.UserRole + 2


class _AdminNavDelegate(QStyledItemDelegate):
    """Paints scaled group headers with hairlines and ensures clean row heights at every zoom."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scale = 1.0

    def set_scale(self, factor: float) -> None:
        self._scale = max(0.7, float(factor or 1.0))

    def sizeHint(self, option, index):  # noqa: N802
        if index.data(_GROUP_ROLE):
            has_gap = bool(index.data(_TOP_GAP_ROLE))
            height = max(30, int(round(38 * self._scale))) if has_gap else max(24, int(round(28 * self._scale)))
            return QSize(option.rect.width(), height)
        base = super().sizeHint(option, index)
        item_h = max(30, int(round(36 * self._scale)))
        return QSize(base.width(), max(base.height(), item_h))

    def paint(self, painter: QPainter, option, index) -> None:
        if not index.data(_GROUP_ROLE):
            super().paint(painter, option, index)
            return

        painter.save()
        rect = option.rect
        has_gap = bool(index.data(_TOP_GAP_ROLE))
        if has_gap:
            line_y = rect.top() + max(6, int(round(8 * self._scale)))
            painter.setPen(QPen(QColor(BORDER_DEFAULT), 1))
            painter.drawLine(rect.left() + 10, line_y, rect.right() - 10, line_y)

        font = QFont(option.font)
        font.setBold(True)
        font.setPixelSize(max(10, int(round(11.5 * self._scale))))
        painter.setFont(font)
        painter.setPen(QColor(FG_MUTED))

        left_pad = max(10, int(round(12 * self._scale)))
        bottom_pad = max(4, int(round(5 * self._scale)))
        top_offset = max(12, int(round(14 * self._scale))) if has_gap else max(2, int(round(4 * self._scale)))
        text_rect = QRect(
            rect.left() + left_pad,
            rect.top() + top_offset,
            max(10, rect.width() - left_pad - 8),
            max(12, rect.height() - top_offset - bottom_pad),
        )
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, str(index.data(Qt.DisplayRole) or ""))
        painter.restore()


class AdminNavListWidget(QListWidget):
    """Left admin navigation list painting a drift-free crimson capsule indicator directly."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("adminNavigation")
        self.setAccessibleName("管理中心导航")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._indicator_rect = QRectF()
        self._destination = QRectF()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutExpo)
        self._anim.valueChanged.connect(self._on_anim_value)
        self._anim.finished.connect(self._lock_endpoint)
        self.verticalScrollBar().valueChanged.connect(self.sync_indicator_now)

    def _target_rect(self) -> QRectF:
        item = self.currentItem()
        if item is None or item.data(Qt.UserRole) is None:
            return QRectF()
        rect = self.visualItemRect(item)
        if rect.isEmpty() or not self.viewport().rect().intersects(rect):
            return QRectF()
        pad = 5
        height = max(12, rect.height() - pad * 2)
        return QRectF(4.0, float(rect.top() + pad), 3.0, float(height))

    def _on_anim_value(self, value) -> None:
        self._indicator_rect = QRectF(value)
        self.viewport().update()

    def _lock_endpoint(self) -> None:
        self._destination = self._target_rect()
        self._indicator_rect = QRectF(self._destination)
        self.viewport().update()

    def animate_to_current(self, animate: bool = True) -> None:
        self._anim.stop()
        target = self._target_rect()
        self._destination = target
        if (not animate or self._indicator_rect.isEmpty() or target.isEmpty()
                or not self.isVisible() or not is_motion_enabled(self)):
            self._indicator_rect = QRectF(target)
            self.viewport().update()
            return
        self._anim.setStartValue(QRectF(self._indicator_rect))
        self._anim.setEndValue(QRectF(target))
        self._anim.start()

    def sync_indicator_now(self, *_args) -> None:
        self._anim.stop()
        self._lock_endpoint()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._anim.state() != QAbstractAnimation.Running:
            self._lock_endpoint()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.sync_indicator_now()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        target = self._target_rect()
        if not is_motion_enabled(self):
            self._anim.stop()
            self._destination = self._indicator_rect = target
        elif self._anim.state() != QAbstractAnimation.Running and self._indicator_rect != target:
            self._destination = self._indicator_rect = target
        elif self._anim.state() == QAbstractAnimation.Running and target != self._destination:
            self._anim.stop()
            self._destination = self._indicator_rect = target

        if not self._indicator_rect.isEmpty():
            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(BRAND_PRIMARY))
            painter.drawRoundedRect(self._indicator_rect, 1.5, 1.5)
            painter.end()


class AdminCenterTab(QWidget):
    """One navigation entry for the existing administration page instances."""

    page_changed = Signal(object)

    def __init__(self, admin_tabs, parent=None):
        super().__init__(parent)
        self.navigation = AdminNavListWidget(self)
        self._delegate = _AdminNavDelegate(self.navigation)
        self.navigation.setItemDelegate(self._delegate)
        self.stack = QStackedWidget(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.navigation)
        layout.addWidget(self.stack, 1)

        self._items = {}
        pages = dict(admin_tabs)
        first_group = True
        for heading, group in _GROUPS:
            matched = [(name, pages.pop(name)) for name in group if name in pages]
            if matched:
                self._add_group(heading, matched, add_top_gap=not first_group)
                first_group = False
        if pages:
            self._add_group("其他", list(pages.items()), add_top_gap=not first_group)

        self.navigation.currentRowChanged.connect(self._row_changed)
        install_smooth_scroll(self.navigation)
        self.apply_view_scale(1.0)
        if self.stack.count():
            self.select_page(self.current_page())

    def _add_group(self, heading, pages, add_top_gap: bool = False):
        if not pages:
            return
        header = QListWidgetItem(heading, self.navigation)
        header.setFlags(Qt.NoItemFlags)
        header.setData(_GROUP_ROLE, True)
        header.setData(_TOP_GAP_ROLE, bool(add_top_gap))
        for title, page in pages:
            viewport = QScrollArea(self.stack)
            viewport.setFrameShape(QFrame.NoFrame)
            viewport.setWidgetResizable(True)
            viewport.setWidget(page)
            index = self.stack.addWidget(viewport)
            item = QListWidgetItem(title, self.navigation)
            item.setData(Qt.UserRole, index)
            item.setToolTip(title)
            self._items[page] = item

    def current_page(self):
        viewport = self.stack.currentWidget()
        return viewport.widget() if viewport is not None else None

    def select_page(self, widget):
        item = self._items.get(widget)
        if item is None:
            return False
        self.navigation.setCurrentItem(item)
        return True

    def set_page_count(self, widget, count: int) -> None:
        item = self._items.get(widget)
        if item is not None:
            title = item.toolTip()
            item.setText("{}  ({})".format(title, count) if count > 0 else title)

    def _row_changed(self, row):
        item = self.navigation.item(row)
        index = item.data(Qt.UserRole) if item is not None else None
        if index is None:
            previous = self._items.get(self.current_page())
            if previous is not None:
                self.navigation.setCurrentItem(previous)
            return
        changed = index != self.stack.currentIndex()
        self.stack.setCurrentIndex(index)
        self.navigation.animate_to_current(animate=changed)
        if changed:
            play_page_transition(self.stack.currentWidget())
            self.page_changed.emit(self.current_page())

    def finish_transition(self) -> None:
        self.navigation.sync_indicator_now()

    def apply_view_scale(self, factor: float) -> None:
        scale = max(0.7, float(factor or 1.0))
        self._delegate.set_scale(scale)
        self.navigation.setFixedWidth(max(190, int(round(212 * scale))))
        self.navigation.doItemsLayout()
        self.navigation.sync_indicator_now()
