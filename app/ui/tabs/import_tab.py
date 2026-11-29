from __future__ import annotations

import os
from pathlib import Path

from app.ui.theme import (
    BORDER_INPUT, FG_MUTED, SEMANTIC_DANGER_BG, SEMANTIC_DANGER_FG, SEMANTIC_SUCCESS_BG,
    SEMANTIC_SUCCESS_FG, SEMANTIC_WARNING_BG, SEMANTIC_WARNING_FG,
)
from app.ui.ui_helpers import batch_table_update, fit_table_columns
from app.ui.widgets.busy_feedback import run_with_busy_button
from app.ui.widgets.toast import show_window_toast
from app.utils.qt_compat import (
    QAbstractItemView,
    QCheckBox,
    QColor,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPainter,
    QPen,
    QPushButton,
    Qt,
    Signal,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.utils.date_utils import settlement_cycle_display_code


class _JsonFileList(QListWidget):
    files_dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setAcceptDrops(True)
        self.setMinimumHeight(96)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.count() == 0:
            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.Antialiasing)
            rect = self.viewport().rect().adjusted(10, 8, -10, -8)
            pen = QPen(QColor(BORDER_INPUT), 1.5, Qt.DashLine)
            painter.setPen(pen)
            painter.drawRoundedRect(rect, 6, 6)
            painter.setPen(QColor(FG_MUTED))
            painter.drawText(rect, Qt.AlignCenter, "将 JSON 导出文件拖拽至此处，或点击上方「选择JSON文件」")
            painter.end()

    @staticmethod
    def _local_json_paths(event):
        return [
            url.toLocalFile() for url in event.mimeData().urls()
            if url.isLocalFile() and url.host().lower() in {"", "localhost"}
            and url.toLocalFile().lower().endswith(".json")
        ]

    def dragEnterEvent(self, event) -> None:
        if event.possibleActions() & Qt.CopyAction and self._local_json_paths(event):
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        self.dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        paths = [path for path in self._local_json_paths(event) if Path(path).is_file()]
        if event.possibleActions() & Qt.CopyAction and paths:
            self.files_dropped.emit(paths)
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()


