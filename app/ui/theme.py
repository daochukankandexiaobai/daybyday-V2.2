from __future__ import annotations

from functools import lru_cache

from app.utils.paths import resource_path
from app.utils.qt_compat import (
    QApplication,
    QCalendarWidget,
    QColor,
    QDateEdit,
    QFont,
    QFontDatabase,
    Qt,
    QWidget,
)

# ---------------------------------------------------------------------------
# V3 Design System Semantic Tokens (shadcn nova + mira adapted for PySide2)
# ---------------------------------------------------------------------------
BG_CANVAS = "#F4F6F9"
BG_CARD = "#FFFFFF"
BG_POPOVER = "#FFFFFF"
BG_MUTED = "#F1F5F9"
BG_SUBTLE = "#F8FAFC"

FG_PRIMARY = "#0F172A"
FG_SECONDARY = "#334155"
FG_MUTED = "#64748B"

BRAND_PRIMARY = "#9A1622"
BRAND_PRIMARY_HOVER = "#B01927"
BRAND_PRIMARY_PRESSED = "#7A111A"
BRAND_ACCENT_BG = "#FFF5F6"
BRAND_ACCENT_HOVER = "#FDECEF"
BRAND_ACCENT_BORDER = "#E8B4BA"

BORDER_DEFAULT = "#E2E8F0"
BORDER_INPUT = "#CBD5E1"
BORDER_GRID = "#EEF2F6"
RING_FOCUS = "#9A1622"

DESTRUCTIVE = "#B91C1C"
DESTRUCTIVE_BG = "#FEE2E2"
SUCCESS_FG = "#166534"
SUCCESS_BG = "#DCFCE7"
WARNING_FG = "#92400E"
WARNING_BG = "#FEF3C7"
EXCELLENT_FG = "#115E59"
EXCELLENT_BG = "#CCFBF1"
INFO_FG = "#075985"
INFO_BG = "#E0F2FE"

CHART_PALETTE = ("#9A1622", "#2563EB", "#0D9488", "#D97706", "#475569")

# Spacing & Pinned Radius Ladder
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_6 = 24

RADIUS_XS = 4
RADIUS_SM = 6
RADIUS_MD = 8
RADIUS_LG = 10
RADIUS_PILL = 10

BASE_FONT_POINT_SIZE = 9.5

# Backward-compatible aliases used by existing modules
BRAND_TINT_BG = BRAND_ACCENT_BG
BRAND_TINT_HOVER = BRAND_ACCENT_HOVER
BRAND_TINT_BORDER = BRAND_ACCENT_BORDER
SURFACE_CANVAS = BG_CANVAS
SURFACE_CARD = BG_CARD
SURFACE_SUBTLE = BG_SUBTLE
SURFACE_HEADER = BG_MUTED
TEXT_PRIMARY = FG_PRIMARY
TEXT_SECONDARY = FG_SECONDARY
TEXT_MUTED = FG_MUTED
SEMANTIC_SUCCESS_BG, SEMANTIC_SUCCESS_FG = SUCCESS_BG, SUCCESS_FG
SEMANTIC_WARNING_BG, SEMANTIC_WARNING_FG = WARNING_BG, WARNING_FG
SEMANTIC_DANGER_BG, SEMANTIC_DANGER_FG = DESTRUCTIVE_BG, DESTRUCTIVE
SEMANTIC_EXCELLENT_BG, SEMANTIC_EXCELLENT_FG = EXCELLENT_BG, EXCELLENT_FG
SEMANTIC_INFO_BG, SEMANTIC_INFO_FG = INFO_BG, INFO_FG

FONT_CANDIDATES = (
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "PingFang SC",
    "Noto Sans CJK SC",
    "Segoe UI",
    "SimHei",
)

_RESOLVED_FONT_CACHE: str | None = None


