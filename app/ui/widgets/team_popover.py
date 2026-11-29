from __future__ import annotations

from typing import Iterable, Mapping, Optional

from app.ui.primitives import InputGroup, repolish
from app.utils.qt_compat import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPoint,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    Qt,
    Signal,
    is_qt_valid,
)


class _TeamPopupFrame(QFrame):
    closed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("teamPopoverPopup")

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.closed.emit()


class TeamPopoverSelector(QWidget):
    """Compact 32px dropdown trigger opening a searchable multi-select team popover."""

    selection_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self._dirty_while_open = False
        self._opening_snapshot: list[int] = []

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.trigger_btn = QPushButton("团队：全部 (0) ▾", self)
        self.trigger_btn.setProperty("buttonRole", "secondary")
        self.trigger_btn.setMinimumWidth(148)
        self.trigger_btn.setCursor(Qt.PointingHandCursor)
        self.trigger_btn.setAccessibleName("选择团队")
        self.trigger_btn.clicked.connect(self.toggle_popup)
        root.addWidget(self.trigger_btn)

        self.popup = _TeamPopupFrame(self)
        self.popup.setMinimumWidth(280)
        self.popup.setMaximumWidth(380)
        self.popup.closed.connect(self._on_popup_closed)

        pop_layout = QVBoxLayout(self.popup)
        pop_layout.setContentsMargins(10, 10, 10, 10)
        pop_layout.setSpacing(8)

        self.search_group = InputGroup(control_size="sm", parent=self.popup)
        self.search = self.search_group.line_edit
        self.search.setPlaceholderText("搜索区域或团队名称...")
        self.clear_search_btn = self.search_group.add_addon_button("×", tooltip="清空搜索")
        self.clear_search_btn.hide()
        self.clear_search_btn.clicked.connect(self.search.clear)
        pop_layout.addWidget(self.search_group)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)
        self.all_btn = QPushButton("全选", self.popup)
        self.all_btn.setProperty("buttonRole", "ghost")
        self.all_btn.setProperty("buttonSize", "sm")
        self.all_btn.setProperty("_skip_scale_min_height", True)
        self.clear_btn = QPushButton("清空", self.popup)
        self.clear_btn.setProperty("buttonRole", "ghost")
        self.clear_btn.setProperty("buttonSize", "sm")
        self.clear_btn.setProperty("_skip_scale_min_height", True)
        self.count_label = QLabel("已选 0/0", self.popup)
        self.count_label.setProperty("pillRole", "neutral")
        bar.addWidget(self.all_btn)
        bar.addWidget(self.clear_btn)
        bar.addStretch(1)
        bar.addWidget(self.count_label)
        pop_layout.addLayout(bar)

        self.list_widget = QListWidget(self.popup)
        self.list_widget.setObjectName("teamList")
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setMinimumHeight(140)
        self.list_widget.setMaximumHeight(240)
        pop_layout.addWidget(self.list_widget)

        self.search.textChanged.connect(self._filter)
        self.all_btn.clicked.connect(lambda: self.set_all_checked(True))
        self.clear_btn.clicked.connect(lambda: self.set_all_checked(False))
        self.list_widget.itemChanged.connect(self._item_changed)

    def toggle_popup(self) -> None:
        if self.popup.isVisible():
            self.popup.hide()
            return
        self.open_popup()

    def open_popup(self) -> None:
        self._opening_snapshot = self.checked_ids()
        self._dirty_while_open = False
        self.popup.adjustSize()
        width = max(290, self.trigger_btn.width() + 80)
        height = min(340, max(220, self.popup.sizeHint().height()))
        self.popup.resize(width, height)

        global_pos = self.trigger_btn.mapToGlobal(QPoint(0, self.trigger_btn.height() + 4))
        app = QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is not None:
            avail = screen.availableGeometry()
            x = max(avail.left() + 8, min(global_pos.x(), avail.right() - width - 8))
            y = global_pos.y()
            if y + height > avail.bottom() - 8:
                y = max(avail.top() + 8, self.trigger_btn.mapToGlobal(QPoint(0, -height - 4)).y())
            global_pos = QPoint(x, y)

        self.popup.move(global_pos)
        self.popup.show()
        self.search.setFocus()

    def _on_popup_closed(self) -> None:
        if self._dirty_while_open and self.checked_ids() != self._opening_snapshot:
            self._dirty_while_open = False
            self.selection_changed.emit()
        self._dirty_while_open = False

    def checked_ids(self) -> list[int]:
        return [int(item.data(Qt.UserRole)) for item in self._items() if item.checkState() == Qt.Checked]

    def set_teams(self, teams: Iterable[Mapping], checked_ids: Optional[Iterable[int]] = None) -> None:
        previous = self.checked_ids()
        checked = None if checked_ids is None else set(checked_ids)
        old_signals = self.list_widget.blockSignals(True)
        try:
            self.list_widget.clear()
            for team in teams:
                team_id = int(team["id"])
                name = str(team.get("team_name", ""))
                region = str(team.get("region", "") or "")
                label = "{} - {}".format(region, name) if region else name
                if int(team.get("is_active", 1)) == 0:
                    label += " [已归档]"
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, team_id)
                item.setData(Qt.UserRole + 1, name)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if checked is None or team_id in checked else Qt.Unchecked)
                self.list_widget.addItem(item)
        finally:
            self.list_widget.blockSignals(old_signals)
        self._filter(self.search.text())
        self._update_count()
        if previous != self.checked_ids():
            self.selection_changed.emit()

    def set_all_checked(self, checked: bool) -> None:
        new_state = Qt.Checked if checked else Qt.Unchecked
        changed = False
        old_signals = self.list_widget.blockSignals(True)
        try:
            for item in self._items():
                if item.checkState() != new_state:
                    item.setCheckState(new_state)
                    changed = True
        finally:
            self.list_widget.blockSignals(old_signals)
        self._update_count()
        if changed:
            if self.popup.isVisible():
                self._dirty_while_open = True
            else:
                self.selection_changed.emit()

    def _items(self):
        for index in range(self.list_widget.count()):
            yield self.list_widget.item(index)

    def _filter(self, text: str) -> None:
        query = text.strip().casefold()
        self.clear_search_btn.setVisible(bool(query))
        for item in self._items():
            item.setHidden(query not in item.text().casefold())

    def _update_count(self) -> None:
        total = self.list_widget.count()
        checked = self.checked_ids()
        count = len(checked)
        self.count_label.setText(f"已选 {count}/{total}")
        if total == 0:
            self.trigger_btn.setText("团队：暂无 ▾")
            self.trigger_btn.setProperty("buttonRole", "secondary")
        elif count == total:
            self.trigger_btn.setText(f"团队：全部 ({total}个) ▾")
            self.trigger_btn.setProperty("buttonRole", "secondary")
        elif count == 0:
            self.trigger_btn.setText("团队：未选择 ▾")
            self.trigger_btn.setProperty("buttonRole", "danger")
        elif count == 1:
            single_name = ""
            for item in self._items():
                if item.checkState() == Qt.Checked:
                    single_name = str(item.data(Qt.UserRole + 1) or item.text())
                    break
            short = single_name[:8] + "…" if len(single_name) > 9 else single_name
            self.trigger_btn.setText(f"团队：{short} ▾")
            self.trigger_btn.setProperty("buttonRole", "accent")
        else:
            self.trigger_btn.setText(f"团队：已选 {count}/{total} ▾")
            self.trigger_btn.setProperty("buttonRole", "accent")
        if is_qt_valid(self.trigger_btn):
            repolish(self.trigger_btn)

    def _item_changed(self, _item: QListWidgetItem) -> None:
        self._update_count()
        if self.popup.isVisible():
            self._dirty_while_open = True
        else:
            self.selection_changed.emit()