class ImportTab(QWidget):
    import_finished = Signal()
    view_import_data_requested = Signal(dict)

    def __init__(self, import_service, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.import_service = import_service
        self.preview_rows: list[dict] = []
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        top = QHBoxLayout()
        self.select_btn = QPushButton("选择JSON文件")
        self.preview_btn = QPushButton("导入预览")
        self.clear_btn = QPushButton("清空列表")
        self.import_btn = QPushButton("确认导入")
        self.select_btn.setProperty("buttonRole", "secondary")
        self.preview_btn.setProperty("buttonRole", "secondary")
        self.clear_btn.setProperty("buttonRole", "danger")
        self.import_btn.setProperty("buttonRole", "primary")
        self.allow_mismatch = QCheckBox("允许模板版本不一致导入（管理员）")

        top.addWidget(self.select_btn)
        top.addWidget(self.preview_btn)
        top.addWidget(self.clear_btn)
        top.addWidget(self.import_btn)
        top.addWidget(self.allow_mismatch)
        top.addStretch()

        self.file_list = _JsonFileList()

        self.preview_table = QTableWidget(0, 11)
        self.preview_table.setHorizontalHeaderLabels(
            [
                "文件名",
                "导出 ID",
                "模板版本",
                "团队",
                "结算周期",
                "记录数",
                "开始日期",
                "结束日期",
                "版本匹配",
                "状态",
                "消息",
            ]
        )

        self.result_table = QTableWidget(0, 6)
        self.result_table.setHorizontalHeaderLabels(["导入时间", "文件名", "模板版本", "结果", "影响记录数", "消息"])
        for table in (self.preview_table, self.result_table):
            table.setEditTriggers(QAbstractItemView.NoEditTriggers)

        root.addLayout(top)
        root.addWidget(QLabel("待导入文件（支持拖拽 JSON 文件到此处）"))
        root.addWidget(self.file_list)
        root.addWidget(QLabel("导入预览"))
        root.addWidget(self.preview_table)
        root.addWidget(QLabel("导入结果"))
        root.addWidget(self.result_table)

        self.select_btn.clicked.connect(self.on_select_files)
        self.file_list.files_dropped.connect(self._add_files)
        self.preview_btn.clicked.connect(self.on_preview)
        self.clear_btn.clicked.connect(self.on_clear)
        self.import_btn.clicked.connect(self.on_import)

    def on_select_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "选择 JSON 文件", "", "JSON Files (*.json)")
        self._add_files(files)

    def _add_files(self, files) -> None:
        existing = {os.path.normcase(path) for path in self._paths()}
        for file_path in files:
            path = Path(file_path)
            if path.suffix.lower() != ".json" or not path.is_file():
                continue
            resolved = str(path.resolve())
            key = os.path.normcase(resolved)
            if key not in existing:
                self.file_list.addItem(resolved)
                existing.add(key)

    def _paths(self) -> list[str]:
        return [self.file_list.item(i).text() for i in range(self.file_list.count())]

    def on_preview(self) -> None:
        paths = self._paths()
        if not paths:
            QMessageBox.warning(self, "提示", "请先选择文件")
            return

        self._preview_files(paths, self.preview_btn)
        valid = sum(1 for x in self.preview_rows if x.get("is_valid"))
        mismatch = sum(1 for x in self.preview_rows if x.get("is_valid") and not x.get("template_match"))
        show_window_toast(
            self, f"预览完成 · 可导入 {valid - mismatch} · 模板不匹配 {mismatch} · 不可导入 {len(paths) - valid}",
            "warning" if mismatch or valid < len(paths) else "success",
        )

    def _preview_files(self, paths, button) -> None:
        def load():
            self.preview_rows = self.import_service.preview_files(paths)
            self._render_preview(self.preview_rows)

        run_with_busy_button(button, "预览中…", load, self)

    def on_clear(self) -> None:
        self.file_list.clear()
        self.preview_rows.clear()
        self.preview_table.setRowCount(0)
        self.result_table.setRowCount(0)

    def on_import(self) -> None:
        paths = self._paths()
        if not paths:
            QMessageBox.warning(self, "提示", "请先选择文件")
            return

        if not self.preview_rows or len(self.preview_rows) != len(paths):
            self._preview_files(paths, self.import_btn)

        valid_rows = [x for x in self.preview_rows if x.get("is_valid")]
        valid_paths = [x.get("file_path", "") for x in valid_rows if x.get("file_path")]
        if not valid_paths:
            QMessageBox.warning(self, "提示", "无可导入文件，请先修复预览错误")
            return

        mismatch = sum(1 for x in valid_rows if not x.get("template_match"))
        answer = QMessageBox.question(
            self,
            "确认导入",
            f"将导入 {len(valid_paths)} 个文件\n模板不匹配文件：{mismatch}\n是否继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        def apply_import():
            results = self.import_service.import_files(
                file_paths=valid_paths, allow_template_mismatch=self.allow_mismatch.isChecked(),
            )
            self._render_results(results)
            return results

        results = run_with_busy_button(self.import_btn, "导入中…", apply_import, self)
        self.import_finished.emit()

        detail = [x for x in results if str(x.get("message", "")).startswith("第")]
        file_failures = [
            x
            for x in results
            if x.get("result") == "failed"
            and not str(x.get("message", "")).startswith("第")
            and not str(x.get("message", "")).startswith("导入完成:")
        ]
        success = sum(1 for x in detail if x.get("result") in {"success", "updated"})
        failed = sum(1 for x in detail if x.get("result") == "failed") + len(file_failures)
        conflict = sum(1 for x in detail if x.get("result") == "conflict")
        skipped = sum(1 for x in detail if x.get("result") == "skipped")
        summary_lines = [
            f"明细条数：{len(detail)}",
            f"成功/更新：{success}",
            f"跳过：{skipped}",
            f"失败：{failed}",
            f"冲突：{conflict}",
        ]
        if file_failures:
            summary_lines.append(f"文件级失败：{len(file_failures)}（请查看下方明细）")
        if failed or conflict:
            QMessageBox.warning(self, "导入结果需核对", "\n".join(summary_lines))
        else:
            show_window_toast(self, "导入完成 · " + " · ".join(summary_lines), "success")

        if success > 0:
            context = self._build_view_context(valid_rows)
            if context["team_names"]:
                answer = QMessageBox.question(
                    self,
                    "查看导入数据",
                    "是否切换到查询汇总页查看本次导入数据？",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if answer == QMessageBox.Yes:
                    self.view_import_data_requested.emit(context)

    def _render_preview(self, rows: list[dict]) -> None:
        with batch_table_update(self.preview_table):
            self.preview_table.setRowCount(len(rows))
            for row_idx, row in enumerate(rows):
                if not row.get("is_valid"):
                    status, bg, fg = "不可导入", SEMANTIC_DANGER_BG, SEMANTIC_DANGER_FG
                elif row.get("template_match"):
                    status, bg, fg = "可导入", SEMANTIC_SUCCESS_BG, SEMANTIC_SUCCESS_FG
                else:
                    status, bg, fg = "模板不匹配", SEMANTIC_WARNING_BG, SEMANTIC_WARNING_FG
                values = [
                    row.get("file_name", ""), row.get("export_id", ""), row.get("template_version", ""),
                    row.get("team_name", ""), settlement_cycle_display_code(cycle_code=str(row.get("cycle_code", ""))),
                    str(row.get("record_count", 0)), row.get("start_date", ""), row.get("end_date", ""),
                    "是" if row.get("template_match") else "否", status, row.get("message", ""),
                ]
                for col_idx, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    if col_idx == 9:
                        item.setBackground(QColor(bg))
                        item.setForeground(QColor(fg))
                    self.preview_table.setItem(row_idx, col_idx, item)
            fit_table_columns(self.preview_table, min_width=76, max_width=240, padding=24)

    def _render_results(self, rows: list[dict]) -> None:
        with batch_table_update(self.result_table):
            self.result_table.setRowCount(len(rows))
            for row_idx, row in enumerate(rows):
                values = [
                    row.get("import_time", ""), row.get("file_name", ""), row.get("template_version", ""),
                    row.get("result", ""), str(row.get("affected_record_count", 0)), row.get("message", ""),
                ]
                for col_idx, value in enumerate(values):
                    self.result_table.setItem(row_idx, col_idx, QTableWidgetItem(str(value)))
            fit_table_columns(self.result_table, min_width=84, max_width=280, padding=24)

    @staticmethod
    def _build_view_context(valid_rows: list[dict]) -> dict:
        team_names = sorted(
            {str(row.get("team_name", "")).strip() for row in valid_rows if str(row.get("team_name", "")).strip()}
        )
        start_dates = sorted(
            [str(row.get("start_date", "")).strip() for row in valid_rows if str(row.get("start_date", "")).strip()]
        )
        end_dates = sorted(
            [str(row.get("end_date", "")).strip() for row in valid_rows if str(row.get("end_date", "")).strip()]
        )
        return {
            "team_names": team_names,
            "start_date": start_dates[0] if start_dates else "",
            "end_date": end_dates[-1] if end_dates else "",
        }
