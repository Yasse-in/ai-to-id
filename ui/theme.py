"""Brand palette, Qt stylesheet and small UI helpers."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QIcon, QPixmap, QPainter, QBrush, QPen
from PySide6.QtCore import Qt, QSize

from app import paths as app_paths

# Official ai-to-id brand palette (derived from brand/Logo.svg and brand/Icon.svg;
# treat those SVG files as the authoritative source).
BRAND_PLUM = "#450f22"
BRAND_PINK = "#ee3968"
BRAND_ORANGE = "#f8991d"
BRAND_BROWN = "#8b4e21"
BRAND_DARK = BRAND_PLUM
BRAND_GREY = "#5c4a51"
BRAND_PINK_DARK = "#c92c55"
BRAND_PINK_SOFT = "#fde3ea"
BRAND_PLUM_HOVER = "#5b1a2d"
BRAND_PLUM_BORDER = "#7a3346"

STATUS_COLORS = {
    "SUCCESS": ("#E7F5EC", "#17633A", "#1F8A4C"),
    "SUCCESS WITH WARNINGS": ("#FFF4DE", "#8A5300", "#D18A00"),
    "PARTIAL": ("#FFEADC", "#9A3B06", "#E06A1B"),
    "FAILED": ("#FDE7E9", "#9F1D27", "#D32F2F"),
}


def qcolor(hex_str: str) -> QColor:
    return QColor(hex_str)


def app_icon(size: int = 64) -> QIcon:
    """Return the official application icon derived from ``brand/Icon.svg``.

    ``assets/ai2id.ico`` and ``assets/ai2id.png`` are derived copies of the
    approved brand icon. A tiny programmatic fallback exists only for unusual
    environments where the bundled asset files cannot be read.
    """
    assets = app_paths.ui_assets_dir()
    for name in ("ai2id.ico", "ai2id.png"):
        candidate = assets / name
        if candidate.is_file():
            icon = QIcon(str(candidate))
            if not icon.isNull():
                return icon
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor(BRAND_PLUM)))
    radius = size * 0.18
    p.drawRoundedRect(0, 0, size, size, radius, radius)
    p.setPen(QPen(QColor(BRAND_ORANGE)))
    f = QFont("Segoe UI", int(size * 0.34))
    f.setBold(True)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "AId")
    p.end()
    return QIcon(pm)


def build_stylesheet() -> str:
    return f"""
    * {{
        font-family: "Segoe UI", "Tahoma", "Arial", sans-serif;
        font-size: 10pt;
        color: {BRAND_DARK};
    }}
    QMainWindow, QWidget#Root {{
        background: #F3F4F6;
    }}
    QWidget#Sidebar {{
        background: {BRAND_DARK};
    }}
    QLabel#BrandTitle {{
        color: #FFFFFF;
        font-size: 16pt;
        font-weight: 700;
    }}
    QLabel#BrandTagline {{
        color: #F3C6D0;
        font-size: 9pt;
    }}
    QLabel#SidebarVersion {{
        color: #D9A7B4;
        font-size: 8pt;
    }}
    QPushButton#NavButton {{
        background: transparent;
        color: #D8D6D7;
        border: none;
        border-radius: 8px;
        padding: 11px 14px;
        text-align: left;
        font-size: 10.5pt;
        font-weight: 500;
    }}
    QPushButton#NavButton:hover {{
        background: {BRAND_PLUM_HOVER};
        color: #FFFFFF;
    }}
    QPushButton#NavButton:checked {{
        background: {BRAND_PINK};
        color: #FFFFFF;
        font-weight: 700;
    }}
    QPushButton#LangButton {{
        background: {BRAND_PLUM_HOVER};
        color: #FFFFFF;
        border: 1px solid {BRAND_PLUM_BORDER};
        border-radius: 8px;
        padding: 8px 12px;
        font-weight: 600;
    }}
    QPushButton#LangButton:hover {{
        background: {BRAND_PINK};
        border-color: {BRAND_PINK};
    }}
    QLabel#PageTitle {{
        font-size: 20pt;
        font-weight: 700;
        color: {BRAND_DARK};
    }}
    QLabel#PageSubtitle {{
        font-size: 10.5pt;
        color: {BRAND_GREY};
    }}
    QLabel#SectionTitle {{
        font-size: 12pt;
        font-weight: 700;
        color: {BRAND_DARK};
    }}
    QLabel#Muted {{
        color: #6B6E75;
    }}
    QLabel#Hint {{
        color: #6B6E75;
        font-size: 9pt;
    }}
    QLabel#Mono {{
        font-family: "Cascadia Mono", "Consolas", monospace;
        font-size: 9pt;
    }}
    QLabel#StepNumber {{
        background: {BRAND_PINK};
        color: #FFFFFF;
        font-size: 13pt;
        font-weight: 700;
        border-radius: 18px;
    }}
    QLabel#StatValue {{
        font-size: 18pt;
        font-weight: 700;
        color: {BRAND_DARK};
    }}
    QLabel#StatLabel {{
        font-size: 8.5pt;
        color: #6B6E75;
    }}
    QFrame#Card {{
        background: #FFFFFF;
        border: 1px solid #E4E6EA;
        border-radius: 12px;
    }}
    QFrame#StatTile {{
        background: #F8F9FA;
        border: 1px solid #ECEEF1;
        border-radius: 9px;
    }}
    QFrame#Banner {{
        background: #FFFFFF;
        border: 1px solid #E4E6EA;
        border-left: 6px solid {BRAND_PINK};
        border-radius: 10px;
    }}
    QLabel#BannerText {{
        font-size: 10.5pt;
        color: {BRAND_GREY};
    }}
    QPushButton {{
        border-radius: 8px;
        padding: 9px 16px;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton {{
        background: {BRAND_PINK};
        color: #FFFFFF;
        border: none;
    }}
    QPushButton#PrimaryButton:hover {{
        background: {BRAND_PINK_DARK};
    }}
    QPushButton#PrimaryButton:disabled {{
        background: #E8B7C6;
        color: #FFF6F8;
    }}
    QPushButton#SecondaryButton {{
        background: #FFFFFF;
        color: {BRAND_DARK};
        border: 1px solid #D5D8DE;
    }}
    QPushButton#SecondaryButton:hover {{
        border-color: {BRAND_PINK};
        color: {BRAND_PINK_DARK};
    }}
    QPushButton#SecondaryButton:disabled {{
        color: #A8ABB1;
        border-color: #E8EAED;
    }}
    QPushButton#LinkButton {{
        background: transparent;
        color: {BRAND_PINK_DARK};
        border: none;
        padding: 4px 6px;
        font-weight: 600;
        text-align: left;
    }}
    QPushButton#LinkButton:hover {{
        text-decoration: underline;
    }}
    QLineEdit, QComboBox, QSpinBox {{
        background: #FFFFFF;
        border: 1px solid #D5D8DE;
        border-radius: 7px;
        padding: 7px 9px;
        min-height: 18px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border: 1px solid {BRAND_PINK};
    }}
    QLineEdit:read-only {{
        background: #F6F7F8;
    }}
    QCheckBox {{
        spacing: 8px;
        color: {BRAND_DARK};
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
    }}
    QProgressBar {{
        background: #ECEEF1;
        border: none;
        border-radius: 7px;
        height: 14px;
        text-align: center;
        color: {BRAND_DARK};
        font-size: 8pt;
    }}
    QProgressBar::chunk {{
        background: {BRAND_PINK};
        border-radius: 7px;
    }}
    QPlainTextEdit#LogView {{
        background: #2a1119;
        color: #F7EDF0;
        border: 1px solid {BRAND_PLUM_BORDER};
        border-radius: 8px;
        font-family: "Cascadia Mono", "Consolas", monospace;
        font-size: 9pt;
        padding: 8px;
    }}
    QTableWidget {{
        background: #FFFFFF;
        border: 1px solid #E4E6EA;
        border-radius: 8px;
        gridline-color: #EEF0F2;
        selection-background-color: #FBE3EA;
        selection-color: {BRAND_DARK};
        alternate-background-color: #FAFAFB;
    }}
    QHeaderView::section {{
        background: #F6F7F8;
        color: {BRAND_GREY};
        border: none;
        border-bottom: 1px solid #E4E6EA;
        padding: 7px 8px;
        font-weight: 700;
        font-size: 9pt;
    }}
    QListWidget {{
        background: #FFFFFF;
        border: 1px solid #E4E6EA;
        border-radius: 8px;
        padding: 4px;
    }}
    QListWidget::item {{
        padding: 8px 8px;
        border-radius: 6px;
    }}
    QListWidget::item:selected {{
        background: #FBE3EA;
        color: {BRAND_DARK};
    }}
    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QWidget#ScrollBody {{
        background: transparent;
    }}
    QStatusBar {{
        background: #FFFFFF;
        border-top: 1px solid #E4E6EA;
        color: {BRAND_GREY};
    }}
    QToolTip {{
        background: {BRAND_DARK};
        color: #FFFFFF;
        border: none;
        padding: 5px;
    }}
    """
