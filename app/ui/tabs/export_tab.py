from __future__ import annotations

from pathlib import Path

from app.ui.primitives import CardFrame, InputGroup, ToggleGroup
from app.ui.ui_helpers import configure_date_edit
from app.ui.widgets.busy_feedback import run_with_busy_button
from app.ui.widgets.toast import show_export_toast
from app.utils.qt_compat import (
    QComboBox,
    QDate,
    QDateEdit,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class ExportTab(QWidget):
    def __init__(self, export_service, settings_service, team_service, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.export_service = export_service
        self.settings_service = settings_service
        self.team_service = team_service
        self._build_ui()
        self.reload_teams()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(10)

        wrapper = QWidget(self)
        wrapper.setMaximumWidth(860)
        root = QVBoxLayout(wrapper)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        group = CardFrame(
            "JSON 数据包导出",
            "导出单团队、单时间范围的标准化 JSON 数据包，文件名自动包含结算周期与日期范围。",
            margins=(16, 14, 16, 14),
            spacing=10,
            show_divider=True,
            parent=wrapper,
        )
        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)

        self.mode_combo = ToggleGroup(["某日", "周报", "月报", "自定义"], group)
        self.team_combo = QComboBox(group)

        self.base_date = configure_date_edit(QDateEdit(group))
        self.base_date.setDate(QDate.currentDate())

        self.custom_start = configure_date_edit(QDateEdit(group))
        self.custom_start.setDate(QDate.currentDate())

        self.custom_end = configure_date_edit(QDateEdit(group))
        self.custom_end.setDate(QDate.currentDate())

        self.output_dir = QLineEdit(group)
        from app.utils.paths import app_data_dir

        default_dir = self.settings_service.get("default_export_dir", "").strip() or str(app_data_dir("exports").resolve())
        self.output_dir.setText(default_dir)

        self.output_dir_group = InputGroup(self.output_dir, parent=group)
        self.browse_btn = self.output_dir_group.add_addon_button("浏览…", tooltip="选择导出目录")

        self.export_btn = QPushButton("导出 JSON", group)
        self.export_btn.setProperty("buttonRole", "primary")
        self.reset_btn = QPushButton("重置", group)
        self.reset_btn.setProperty("buttonRole", "secondary")

        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.addWidget(self.mode_combo)
        mode_row.addStretch(1)

        grid.addWidget(QLabel("导出模式", group), 0, 0)
        grid.addLayout(mode_row, 0, 1, 1, 3)

        grid.addWidget(QLabel("团队", group), 1, 0)
        grid.addWidget(self.team_combo, 1, 1, 1, 3)

        self.base_date_label = QLabel("基准日期", group)
        grid.addWidget(self.base_date_label, 2, 0)
        grid.addWidget(self.base_date, 2, 1)

        self.custom_start_label = QLabel("开始日期", group)
        self.custom_end_label = QLabel("结束日期", group)
        grid.addWidget(self.custom_start_label, 2, 0)
        grid.addWidget(self.custom_start, 2, 1)
        grid.addWidget(self.custom_end_label, 2, 2)
        grid.addWidget(self.custom_end, 2, 3)

        grid.addWidget(QLabel("导出目录", group), 3, 0)
        grid.addWidget(self.output_dir_group, 3, 1, 1, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        group.content_layout.addLayout(grid)
        group.footer_layout.addWidget(self.export_btn)
        group.footer_layout.addWidget(self.reset_btn)
        group.footer_layout.addStretch(1)

        root.addWidget(group)
        root.addStretch(1)
        outer.addWidget(wrapper)
        outer.addStretch(1)

        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        self.browse_btn.clicked.connect(self.on_browse)
        self.export_btn.clicked.connect(self.on_export)
        self.reset_btn.clicked.connect(self.on_reset)

    def _current_team_id(self) -> int:
        return int(self.team_combo.currentData() or 0)

    def reload_teams(self) -> None:
        teams = self.team_service.list_teams()
        self.team_combo.clear()
        for team in teams:
            label = f"{team['region']} / {team['team_name']} / {team['team_manager_name']}"
            self.team_combo.addItem(label, int(team["id"]))

        if self.team_combo.count() > 0:
            target = self.team_service.get_current_team_id()
            idx = 0
            for i in range(self.team_combo.count()):
                if int(self.team_combo.itemData(i) or 0) == target:
                    idx = i
                    break
            self.team_combo.setCurrentIndex(idx)

        self.on_mode_changed(self.mode_combo.currentText())

    def on_mode_changed(self, mode: str) -> None:
        is_custom = mode == "自定义"
        for widget in (self.custom_start_label, self.custom_start, self.custom_end_label, self.custom_end):
            widget.setVisible(is_custom)
        self.base_date_label.setText("锚点日期" if mode in {"周报", "月报"} else "基准日期")
        self.base_date_label.setVisible(not is_custom)
        self.base_date.setVisible(not is_custom)

    def on_browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择导出目录", self.output_dir.text().strip() or str(Path.cwd()))
        if path:
            self.output_dir.setText(path)

    def on_export(self) -> None:
        team_id = self._current_team_id()
        if team_id <= 0:
            QMessageBox.warning(self, "提示", "请先选择团队")
            return

        mode = self.mode_combo.currentText()
        custom_start = ""
        custom_end = ""
        if mode == "自定义":
            custom_start = self.custom_start.date().toString("yyyy-MM-dd")
            custom_end = self.custom_end.date().toString("yyyy-MM-dd")
            if custom_start > custom_end:
                QMessageBox.warning(self, "提示", "开始日期不能晚于结束日期")
                return

        ok, message, path = run_with_busy_button(
            self.export_btn, "导出中…", lambda: self.export_service.export_json(
                mode=mode, team_id=team_id, base_date=self.base_date.date().toString("yyyy-MM-dd"),
                custom_start=custom_start, custom_end=custom_end, output_dir=self.output_dir.text().strip(),
            ), self,
        )
        if ok:
            self.settings_service.set("default_export_dir", self.output_dir.text().strip())
            target = Path(path)
            show_export_toast(self, f"{message} · {target.name}", target.resolve().parent)
        else:
            QMessageBox.warning(self, "导出失败", message)

    def on_reset(self) -> None:
        self.mode_combo.setCurrentText("某日")
        self.base_date.setDate(QDate.currentDate())
        self.custom_start.setDate(QDate.currentDate())
        self.custom_end.setDate(QDate.currentDate())

    def apply_view_scale(self, factor: float) -> None:
        for edit in (self.base_date, self.custom_start, self.custom_end):
            configure_date_edit(edit, factor)