def resolve_ui_font_family() -> str:
    """Resolve a crisp CJK sans-serif font family, never falling back to SimSun."""
    global _RESOLVED_FONT_CACHE
    if _RESOLVED_FONT_CACHE is not None:
        return _RESOLVED_FONT_CACHE
    try:
        db = QFontDatabase()
        available = set(db.families())
        for candidate in FONT_CANDIDATES:
            if candidate in available:
                _RESOLVED_FONT_CACHE = candidate
                return candidate
        # Match localized font names on Chinese Windows builds (e.g. 微软雅黑)
        for family in db.families():
            lowered = family.lower()
            if "yahei" in lowered or "微软雅黑" in family:
                _RESOLVED_FONT_CACHE = family
                return family
    except Exception:  # noqa: BLE001
        pass
    _RESOLVED_FONT_CACHE = "Microsoft YaHei"
    return _RESOLVED_FONT_CACHE


def install_app_font(app: QApplication, factor: float = 1.0) -> QFont:
    """Install anti-aliased sans-serif application font scaled by factor."""
    family = resolve_ui_font_family()
    target_pt = max(7.5, min(18.0, float(BASE_FONT_POINT_SIZE) * float(factor or 1.0)))
    font = QFont(family)
    font.setPointSizeF(target_pt)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setProperty("_scale_base_font_family", family)
    app.setProperty("_scale_base_font_size", float(BASE_FONT_POINT_SIZE))
    app.setFont(font)
    return font


def _font_family_css() -> str:
    primary = resolve_ui_font_family()
    ordered = [primary] + [f for f in FONT_CANDIDATES if f != primary]
    return ", ".join(f'"{name}"' for name in ordered)


