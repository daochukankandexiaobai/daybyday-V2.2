from __future__ import annotations

from typing import Callable

from app.ui.theme import BRAND_PRIMARY
from app.utils.qt_compat import (
    QColor,
    QEvent,
    QLineEdit,
    QModelIndex,
    QObject,
    QPen,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableWidget,
    QTimer,
    Qt,
    Signal,
    qt_enum_value,
)


class EntryNavigationDelegate(QStyledItemDelegate):
    def __init__(self, navigator: "EntryNavigationHelper", parent=None) -> None:
        super().__init__(parent)
        self.navigator = navigator

    def paint(self, painter, option, index: QModelIndex) -> None:  # noqa: ANN001
        opt = QStyleOptionViewItem(option)
        selected = bool(opt.state & QStyle.State_Selected)
        opt.state &= ~QStyle.State_HasFocus
        if selected:
            opt.state &= ~QStyle.State_Selected
            painter.save()
            painter.fillRect(opt.rect, QColor("#FFFBF5"))
            painter.restore()
        super().paint(painter, opt, index)
        if selected:
            painter.save()
            pen = QPen(QColor(BRAND_PRIMARY), 2)
            pen.setJoinStyle(Qt.MiterJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(opt.rect.adjusted(1, 1, -1, -1))
            painter.restore()

    def createEditor(self, parent, option, index: QModelIndex):  # noqa: ANN001
        editor = super().createEditor(parent, option, index)
        if editor is not None and index.isValid():
            self.navigator.register_editor(editor, int(index.row()), int(index.column()))
        return editor

    def destroyEditor(self, editor, index):
        self.navigator.unregister_editor(id(editor))
        super().destroyEditor(editor, index)

    def eventFilter(self, watched, event):
        if self.navigator.handle_navigation(watched, event):
            return True
        return super().eventFilter(watched, event)


class EntryNavigationHelper(QObject):
    """集中处理录入表格键盘导航（Enter/Tab/方向键）。"""

    editor_changed = Signal()

    def __init__(
        self,
        table: QTableWidget,
        is_editable_cell: Callable[[int, int], bool],
        data_row_count_getter: Callable[[], int],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.table = table
        self.is_editable_cell = is_editable_cell
        self.data_row_count_getter = data_row_count_getter
        self._editor_positions: dict[int, tuple[int, int]] = {}
        self._active_editor = None
        self._install()

    def build_delegate(self) -> EntryNavigationDelegate:
        return EntryNavigationDelegate(self, self.table)

    def _install(self) -> None:
        self.table.installEventFilter(self)
        self.table.viewport().installEventFilter(self)
        self.table.setTabKeyNavigation(False)

    def register_editor(self, editor, row: int, col: int) -> None:  # noqa: ANN001
        key = id(editor)
        self._editor_positions[key] = (row, col)
        self._active_editor = editor
        editor.destroyed.connect(lambda *_: self.unregister_editor(key, notify=False))
        if isinstance(editor, QLineEdit):
            editor.setAlignment(Qt.AlignCenter)
            editor.setStyleSheet("QLineEdit:focus { border: 2px solid %s; padding: 0px 2px; }" % BRAND_PRIMARY)
            editor.textEdited.connect(lambda _text: self.editor_changed.emit())
            # Qt sets the model text after createEditor returns.
            QTimer.singleShot(0, lambda: editor.selectAll() if self._active_editor is editor and not editor.isModified() else None)

    def unregister_editor(self, key, notify=True):
        self._editor_positions.pop(key, None)
        if self._active_editor is not None and id(self._active_editor) == key:
            self._active_editor = None
            if notify:
                self.editor_changed.emit()

    def editor_has_changes(self) -> bool:
        editor = self._active_editor
        if not isinstance(editor, QLineEdit):
            return False
        pos = self._editor_positions.get(id(editor))
        item = self.table.item(*pos) if pos is not None else None
        return item is not None and editor.text() != item.text()

    def commit_active_editor(self) -> None:
        editor = self._active_editor
        if editor is not None:
            delegate = self.table.itemDelegate()
            delegate.commitData.emit(editor)
            delegate.closeEditor.emit(editor, QStyledItemDelegate.NoHint)

    def _editable_cells(self) -> list[tuple[int, int]]:
        rows = max(0, int(self.data_row_count_getter()))
        cols = self.table.columnCount()
        result: list[tuple[int, int]] = []
        for row in range(rows):
            for col in range(cols):
                if self.is_editable_cell(row, col):
                    result.append((row, col))
        return result

    def _next_cell(self, row: int, col: int) -> tuple[int, int] | None:
        cells = self._editable_cells()
        if not cells:
            return None
        try:
            idx = cells.index((row, col))
            return cells[(idx + 1) % len(cells)]
        except ValueError:
            return cells[0]

    def _prev_cell(self, row: int, col: int) -> tuple[int, int] | None:
        cells = self._editable_cells()
        if not cells:
            return None
        try:
            idx = cells.index((row, col))
            return cells[(idx - 1) % len(cells)]
        except ValueError:
            return cells[-1]

    def _next_in_col(self, row: int, col: int) -> tuple[int, int] | None:
        rows = max(0, int(self.data_row_count_getter()))
        for target in range(row + 1, rows):
            if self.is_editable_cell(target, col):
                return (target, col)
        return None

    def _prev_in_col(self, row: int, col: int) -> tuple[int, int] | None:
        for target in range(row - 1, -1, -1):
            if self.is_editable_cell(target, col):
                return (target, col)
        return None

    def _move_left(self, row: int, col: int) -> tuple[int, int] | None:
        for target in range(col - 1, -1, -1):
            if self.is_editable_cell(row, target):
                return (row, target)
        prev_cell = self._prev_cell(row, col)
        return prev_cell if prev_cell != (row, col) else None

    def _move_right(self, row: int, col: int) -> tuple[int, int] | None:
        cols = self.table.columnCount()
        for target in range(col + 1, cols):
            if self.is_editable_cell(row, target):
                return (row, target)
        next_cell = self._next_cell(row, col)
        return next_cell if next_cell != (row, col) else None

    def _apply_target(self, target: tuple[int, int] | None, start_edit: bool) -> bool:
        if target is None:
            return False
        row, col = target
        item = self.table.item(row, col)
        if item is None:
            return False
        self.table.setCurrentCell(row, col)
        self.table.scrollToItem(item)
        if start_edit:
            self.table.editItem(item)
        return True

    def _is_boundary_keep_editing(self, editor, key: int) -> bool:  # noqa: ANN001
        if not isinstance(editor, QLineEdit):
            return False
        if editor.hasSelectedText():
            return True
        text_len = len(editor.text())
        pos = int(editor.cursorPosition())
        if key == Qt.Key_Left:
            return pos > 0
        if key == Qt.Key_Right:
            return pos < text_len
        return False

    def _commit_editor_value(self, editor, row: int, col: int) -> None:  # noqa: ANN001
        if isinstance(editor, QLineEdit):
            item = self.table.item(row, col)
            if item is not None:
                item.setText(editor.text())

    def _handle_table_key(self, key: int, modifiers: int) -> bool:
        row = self.table.currentRow()
        col = self.table.currentColumn()
        if row < 0 or col < 0:
            return False
        if not self.is_editable_cell(row, col):
            target = self._next_cell(row, col)
            return self._apply_target(target, start_edit=False)

        shift = bool(modifiers & Qt.ShiftModifier)
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if shift:
                target = self._prev_in_col(row, col) or self._prev_cell(row, col)
            else:
                target = self._next_in_col(row, col) or self._next_cell(row, col)
            return self._apply_target(target, start_edit=True)
        if key == Qt.Key_Tab and not shift:
            return self._apply_target(self._next_cell(row, col), start_edit=True)
        if key in (Qt.Key_Backtab,):
            return self._apply_target(self._prev_cell(row, col), start_edit=True)
        if key == Qt.Key_Tab and shift:
            return self._apply_target(self._prev_cell(row, col), start_edit=True)
        if key == Qt.Key_Up:
            return self._apply_target(self._prev_in_col(row, col), start_edit=False)
        if key == Qt.Key_Down:
            return self._apply_target(self._next_in_col(row, col), start_edit=False)
        if key == Qt.Key_Left:
            return self._apply_target(self._move_left(row, col), start_edit=False)
        if key == Qt.Key_Right:
            return self._apply_target(self._move_right(row, col), start_edit=False)
        return False

    def _handle_editor_key(self, editor, row: int, col: int, key: int, modifiers: int) -> bool:  # noqa: ANN001
        shift = bool(modifiers & Qt.ShiftModifier)

        if key in (Qt.Key_Left, Qt.Key_Right) and self._is_boundary_keep_editing(editor, key):
            return False

        if key in (Qt.Key_Return, Qt.Key_Enter):
            target = self._prev_in_col(row, col) if shift else self._next_in_col(row, col)
            if target is None:
                target = self._prev_cell(row, col) if shift else self._next_cell(row, col)
            self._commit_editor_value(editor, row, col)
            editor.clearFocus()
            self.table.setFocus()
            return self._apply_target(target, start_edit=True)

        if key == Qt.Key_Tab and not shift:
            self._commit_editor_value(editor, row, col)
            editor.clearFocus()
            self.table.setFocus()
            return self._apply_target(self._next_cell(row, col), start_edit=True)

        if key in (Qt.Key_Backtab,) or (key == Qt.Key_Tab and shift):
            self._commit_editor_value(editor, row, col)
            editor.clearFocus()
            self.table.setFocus()
            return self._apply_target(self._prev_cell(row, col), start_edit=True)

        if key == Qt.Key_Up:
            self._commit_editor_value(editor, row, col)
            editor.clearFocus()
            self.table.setFocus()
            return self._apply_target(self._prev_in_col(row, col), start_edit=True)

        if key == Qt.Key_Down:
            self._commit_editor_value(editor, row, col)
            editor.clearFocus()
            self.table.setFocus()
            return self._apply_target(self._next_in_col(row, col), start_edit=True)

        if key == Qt.Key_Left:
            self._commit_editor_value(editor, row, col)
            editor.clearFocus()
            self.table.setFocus()
            return self._apply_target(self._move_left(row, col), start_edit=True)

        if key == Qt.Key_Right:
            self._commit_editor_value(editor, row, col)
            editor.clearFocus()
            self.table.setFocus()
            return self._apply_target(self._move_right(row, col), start_edit=True)

        return False

    def eventFilter(self, watched: QObject, event: QEvent):  # noqa: N802
        if self.handle_navigation(watched, event):
            return True
        return super().eventFilter(watched, event)

    def handle_navigation(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.KeyPress:
            return False

        key = int(event.key())
        modifiers = qt_enum_value(event.modifiers())
        nav_keys = {
            Qt.Key_Return,
            Qt.Key_Enter,
            Qt.Key_Tab,
            Qt.Key_Backtab,
            Qt.Key_Up,
            Qt.Key_Down,
            Qt.Key_Left,
            Qt.Key_Right,
        }
        if key not in nav_keys:
            return False

        if watched in (self.table, self.table.viewport()):
            return self._handle_table_key(key, modifiers)

        pos = self._editor_positions.get(id(watched))
        if pos is None:
            return False
        row, col = pos
        return self._handle_editor_key(watched, row, col, key, modifiers)

