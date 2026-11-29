from __future__ import annotations

from typing import Iterable, Mapping, Optional

from app.utils.qt_compat import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QSizePolicy, Qt, QVBoxLayout, QWidget, Signal,
)


class TeamMultiSelectWidget(QWidget):
    """Search filters visibility only. Checked team IDs always span the full list."""

    selection_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(3)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索团队")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(40)
        self.search.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.all_btn = QPushButton("全选")
        self.clear_btn = QPushButton("清空")
        self.count_label = QLabel("已选 0/0")
        self.count_label.setProperty("pillRole", "neutral")
        toolbar.addWidget(self.search, 1)
        for button in (self.all_btn, self.clear_btn):
            button.setProperty("buttonRole", "ghost")
            toolbar.addWidget(button)
        toolbar.addWidget(self.count_label)
        layout.addLayout(toolbar)
        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(True)
        layout.addWidget(self.list_widget)
        self.search.textChanged.connect(self._filter)
        self.all_btn.clicked.connect(lambda: self.set_all_checked(True))
        self.clear_btn.clicked.connect(lambda: self.set_all_checked(False))
        self.list_widget.itemChanged.connect(self._item_changed)

    def checked_ids(self) -> list[int]:
        return [int(item.data(Qt.UserRole)) for item in self._items() if item.checkState() == Qt.Checked]

    def set_teams(self, teams: Iterable[Mapping], checked_ids: Optional[Iterable[int]] = None) -> None:
        """Populate in the caller's order. A missing selection initially checks every team."""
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
        """Apply the toolbar command to all teams, including search-hidden items."""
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
            self.selection_changed.emit()

    def _items(self):
        for index in range(self.list_widget.count()):
            yield self.list_widget.item(index)

    def _filter(self, text: str) -> None:
        query = text.strip().casefold()
        for item in self._items():
            item.setHidden(query not in item.text().casefold())

    def _update_count(self) -> None:
        self.count_label.setText("已选 {}/{}".format(len(self.checked_ids()), self.list_widget.count()))

    def _item_changed(self, _item: QListWidgetItem) -> None:
        self._update_count()
        self.selection_changed.emit()