@lru_cache(maxsize=12)
def build_app_stylesheet(scale_factor: float = 1.0) -> str:
    """Build global QApplication stylesheet adhering to V3 semantic tokens & radius ladder."""
    scale = max(0.7, min(1.5, float(scale_factor or 1.0)))

    def px(value: int) -> str:
        return "{}px".format(max(1, round(value * scale)))

    arrow = resource_path("assets", "arrow-down.svg").as_posix()
    tick = resource_path("assets", "check.svg").as_posix()
    font_css = _font_family_css()

    sheet = f"""
        * {{
            font-family: {font_css};
        }}
        QWidget {{
            color: {FG_PRIMARY};
        }}
        QMainWindow, QDialog {{
            background: {BG_CANVAS};
        }}
        QMessageBox {{
            background: {BG_POPOVER};
        }}
        QMessageBox QLabel {{
            color: {FG_PRIMARY};
            background: transparent;
        }}
        QStatusBar {{
            background: {BG_CARD};
            color: {FG_MUTED};
            border-top: 1px solid {BORDER_DEFAULT};
            min-height: {px(24)};
            font-size: {px(12)};
        }}
        QStatusBar::item {{
            border: none;
        }}
        QMenuBar {{
            background: {BG_CARD};
            color: {FG_SECONDARY};
            border-bottom: 1px solid {BORDER_DEFAULT};
        }}
        QMenuBar::item {{
            padding: {px(5)} {px(10)};
            border-radius: {px(RADIUS_XS)};
        }}
        QMenuBar::item:selected {{
            color: {BRAND_PRIMARY};
            background: {BRAND_ACCENT_HOVER};
        }}
        QMenu {{
            background: {BG_POPOVER};
            color: {FG_PRIMARY};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
            padding: {px(4)};
        }}
        QMenu::item {{
            padding: {px(6)} {px(22)} {px(6)} {px(12)};
            border-radius: {px(RADIUS_SM)};
            background: transparent;
        }}
        QMenu::item:selected {{
            color: {BRAND_PRIMARY};
            background: {BRAND_ACCENT_BG};
        }}
        QMenu::item:disabled {{
            color: {FG_MUTED};
        }}
        QMenu::separator {{
            height: 1px;
            background: {BORDER_DEFAULT};
            margin: {px(4)} {px(6)};
        }}

        /* Top Unified 52px Navigation & Tab Containers */
        QWidget#brandBar, QWidget#toolbarPanel {{
            background: {BG_CARD};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
        }}
        QTabWidget#mainTabs {{
            background: {BG_CARD};
            border: none;
        }}
        QWidget#headerCornerLeft, QWidget#headerCornerRight {{
            background: transparent;
            border: none;
        }}
        QTabWidget#mainTabs::pane {{
            background: {BG_CANVAS};
            border: none;
            border-top: 1px solid {BORDER_DEFAULT};
            margin: 0px;
            padding: {px(8)} {px(10)} {px(6)} {px(10)};
        }}
        QTabWidget#mainTabs::tab-bar {{
            alignment: left;
            background: transparent;
        }}
        QTabBar#mainNavTabBar {{
            background: transparent;
            border: none;
        }}
        QTabBar#mainNavTabBar::tab {{
            background: transparent;
            color: {FG_SECONDARY};
            padding: 0px {px(10)};
            height: {px(50)};
            font-weight: 600;
            border: none;
            margin: 0px;
            border-radius: 0px;
        }}
        QTabBar#mainNavTabBar::tab:hover {{
            color: {BRAND_PRIMARY};
            background: {BG_SUBTLE};
        }}
        QTabBar#mainNavTabBar::tab:selected {{
            color: {BRAND_PRIMARY};
            background: transparent;
        }}

        /* Generic Inner Tabs (e.g., FieldReportConfigTab, ChartTabs) */
        QTabWidget::pane {{
            background: {BG_CARD};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
            margin-top: {px(4)};
        }}
        QTabBar::tab {{
            background: transparent;
            color: {FG_SECONDARY};
            padding: {px(6)} {px(14)};
            font-weight: 600;
            border: none;
            border-top-left-radius: {px(RADIUS_SM)};
            border-top-right-radius: {px(RADIUS_SM)};
        }}
        QTabBar::tab:hover {{
            color: {BRAND_PRIMARY};
            background: {BRAND_ACCENT_BG};
        }}
        QTabBar::tab:selected {{
            color: {BRAND_PRIMARY};
            background: {BG_CARD};
        }}
        QTabWidget#chartTabs::pane {{
            margin-top: {px(4)};
            padding: {px(6)} {px(4)} {px(4)} {px(4)};
            border-radius: {px(RADIUS_MD)};
        }}
        QTabWidget#chartTabs QTabBar::tab {{
            padding: {px(7)} {px(16)};
            min-width: {px(62)};
        }}

        /* Typography Roles */
        QLabel#brandTitle {{
            color: {FG_PRIMARY};
            font-weight: 700;
            font-size: {px(14)};
            background: transparent;
        }}
        QLabel#currentWeekValue {{
            color: {BRAND_PRIMARY};
            font-weight: 700;
            background: transparent;
        }}
        QLabel#brandSubtitle, QLabel#hintText, QLabel#weekRangeHint,
        QLabel#summaryTitle, QLabel#kpiTitle, QLabel#cardDescription {{
            color: {FG_MUTED};
            font-size: {px(12)};
            background: transparent;
        }}
        QLabel#cardTitle {{
            color: {FG_PRIMARY};
            font-weight: 600;
            font-size: {px(14)};
            background: transparent;
        }}
        QLabel#statusText {{
            color: {FG_MUTED};
            font-weight: 600;
            font-size: {px(12)};
            background: transparent;
        }}
        QLabel#kpiValue, QLabel#summaryValue, QLabel#teamNavTitle {{
            color: {FG_PRIMARY};
            font-weight: 700;
            background: transparent;
        }}

        /* Primitives: CardFrame, ToggleGroup, InputGroup, AlertBanner, Separator */
        QFrame#cardFrame {{
            background: {BG_CARD};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
        }}
        QFrame#separator {{
            background: {BORDER_DEFAULT};
            border: none;
        }}
        QFrame#toggleGroup {{
            background: {BG_MUTED};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_SM)};
        }}
        QPushButton[toggleOption="true"] {{
            background: transparent;
            color: {FG_SECONDARY};
            border: 1px solid transparent;
            border-radius: {px(RADIUS_XS)};
            padding: {px(4)} {px(11)};
            font-weight: 600;
            min-height: {px(24)};
        }}
        QPushButton[toggleOption="true"]:hover {{
            color: {FG_PRIMARY};
            background: rgba(255, 255, 255, 130);
        }}
        QPushButton[toggleOption="true"]:checked {{
            background: {BG_CARD};
            color: {FG_PRIMARY};
            border: 1px solid {BORDER_DEFAULT};
            font-weight: 700;
        }}
        QFrame#inputGroup {{
            background: {BG_CARD};
            border: 1px solid {BORDER_INPUT};
            border-radius: {px(RADIUS_SM)};
        }}
        QFrame#inputGroup[focused="true"] {{
            border-color: {RING_FOCUS};
        }}
        QFrame#inputGroup[invalid="true"] {{
            border-color: {DESTRUCTIVE};
            background: #FEF2F2;
        }}
        QFrame#inputGroup QLineEdit {{
            border: none;
            background: transparent;
            padding: {px(4)} {px(8)};
            border-radius: 0px;
        }}
        QFrame#inputGroup QToolButton {{
            background: transparent;
            border: none;
            color: {FG_MUTED};
            padding: {px(3)} {px(8)};
            border-radius: {px(RADIUS_XS)};
            font-weight: 600;
        }}
        QFrame#inputGroup QToolButton:hover {{
            color: {BRAND_PRIMARY};
            background: {BRAND_ACCENT_BG};
        }}

        QFrame#alertBanner {{
            border-radius: {px(RADIUS_MD)};
            border: 1px solid {BORDER_DEFAULT};
        }}
        QFrame#alertBanner[alertVariant="info"] {{
            background: {INFO_BG};
            border-color: #BAE6FD;
            border-left: {px(3)} solid {INFO_FG};
        }}
        QFrame#alertBanner[alertVariant="info"] QLabel {{
            color: {INFO_FG};
            background: transparent;
        }}
        QFrame#alertBanner[alertVariant="warning"] {{
            background: {WARNING_BG};
            border-color: #FDE68A;
            border-left: {px(3)} solid {WARNING_FG};
        }}
        QFrame#alertBanner[alertVariant="warning"] QLabel {{
            color: {WARNING_FG};
            background: transparent;
        }}
        QFrame#alertBanner[alertVariant="danger"] {{
            background: {DESTRUCTIVE_BG};
            border-color: #FECACA;
            border-left: {px(3)} solid {DESTRUCTIVE};
        }}
        QFrame#alertBanner[alertVariant="danger"] QLabel {{
            color: {DESTRUCTIVE};
            background: transparent;
        }}
        QFrame#alertBanner[alertVariant="success"] {{
            background: {SUCCESS_BG};
            border-color: #BBF7D0;
            border-left: {px(3)} solid {SUCCESS_FG};
        }}
        QFrame#alertBanner[alertVariant="success"] QLabel {{
            color: {SUCCESS_FG};
            background: transparent;
        }}

        /* Buttons (Unified Heights & Strict Semantic Variants) */
        QPushButton {{
            background: {BG_CARD};
            color: {FG_SECONDARY};
            border: 1px solid {BORDER_INPUT};
            border-radius: {px(RADIUS_SM)};
            padding: {px(4)} {px(12)};
            font-weight: 600;
        }}
        QPushButton:hover {{
            background: {BG_SUBTLE};
            color: {FG_PRIMARY};
            border-color: #94A3B8;
        }}
        QPushButton:pressed, QPushButton:checked {{
            background: {BG_MUTED};
            color: {FG_PRIMARY};
        }}
        QPushButton:focus {{
            border-color: {RING_FOCUS};
        }}
        QPushButton[buttonRole="primary"] {{
            background: {BRAND_PRIMARY};
            color: #FFFFFF;
            border-color: {BRAND_PRIMARY};
        }}
        QPushButton[buttonRole="primary"]:hover {{
            background: {BRAND_PRIMARY_HOVER};
            border-color: {BRAND_PRIMARY_HOVER};
            color: #FFFFFF;
        }}
        QPushButton[buttonRole="primary"]:pressed {{
            background: {BRAND_PRIMARY_PRESSED};
            border-color: {BRAND_PRIMARY_PRESSED};
            color: #FFFFFF;
        }}
        QPushButton[buttonRole="accent"] {{
            background: {BG_CARD};
            color: {BRAND_PRIMARY};
            border-color: {BRAND_ACCENT_BORDER};
        }}
        QPushButton[buttonRole="accent"]:hover {{
            background: {BRAND_ACCENT_BG};
            border-color: {BRAND_PRIMARY};
            color: {BRAND_PRIMARY};
        }}
        QPushButton[buttonRole="accent"]:pressed {{
            background: {BRAND_ACCENT_HOVER};
        }}
        QPushButton[buttonRole="danger"] {{
            background: {BG_CARD};
            color: {DESTRUCTIVE};
            border-color: #FCA5A5;
        }}
        QPushButton[buttonRole="danger"]:hover, QPushButton[buttonRole="danger"]:pressed {{
            background: {DESTRUCTIVE_BG};
            border-color: {DESTRUCTIVE};
            color: {DESTRUCTIVE};
        }}
        QPushButton[buttonRole="ghost"] {{
            background: transparent;
            color: {FG_SECONDARY};
            border: 1px solid transparent;
            padding: {px(4)} {px(8)};
        }}
        QPushButton[buttonRole="ghost"]:hover {{
            background: {BG_MUTED};
            color: {FG_PRIMARY};
            border-color: {BORDER_DEFAULT};
        }}
        QPushButton[buttonRole="icon"] {{
            background: {BG_CARD};
            color: {FG_SECONDARY};
            border: 1px solid {BORDER_INPUT};
            border-radius: {px(RADIUS_SM)};
            padding: {px(2)} {px(6)};
        }}
        QPushButton[buttonRole="icon"]:hover {{
            background: {BRAND_ACCENT_BG};
            color: {BRAND_PRIMARY};
            border-color: {BRAND_ACCENT_BORDER};
        }}
        QPushButton[buttonSize="sm"] {{
            padding: {px(2)} {px(8)};
            font-size: {px(12)};
        }}
        QPushButton[buttonSize="lg"] {{
            padding: {px(7)} {px(16)};
            font-size: {px(14)};
        }}
        QPushButton:disabled, QPushButton[buttonRole]:disabled {{
            background: {BG_MUTED};
            color: {FG_MUTED};
            border-color: {BORDER_DEFAULT};
        }}
        QPushButton::menu-indicator {{
            subcontrol-position: right center;
            subcontrol-origin: padding;
            right: {px(6)};
            width: {px(9)};
            height: {px(9)};
            image: url("{arrow}");
        }}

        /* Collapsible Section Toggle */
        QToolButton#sectionToggle {{
            background: {BG_SUBTLE};
            color: {FG_PRIMARY};
            font-weight: 600;
            padding: {px(6)} {px(10)};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_SM)};
            text-align: left;
        }}
        QToolButton#sectionToggle:hover, QToolButton#sectionToggle:focus {{
            background: {BRAND_ACCENT_BG};
            color: {BRAND_PRIMARY};
            border-color: {BRAND_ACCENT_BORDER};
        }}

        /* Form Inputs */
        QLineEdit, QComboBox, QTextEdit {{
            padding: {px(4)} {px(8)};
            border: 1px solid {BORDER_INPUT};
            border-radius: {px(RADIUS_SM)};
            background: {BG_CARD};
            color: {FG_PRIMARY};
            selection-background-color: {BRAND_PRIMARY};
            selection-color: #FFFFFF;
        }}
        QDateEdit, QSpinBox {{
            padding: {px(1)} {px(8)};
            border: 1px solid {BORDER_INPUT};
            border-radius: {px(RADIUS_SM)};
            background: {BG_CARD};
            color: {FG_PRIMARY};
            selection-background-color: {BRAND_PRIMARY};
            selection-color: #FFFFFF;
        }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QTextEdit:focus {{
            border-color: {RING_FOCUS};
        }}
        QLineEdit[invalid="true"], QComboBox[invalid="true"], QSpinBox[invalid="true"],
        QDateEdit[invalid="true"], QTextEdit[invalid="true"] {{
            border-color: {DESTRUCTIVE};
            background: #FEF2F2;
        }}
        QLineEdit:read-only {{
            background: {BG_SUBTLE};
            color: {FG_SECONDARY};
        }}
        QComboBox {{
            padding-right: {px(24)};
        }}
        QDateEdit[calendarPopup="true"] {{
            padding: {px(1)} {px(24)} {px(1)} {px(8)};
        }}
        QComboBox::drop-down, QDateEdit[calendarPopup="true"]::drop-down {{
            width: {px(22)};
            border: 0px;
            background: transparent;
        }}
        QComboBox::drop-down:hover, QDateEdit::drop-down:hover {{
            background: {BG_SUBTLE};
            border-top-right-radius: {px(RADIUS_SM)};
            border-bottom-right-radius: {px(RADIUS_SM)};
        }}
        QComboBox::down-arrow, QDateEdit[calendarPopup="true"]::down-arrow {{
            image: url("{arrow}");
            width: {px(10)};
            height: {px(10)};
        }}
        QComboBox QAbstractItemView {{
            background: {BG_POPOVER};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_SM)};
            padding: {px(2)};
            selection-background-color: {BRAND_ACCENT_BG};
            selection-color: {BRAND_PRIMARY};
            outline: none;
        }}
        QComboBox QAbstractItemView::item {{
            padding: {px(6)} {px(10)};
            min-height: {px(24)};
        }}

        /* Calendar Popup */
        QCalendarWidget QWidget#qt_calendar_navigationbar {{
            background: {BRAND_PRIMARY};
        }}
        QCalendarWidget QToolButton {{
            background: transparent;
            color: #FFFFFF;
            border: 0px;
            padding: {px(4)} {px(6)};
            font-weight: 600;
        }}
        QCalendarWidget QToolButton:hover {{
            background: {BRAND_PRIMARY_PRESSED};
            border-radius: {px(RADIUS_XS)};
        }}
        QCalendarWidget QAbstractItemView {{
            background: {BG_CARD};
            selection-background-color: {BRAND_PRIMARY};
            selection-color: #FFFFFF;
            outline: none;
        }}
        QCalendarWidget QAbstractItemView::item:selected {{
            border-radius: {px(RADIUS_XS)};
        }}

        /* CheckBox & RadioButton */
        QCheckBox, QRadioButton {{
            spacing: {px(6)};
            color: {FG_PRIMARY};
            background: transparent;
        }}
        QCheckBox::indicator, QRadioButton::indicator {{
            width: {px(16)};
            height: {px(16)};
            background: {BG_CARD};
            border: 1px solid {BORDER_INPUT};
        }}
        QCheckBox::indicator {{
            border-radius: {px(RADIUS_XS)};
        }}
        QRadioButton::indicator {{
            border-radius: {px(8)};
        }}
        QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
            border-color: {BRAND_PRIMARY};
        }}
        QCheckBox::indicator:checked {{
            background: {BRAND_PRIMARY};
            border-color: {BRAND_PRIMARY};
            image: url("{tick}");
        }}
        QRadioButton::indicator:checked {{
            background: {BRAND_PRIMARY};
            border-color: {BRAND_PRIMARY};
        }}

        /* Splitter & Tooltip */
        QSplitter::handle {{
            background: {BORDER_DEFAULT};
            width: {px(4)};
            height: {px(4)};
            border-radius: {px(2)};
        }}
        QSplitter::handle:hover {{
            background: {BRAND_ACCENT_BORDER};
        }}
        QToolTip {{
            background: {FG_PRIMARY};
            color: {BG_SUBTLE};
            border: 1px solid {FG_SECONDARY};
            border-radius: {px(RADIUS_SM)};
            padding: {px(6)} {px(10)};
            font-size: {px(12)};
        }}

        /* Modern Notch-Free QGroupBox (replaces legacy Qt4 cutout border) */
        QGroupBox {{
            background: {BG_CARD};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
            margin-top: 0px;
            padding-top: {px(28)};
            font-weight: 600;
            color: {FG_PRIMARY};
        }}
        QGroupBox::title {{
            subcontrol-origin: padding;
            subcontrol-position: top left;
            left: {px(12)};
            top: {px(8)};
            padding: 0px;
            background: transparent;
            color: {FG_PRIMARY};
            font-weight: 600;
        }}

        /* Compact Single-Layer KPI & Summary Panels */
        QWidget#kpiCard, QWidget#analysisKpiCard, QWidget#teamNavPanel,
        QFrame#summaryCard, QFrame#targetSummaryCard {{
            background: {BG_CARD};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
        }}
        QWidget#kpiStrip, QFrame#kpiStrip {{
            background: {BG_CARD};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
        }}
        QWidget#kpiCell {{
            background: transparent;
            border: none;
        }}
        QWidget[kpiEmphasis="true"] {{
            border-left: {px(3)} solid {BRAND_PRIMARY};
        }}

        /* Lists & Popover */
        QFrame#teamPopoverPopup {{
            background: {BG_POPOVER};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
        }}
        QListWidget#teamList {{
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_SM)};
            background: {BG_CARD};
            outline: none;
        }}
        QListWidget#teamList::item {{
            padding: {px(6)} {px(8)};
            border-bottom: 1px solid {BORDER_GRID};
        }}
        QListWidget#teamList::item:hover {{
            background: {BRAND_ACCENT_BG};
        }}
        QListWidget#teamList::item:selected {{
            background: {BRAND_ACCENT_BG};
            color: {BRAND_PRIMARY};
            border-left: {px(3)} solid {BRAND_PRIMARY};
            font-weight: 700;
        }}
        QListWidget#adminNavigation {{
            background: {BG_SUBTLE};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
            padding: {px(4)};
            outline: none;
        }}
        QListWidget#adminNavigation::item {{
            padding: {px(6)} {px(10)} {px(6)} {px(12)};
            border-radius: {px(RADIUS_SM)};
            color: {FG_SECONDARY};
        }}
        QListWidget#adminNavigation::item:hover {{
            background: {BG_MUTED};
            color: {FG_PRIMARY};
        }}
        QListWidget#adminNavigation::item:selected {{
            background: {BRAND_ACCENT_BG};
            color: {BRAND_PRIMARY};
            font-weight: 600;
        }}

        /* Tables (mira dense crisp workbench) */
        QTableView, QTableWidget {{
            background: {BG_CARD};
            alternate-background-color: {BG_SUBTLE};
            border: 1px solid {BORDER_DEFAULT};
            border-radius: {px(RADIUS_MD)};
            gridline-color: {BORDER_GRID};
            selection-background-color: {BRAND_ACCENT_BG};
            selection-color: {FG_PRIMARY};
            outline: none;
        }}
        QTableView::item:hover:!selected {{
            background: {BG_SUBTLE};
        }}
        QTableWidget#entryTable {{
            selection-background-color: #FFFBF5;
            selection-color: {FG_PRIMARY};
        }}
        QTableWidget#entryTable::item:selected {{
            background: #FFFBF5;
            color: {FG_PRIMARY};
        }}
        QHeaderView::section {{
            background: {BG_MUTED};
            color: {FG_SECONDARY};
            font-weight: 600;
            font-size: {px(12)};
            padding: {px(5)} {px(8)};
            border: 0px;
            border-bottom: 1px solid {BORDER_INPUT};
            border-right: 1px solid {BORDER_GRID};
        }}
        QHeaderView::section:hover {{
            background: {BORDER_DEFAULT};
        }}
        QHeaderView::section:horizontal:first {{
            border-top-left-radius: {px(RADIUS_SM)};
        }}
        QHeaderView::section:horizontal:last {{
            border-top-right-radius: {px(RADIUS_SM)};
        }}
        QTableCornerButton::section {{
            background: {BG_MUTED};
            border: 0px;
            border-bottom: 1px solid {BORDER_INPUT};
            border-right: 1px solid {BORDER_GRID};
        }}

        /* Crisp Scrollbars */
        QScrollBar:horizontal, QScrollBar:vertical {{
            border: 0px;
            background: transparent;
            margin: 0px;
        }}
        QScrollBar:horizontal {{
            height: {px(8)};
        }}
        QScrollBar:vertical {{
            width: {px(8)};
        }}
        QScrollBar::handle:vertical {{
            min-height: {px(28)};
        }}
        QScrollBar::handle:horizontal {{
            min-width: {px(28)};
        }}
        QScrollBar::handle {{
            background: {BORDER_INPUT};
            border-radius: {px(RADIUS_XS)};
        }}
        QScrollBar::handle:hover {{
            background: #94A3B8;
        }}
        QScrollBar::add-line, QScrollBar::sub-line {{
            width: 0px;
            height: 0px;
            border: 0px;
        }}
        QScrollBar::add-page, QScrollBar::sub-page {{
            background: transparent;
        }}

        /* Pill Badges */
        QLabel[pillRole] {{
            padding: {px(2)} {px(8)};
            border-radius: {px(RADIUS_PILL)};
            font-size: {px(12)};
            font-weight: 600;
        }}
        QPushButton[pillRole] {{
            padding: {px(2)} {px(9)};
            border-radius: {px(RADIUS_PILL)};
            font-size: {px(12)};
            font-weight: 600;
            border: 1px solid transparent;
        }}
    """

    roles = {
        "primary": (BRAND_ACCENT_BG, BRAND_PRIMARY, BRAND_ACCENT_BORDER),
        "success": (SUCCESS_BG, SUCCESS_FG, "#BBF7D0"),
        "warning": (WARNING_BG, WARNING_FG, "#FDE68A"),
        "danger": (DESTRUCTIVE_BG, DESTRUCTIVE, "#FECACA"),
        "neutral": (BG_MUTED, FG_SECONDARY, BORDER_DEFAULT),
        "info": (INFO_BG, INFO_FG, "#BAE6FD"),
        "excellent": (EXCELLENT_BG, EXCELLENT_FG, "#99F6E4"),
    }
    for role, (background, foreground, border) in roles.items():
        sheet += (
            f'QLabel[pillRole="{role}"] {{ background: {background}; color: {foreground}; }}\n'
            f'QPushButton[pillRole="{role}"] {{ background: {background}; color: {foreground}; border-color: {border}; }}\n'
            f'QPushButton[pillRole="{role}"]:hover {{ border-color: {foreground}; }}\n'
        )
    return sheet


def apply_calendar_styles(root: QWidget) -> None:
    """Qt paints calendar weekdays with QTextCharFormat, outside QSS selectors."""
    calendars = set(root.findChildren(QCalendarWidget))
    for date_edit in root.findChildren(QDateEdit):
        if date_edit.calendarPopup():
            calendars.add(date_edit.calendarWidget())
    for calendar in calendars:
        for day in (Qt.Saturday, Qt.Sunday):
            text_format = calendar.weekdayTextFormat(day)
            text_format.setForeground(QColor(FG_MUTED))
            calendar.setWeekdayTextFormat(day, text_format)
