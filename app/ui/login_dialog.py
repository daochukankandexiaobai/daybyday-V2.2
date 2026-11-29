from __future__ import annotations

from app.ui.motion import shake_widget
from app.ui.primitives import AlertBanner, CardFrame, InputGroup, set_field_invalid
from app.utils.paths import brand_logo_path
from app.utils.qt_compat import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QPixmap, QPushButton,
    Qt, QVBoxLayout,
)


class LoginDialog(QDialog):
    def __init__(self, auth_service, parent=None) -> None:
        super().__init__(parent)
        self.auth_service = auth_service
        self.setWindowTitle("管理员身份验证")
        self.setModal(True)
        self.setFixedSize(400, 310)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        card = CardFrame(margins=(20, 18, 20, 16), spacing=10, parent=self)
        root.addWidget(card)

        heading = QHBoxLayout()
        heading.setSpacing(10)
        logo = QLabel(card)
        logo.setFixedSize(32, 32)
        logo.setAlignment(Qt.AlignCenter)
        image = QPixmap(str(brand_logo_path()))
        if not image.isNull():
            logo.setPixmap(image.scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        heading.addWidget(logo)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        title = QLabel("管理员身份验证", card)
        title.setObjectName("cardTitle")
        subtitle = QLabel("解锁后可进行团队、字段配置与公司汇总管理", card)
        subtitle.setObjectName("cardDescription")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        heading.addLayout(title_col, 1)
        card.content_layout.addLayout(heading)

        user_label = QLabel("用户名", card)
        user_label.setObjectName("summaryTitle")
        self.username_edit = QLineEdit("admin", card)
        self.username_edit.setProperty("controlSize", "lg")
        self.username_edit.setMinimumHeight(36)
        self.username_edit.setPlaceholderText("请输入管理员账号")

        pwd_label = QLabel("密码", card)
        pwd_label.setObjectName("summaryTitle")
        self.password_edit = QLineEdit(card)
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("请输入管理员密码")
        self.password_group = InputGroup(self.password_edit, control_size="lg", parent=card)
        self.show_password_button = self.password_group.add_addon_button(
            "显示",
            checkable=True,
            tooltip="显示或隐藏密码",
            accessible_name="显示密码",
        )

        card.content_layout.addWidget(user_label)
        card.content_layout.addWidget(self.username_edit)
        card.content_layout.addWidget(pwd_label)
        card.content_layout.addWidget(self.password_group)

        self.error_banner = AlertBanner("用户名或密码错误，请重试", variant="danger", parent=card)
        self.error_banner.hide()
        # Keep backward-compatible attribute name
        self.error_label = self.error_banner
        card.content_layout.addWidget(self.error_banner)

        card.content_layout.addStretch(1)

        self.cancel_btn = QPushButton("取消", card)
        self.cancel_btn.setProperty("buttonRole", "secondary")
        self.cancel_btn.setProperty("buttonSize", "lg")
        self.cancel_btn.setMinimumHeight(36)
        self.cancel_btn.setAutoDefault(False)

        self.ok_btn = QPushButton("登录解锁", card)
        self.ok_btn.setProperty("buttonRole", "primary")
        self.ok_btn.setProperty("buttonSize", "lg")
        self.ok_btn.setMinimumHeight(36)
        self.ok_btn.setDefault(True)

        card.footer_layout.addStretch(1)
        card.footer_layout.addWidget(self.cancel_btn)
        card.footer_layout.addWidget(self.ok_btn)

        self.ok_btn.clicked.connect(self.on_login)
        self.cancel_btn.clicked.connect(self.reject)
        self.show_password_button.toggled.connect(self._toggle_password)
        self.password_edit.textEdited.connect(self._clear_error)
        self.username_edit.textEdited.connect(self._clear_error)
        self.password_edit.setFocus()

    def _clear_error(self) -> None:
        self.error_banner.hide()
        set_field_invalid(self.username_edit, False)
        self.password_group.set_invalid(False)

    def _toggle_password(self, visible: bool) -> None:
        self.password_edit.setEchoMode(QLineEdit.Normal if visible else QLineEdit.Password)
        self.show_password_button.setText("隐藏" if visible else "显示")
        self.show_password_button.setAccessibleName("隐藏密码" if visible else "显示密码")
        self.password_edit.setFocus()

    def on_login(self) -> None:
        if self.auth_service.login(self.username_edit.text().strip(), self.password_edit.text()):
            self.accept()
            return
        self.error_banner.show()
        set_field_invalid(self.username_edit, False)
        self.password_group.set_invalid(True)
        self.password_edit.setFocus()
        self.password_edit.selectAll()
        shake_widget(self)
