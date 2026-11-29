from __future__ import annotations

"""Win7 专用 Qt 兼容层（固定 PySide2）。

目标运行环境：Python 3.8 + PySide2 + Windows 7 x64。
本文件不再包含 PySide6 分支或动态 Qt 版本选择逻辑，以提升 PyInstaller 静态分析稳定性。
"""

from typing import Any

from PySide2.QtCore import (  # type: ignore
    Property, QAbstractAnimation, QByteArray, QDate, QDateTime, QEasingCurve, QElapsedTimer,
    QEvent, QEventLoop, QModelIndex, QObject, QParallelAnimationGroup, QPersistentModelIndex,
    QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSequentialAnimationGroup,
    QSize, Qt, QTimer, QVariantAnimation, Signal, Slot,
)
from PySide2.QtGui import (  # type: ignore
    QBrush, QColor, QCursor, QFont, QFontDatabase, QFontMetrics, QIcon, QImage, QKeySequence,
    QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap, QTextCharFormat,
)
from PySide2.QtWidgets import (  # type: ignore
    QAction,
    QAbstractItemView,
    QApplication,
    QCalendarWidget,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QButtonGroup,
    QPushButton,
    QProgressBar,
    QRadioButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QSpinBox,
    QStatusBar,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTabWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

try:
    import shiboken2  # type: ignore
except Exception:  # noqa: BLE001
    shiboken2 = None

QT_BINDING = "PySide2"


def is_qt_valid(obj: Any) -> bool:
    """安全判断 PySide2 底层 C++ 对象是否仍有效。"""
    if obj is None:
        return False
    if shiboken2 is not None:
        try:
            return bool(shiboken2.isValid(obj))
        except Exception:  # noqa: BLE001
            return False
    try:
        _ = obj.objectName()
        return True
    except RuntimeError:
        return False
    except Exception:  # noqa: BLE001
        return True


def app_exec(app: QApplication) -> int:
    """统一应用启动入口（PySide2）。"""
    return int(app.exec_())


def dialog_exec(dialog: QDialog) -> int:
    """统一对话框启动入口（PySide2）。"""
    return int(dialog.exec_())


def qt_enum_value(value: Any) -> int:
    """统一 Qt 枚举值读取。"""
    try:
        return int(value)
    except Exception:  # noqa: BLE001
        raw = getattr(value, "value", value)
        return int(raw)


__all__ = [
    "Property", "QAbstractAnimation", "QEasingCurve", "QElapsedTimer", "QEventLoop",
    "QParallelAnimationGroup", "QPersistentModelIndex", "QPoint", "QPointF",
    "QPropertyAnimation", "QRectF", "QSequentialAnimationGroup", "QSize", "QVariantAnimation",
    "QBrush", "QCursor", "QFontDatabase", "QLinearGradient", "QPainterPath", "QPalette",
    "QGraphicsOpacityEffect", "QMenu", "QProgressBar", "QStackedWidget", "QStyle",
    "QStyleOptionViewItem", "QTabBar", "QToolTip", "QAbstractItemView",
    "QCalendarWidget", "QTextCharFormat",
    "QT_BINDING",
    "Qt",
    "Signal",
    "Slot",
    "QDate",
    "QDateTime",
    "QByteArray",
    "QEvent",
    "QModelIndex",
    "QObject",
    "QRect",
    "QTimer",
    "QColor",
    "QFont",
    "QFontMetrics",
    "QIcon",
    "QImage",
    "QKeySequence",
    "QPainter",
    "QPen",
    "QPixmap",
    "QAction",
    "QApplication",
    "QCheckBox",
    "QComboBox",
    "QDateEdit",
    "QDialog",
    "QFileDialog",
    "QFrame",
    "QFormLayout",
    "QGridLayout",
    "QGroupBox",
    "QHeaderView",
    "QHBoxLayout",
    "QInputDialog",
    "QLabel",
    "QLineEdit",
    "QListWidget",
    "QListWidgetItem",
    "QMainWindow",
    "QMessageBox",
    "QButtonGroup",
    "QPushButton",
    "QRadioButton",
    "QScrollArea",
    "QShortcut",
    "QSizePolicy",
    "QSpinBox",
    "QStatusBar",
    "QStyledItemDelegate",
    "QSplitter",
    "QTabWidget",
    "QTableView",
    "QTableWidget",
    "QTableWidgetItem",
    "QTextEdit",
    "QToolButton",
    "QVBoxLayout",
    "QWidget",
    "app_exec",
    "dialog_exec",
    "is_qt_valid",
    "qt_enum_value",
]
