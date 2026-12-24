"""Studio Modern UI theme engine grounded in the supplied theme.qss.

Default theme is 'studio' (exact reference palette: #5545E8 indigo, #F5F6FA canvas,
#F1F3F9 sidebar, #FFFFFF cards, #DDE1EB borders, #181B29 text, #10B981 live, #CC3341 danger).
Optional accent variants remain selectable from Settings.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QRadialGradient

THEME_NAMES = ["glass", "studio", "light", "blue", "green", "purple", "amber", "dark"]

PALETTES: dict[str, dict[str, str]] = {
    "glass": {
        "primary": "#5B54F1",
        "primary_hover": "#4B44E3",
        "primary_pressed": "#3F38CC",
        "bg": "#EAEFFF",
        "sidebar": "rgba(255,255,255,118)",
        "topbar": "rgba(255,255,255,112)",
        "card": "rgba(255,255,255,148)",
        "line": "rgba(255,255,255,215)",
        "input_line": "rgba(255,255,255,225)",
        "btn_line": "rgba(255,255,255,220)",
        "text": "#16192B",
        "subhead": "#434A63",
        "muted": "#5C647E",
        "nav_active_bg": "rgba(99,102,241,48)",
        "nav_active_fg": "#3730A3",
        "nav_hover_bg": "rgba(255,255,255,135)",
        "sel_bg": "rgba(99,102,241,42)",
        "sel_fg": "#312E81",
        "indigo_bg": "rgba(129,140,248,40)",
        "indigo_line": "rgba(255,255,255,210)",
        "green_bg": "rgba(16,185,129,30)",
        "green_line": "rgba(255,255,255,205)",
        "danger_bg": "rgba(239,68,68,30)",
        "danger_line": "rgba(248,113,113,120)",
        "danger_fg": "#B91C1C",
        "live_bg": "rgba(16,185,129,44)",
        "live_fg": "#047857",
        "offline_bg": "rgba(148,163,184,48)",
        "offline_fg": "#475569",
        "code_bg": "rgba(255,255,255,172)",
        "alt_row": "rgba(255,255,255,70)",
        "scroll": "rgba(99,102,241,85)",
        "term_bg": "rgba(20,24,42,235)",
        "term_fg": "#F2F3F8",
        "remote_bg": "rgba(24,28,44,242)",
        "remote_fg": "#CFD7ED",
    },
    "studio": {
        "primary": "#5545E8",
        "primary_hover": "#4636D4",
        "primary_pressed": "#3D2FC0",
        "bg": "#F5F6FA",
        "sidebar": "#F1F3F9",
        "topbar": "#F8F9FC",
        "card": "#FFFFFF",
        "line": "#DDE1EB",
        "input_line": "#D1D6E1",
        "btn_line": "#D7DBE6",
        "text": "#181B29",
        "subhead": "#555D70",
        "muted": "#686E80",
        "nav_active_bg": "#E0DDFD",
        "nav_active_fg": "#4938E2",
        "nav_hover_bg": "#E8E6FB",
        "sel_bg": "#E6E2FF",
        "sel_fg": "#3D2FC0",
        "indigo_bg": "#F0EFFF",
        "indigo_line": "#DCD8FF",
        "green_bg": "#EEF9F6",
        "green_line": "#CBE9DF",
        "danger_bg": "#FFF6F6",
        "danger_line": "#F0C8CC",
        "danger_fg": "#CC3341",
        "live_bg": "#DDF6EC",
        "live_fg": "#067B55",
        "offline_bg": "#E9ECF3",
        "offline_fg": "#636A7B",
        "code_bg": "#EFEDFF",
        "alt_row": "#F7F8FC",
        "scroll": "#C8CDDA",
        "term_bg": "#181A23",
        "term_fg": "#F2F3F8",
        "remote_bg": "#20222C",
        "remote_fg": "#CFD7ED",
    },
    "light": {
        "primary": "#1F2937",
        "primary_hover": "#111827",
        "primary_pressed": "#030712",
        "bg": "#F3F4F6",
        "sidebar": "#FFFFFF",
        "topbar": "#FFFFFF",
        "card": "#FFFFFF",
        "line": "#E5E7EB",
        "input_line": "#D1D5DB",
        "btn_line": "#D1D5DB",
        "text": "#111827",
        "subhead": "#4B5563",
        "muted": "#6B7280",
        "nav_active_bg": "#E5E7EB",
        "nav_active_fg": "#111827",
        "nav_hover_bg": "#F3F4F6",
        "sel_bg": "#E5E7EB",
        "sel_fg": "#111827",
        "indigo_bg": "#F9FAFB",
        "indigo_line": "#D1D5DB",
        "green_bg": "#F3F4F6",
        "green_line": "#D1D5DB",
        "danger_bg": "#FFF6F6",
        "danger_line": "#F0C8CC",
        "danger_fg": "#CC3341",
        "live_bg": "#DDF6EC",
        "live_fg": "#067B55",
        "offline_bg": "#E9ECF3",
        "offline_fg": "#636A7B",
        "code_bg": "#F3F4F6",
        "alt_row": "#F9FAFB",
        "scroll": "#D1D5DB",
        "term_bg": "#181A23",
        "term_fg": "#F2F3F8",
        "remote_bg": "#20222C",
        "remote_fg": "#CFD7ED",
    },
    "blue": {
        "primary": "#2563EB", "primary_hover": "#1D4ED8", "primary_pressed": "#1E40AF",
        "bg": "#F0F6FF", "sidebar": "#EBF2FF", "topbar": "#F5F9FF", "card": "#FFFFFF",
        "line": "#DBEAFE", "input_line": "#BFDBFE", "btn_line": "#BFDBFE",
        "text": "#0F172A", "subhead": "#475569", "muted": "#64748B",
        "nav_active_bg": "#DBEAFE", "nav_active_fg": "#1D4ED8", "nav_hover_bg": "#E0ECFF",
        "sel_bg": "#DBEAFE", "sel_fg": "#1E40AF",
        "indigo_bg": "#EFF6FF", "indigo_line": "#BFDBFE",
        "green_bg": "#EEF9F6", "green_line": "#CBE9DF",
        "danger_bg": "#FFF6F6", "danger_line": "#F0C8CC", "danger_fg": "#CC3341",
        "live_bg": "#DDF6EC", "live_fg": "#067B55", "offline_bg": "#E9ECF3", "offline_fg": "#636A7B",
        "code_bg": "#DBEAFE", "alt_row": "#F5F9FF", "scroll": "#BFDBFE",
        "term_bg": "#181A23", "term_fg": "#F2F3F8", "remote_bg": "#20222C", "remote_fg": "#CFD7ED",
    },
    "green": {
        "primary": "#059669", "primary_hover": "#047857", "primary_pressed": "#065F46",
        "bg": "#F0FDF4", "sidebar": "#E8FAF0", "topbar": "#F4FCF7", "card": "#FFFFFF",
        "line": "#D1FAE5", "input_line": "#A7F3D0", "btn_line": "#A7F3D0",
        "text": "#064E3B", "subhead": "#374151", "muted": "#6B7280",
        "nav_active_bg": "#D1FAE5", "nav_active_fg": "#047857", "nav_hover_bg": "#DCFCE7",
        "sel_bg": "#D1FAE5", "sel_fg": "#065F46",
        "indigo_bg": "#ECFDF5", "indigo_line": "#A7F3D0",
        "green_bg": "#EEF9F6", "green_line": "#CBE9DF",
        "danger_bg": "#FFF6F6", "danger_line": "#F0C8CC", "danger_fg": "#CC3341",
        "live_bg": "#DDF6EC", "live_fg": "#067B55", "offline_bg": "#E9ECF3", "offline_fg": "#636A7B",
        "code_bg": "#D1FAE5", "alt_row": "#F4FCF7", "scroll": "#A7F3D0",
        "term_bg": "#181A23", "term_fg": "#F2F3F8", "remote_bg": "#20222C", "remote_fg": "#CFD7ED",
    },
    "purple": {
        "primary": "#7C3AED", "primary_hover": "#6D28D9", "primary_pressed": "#5B21B6",
        "bg": "#F5F3FF", "sidebar": "#EFEBFD", "topbar": "#F8F6FF", "card": "#FFFFFF",
        "line": "#E5E0FA", "input_line": "#D6CCF5", "btn_line": "#D6CCF5",
        "text": "#1E1B4B", "subhead": "#4B476B", "muted": "#686E80",
        "nav_active_bg": "#E4DCFD", "nav_active_fg": "#6D28D9", "nav_hover_bg": "#EDE9FE",
        "sel_bg": "#EDE9FE", "sel_fg": "#5B21B6",
        "indigo_bg": "#F3F0FF", "indigo_line": "#DDD6FE",
        "green_bg": "#EEF9F6", "green_line": "#CBE9DF",
        "danger_bg": "#FFF6F6", "danger_line": "#F0C8CC", "danger_fg": "#CC3341",
        "live_bg": "#DDF6EC", "live_fg": "#067B55", "offline_bg": "#E9ECF3", "offline_fg": "#636A7B",
        "code_bg": "#EDE9FE", "alt_row": "#FAF8FF", "scroll": "#C4B5FD",
        "term_bg": "#181A23", "term_fg": "#F2F3F8", "remote_bg": "#20222C", "remote_fg": "#CFD7ED",
    },
    "amber": {
        "primary": "#D97706", "primary_hover": "#B45309", "primary_pressed": "#92400E",
        "bg": "#FFFBEB", "sidebar": "#FEF7DB", "topbar": "#FFFDF2", "card": "#FFFFFF",
        "line": "#FDE68A", "input_line": "#FCD34D", "btn_line": "#FDE68A",
        "text": "#1F2937", "subhead": "#4B5563", "muted": "#6B7280",
        "nav_active_bg": "#FEF3C7", "nav_active_fg": "#B45309", "nav_hover_bg": "#FEF9C3",
        "sel_bg": "#FEF3C7", "sel_fg": "#92400E",
        "indigo_bg": "#FFFBEB", "indigo_line": "#FDE68A",
        "green_bg": "#EEF9F6", "green_line": "#CBE9DF",
        "danger_bg": "#FFF6F6", "danger_line": "#F0C8CC", "danger_fg": "#CC3341",
        "live_bg": "#DDF6EC", "live_fg": "#067B55", "offline_bg": "#E9ECF3", "offline_fg": "#636A7B",
        "code_bg": "#FEF3C7", "alt_row": "#FEFCE8", "scroll": "#FCD34D",
        "term_bg": "#181A23", "term_fg": "#F2F3F8", "remote_bg": "#20222C", "remote_fg": "#CFD7ED",
    },
    "dark": {
        "primary": "#6366F1", "primary_hover": "#5545E8", "primary_pressed": "#4636D4",
        "bg": "#0F1220", "sidebar": "#15192B", "topbar": "#181C30", "card": "#1B2036",
        "line": "#2B3352", "input_line": "#343E63", "btn_line": "#343E63",
        "text": "#F2F4F9", "subhead": "#C2C9DC", "muted": "#919AB5",
        "nav_active_bg": "#2C2B57", "nav_active_fg": "#C7C2FF", "nav_hover_bg": "#242A45",
        "sel_bg": "#2E2C5E", "sel_fg": "#E0DCFF",
        "indigo_bg": "#22214A", "indigo_line": "#3D3A7A",
        "green_bg": "#16302B", "green_line": "#25574C",
        "danger_bg": "#3A1C22", "danger_line": "#6E2D38", "danger_fg": "#FF8B95",
        "live_bg": "#163D32", "live_fg": "#6EE7B7", "offline_bg": "#252B42", "offline_fg": "#A8B2CC",
        "code_bg": "#282752", "alt_row": "#1F253E", "scroll": "#3D476E",
        "term_bg": "#0D0F18", "term_fg": "#F2F3F8", "remote_bg": "#10131E", "remote_fg": "#CFD7ED",
    },
}


def get_palette(theme: str = "glass") -> dict[str, str]:
    return PALETTES.get(theme, PALETTES["glass"])


def paint_glass_backdrop(painter: QPainter, rect: QRectF, dark: bool = False) -> None:
    """Paint luminous ambient mesh gradient orbs behind frosted glass cards."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    base = QLinearGradient(rect.topLeft(), rect.bottomRight())
    if dark:
        base.setColorAt(0.0, QColor("#0E1326"))
        base.setColorAt(0.5, QColor("#171A38"))
        base.setColorAt(1.0, QColor("#0F1D33"))
    else:
        base.setColorAt(0.0, QColor("#E4E9FF"))
        base.setColorAt(0.45, QColor("#EFF4FF"))
        base.setColorAt(1.0, QColor("#E9F2FF"))
    painter.fillRect(rect, base)

    w, h = rect.width(), rect.height()
    orbs = (
        [
            (0.14, 0.16, 0.44, QColor(99, 102, 241, 95)),
            (0.84, 0.14, 0.42, QColor(56, 189, 248, 82)),
            (0.76, 0.84, 0.46, QColor(192, 132, 252, 74)),
            (0.20, 0.88, 0.40, QColor(45, 212, 191, 68)),
        ]
        if dark
        else [
            (0.12, 0.14, 0.46, QColor(165, 180, 252, 145)),  # soft indigo
            (0.86, 0.16, 0.44, QColor(125, 211, 252, 132)),  # sky mist
            (0.74, 0.86, 0.46, QColor(232, 121, 249, 82)),   # pastel orchid
            (0.22, 0.86, 0.42, QColor(110, 231, 183, 98)),   # soft mint
            (0.50, 0.48, 0.36, QColor(255, 255, 255, 110)),  # luminous center highlight
        ]
    )
    for ox, oy, rad, color in orbs:
        center = QPointF(rect.left() + w * ox, rect.top() + h * oy)
        radius = max(w, h) * rad
        g = QRadialGradient(center, radius)
        g.setColorAt(0.0, color)
        transparent = QColor(color)
        transparent.setAlpha(0)
        g.setColorAt(1.0, transparent)
        painter.fillRect(rect, g)


def build_glass_stylesheet(theme: str = "glass") -> str:
    p = get_palette("glass")
    return f"""
    /* Full frosted Glassmorphism visual system */
    * {{
        font-family: "Inter", "Segoe UI", "DejaVu Sans", sans-serif;
        font-size: 13px;
        color: {p['text']};
    }}
    QMainWindow {{
        background: {p['bg']};
    }}
    QWidget#root, QWidget#page, QWidget#AuthPanel, QScrollArea, QScrollArea > QWidget > QWidget {{
        background: transparent;
        border: none;
    }}
    QFrame#sidebar, QWidget#Sidebar {{
        background: rgba(255, 255, 255, 0.46);
        border-right: 1px solid rgba(255, 255, 255, 0.82);
    }}
    QFrame#topbar, QWidget#TopBar {{
        background: rgba(255, 255, 255, 0.44);
        border-bottom: 1px solid rgba(255, 255, 255, 0.82);
    }}
    QFrame#card, QFrame#white, QFrame#panel, QFrame#Card, QWidget#Card, QFrame#StatCard {{
        background: rgba(255, 255, 255, 0.56);
        border: 1px solid rgba(255, 255, 255, 0.86);
        border-radius: 16px;
    }}
    QFrame#SurfaceAlt, QWidget#SurfaceAlt {{
        background: rgba(255, 255, 255, 0.36);
        border: 1px solid rgba(255, 255, 255, 0.72);
        border-radius: 12px;
    }}
    QFrame#indigoCard, QWidget#AuthHero {{
        background: rgba(129, 140, 248, 0.16);
        border: 1px solid rgba(255, 255, 255, 0.82);
        border-radius: 16px;
    }}
    QFrame#greenCard, QWidget#RemoteBannerSafe {{
        background: rgba(16, 185, 129, 0.13);
        border: 1px solid rgba(255, 255, 255, 0.80);
        border-radius: 16px;
    }}
    QFrame#dangerCard, QWidget#RemoteBanner {{
        background: rgba(239, 68, 68, 0.14);
        border: 1px solid rgba(248, 113, 113, 0.52);
        border-radius: 16px;
    }}
    QLabel {{ background: transparent; }}
    QLabel[role="title"], QLabel#PageTitle {{ font-size: 28px; font-weight: 700; color: {p['text']}; }}
    QLabel[role="section"], QLabel#SectionTitle {{ font-size: 16px; font-weight: 700; color: {p['text']}; }}
    QLabel[role="brand"] {{ font-size: 16px; font-weight: 700; color: {p['text']}; }}
    QLabel[role="strong"] {{ font-weight: 600; color: {p['text']}; }}
    QLabel[role="muted"], QLabel#Muted {{ color: {p['muted']}; font-size: 12px; }}
    QLabel[role="subhead"] {{ color: {p['subhead']}; font-size: 14px; }}
    QLabel[role="accent"] {{ color: {p['primary']}; font-weight: 600; }}
    QLabel[role="live"] {{
        color: {p['live_fg']};
        background: rgba(16, 185, 129, 0.18);
        border: 1px solid rgba(255, 255, 255, 0.72);
        border-radius: 8px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[role="offline"] {{
        color: {p['offline_fg']};
        background: rgba(255, 255, 255, 0.50);
        border: 1px solid rgba(255, 255, 255, 0.80);
        border-radius: 8px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[role="dangerPill"] {{
        color: {p['danger_fg']};
        background: rgba(239, 68, 68, 0.14);
        border: 1px solid rgba(248, 113, 113, 0.45);
        border-radius: 8px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[role="avatar"] {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6366F1, stop:1 #4F46E5);
        color: #FFFFFF;
        font-weight: 700;
        border: 1.5px solid rgba(255, 255, 255, 0.75);
        border-radius: 19px;
    }}
    QLabel[role="code"], QLabel#CodeBadge {{
        background: rgba(255, 255, 255, 0.68);
        color: #312E81;
        border: 1px solid rgba(255, 255, 255, 0.92);
        border-radius: 12px;
        font-family: "Consolas", "Cascadia Code", monospace;
        font-size: 22px;
        font-weight: 700;
        letter-spacing: 2px;
        padding: 10px 16px;
    }}
    QPushButton {{
        border: 1px solid rgba(255, 255, 255, 0.88);
        border-radius: 10px;
        padding: 7px 13px;
        background: rgba(255, 255, 255, 0.60);
        color: {p['text']};
        font-weight: 600;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background: rgba(255, 255, 255, 0.84);
        border-color: #FFFFFF;
    }}
    QPushButton:pressed {{
        background: rgba(99, 102, 241, 0.18);
    }}
    QPushButton:focus {{
        border: 2px solid {p['primary']};
    }}
    QPushButton:disabled {{
        background: rgba(255, 255, 255, 0.30);
        color: rgba(71, 85, 105, 0.65);
        border-color: rgba(255, 255, 255, 0.45);
    }}
    QPushButton[variant="primary"], QPushButton#PrimaryBtn, QPushButton#SuccessBtn {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6366F1, stop:1 #4F46E5);
        border: 1px solid rgba(255, 255, 255, 0.42);
        color: #FFFFFF;
    }}
    QPushButton[variant="primary"]:hover, QPushButton#PrimaryBtn:hover, QPushButton#SuccessBtn:hover {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #5558EB, stop:1 #4338CA);
    }}
    QPushButton[variant="danger"], QPushButton#DangerBtn {{
        background: rgba(255, 241, 242, 0.65);
        color: {p['danger_fg']};
        border: 1px solid rgba(248, 113, 113, 0.48);
    }}
    QPushButton[variant="danger"]:hover, QPushButton#DangerBtn:hover {{
        background: rgba(254, 226, 226, 0.86);
    }}
    QPushButton[variant="link"] {{
        border: 0;
        padding: 4px 6px;
        color: {p['primary']};
        background: transparent;
        font-weight: 600;
    }}
    QPushButton[variant="link"]:hover {{
        text-decoration: underline;
        background: transparent;
    }}
    QPushButton[variant="nav"], QPushButton#NavBtn {{
        text-align: left;
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 9px 12px;
        background: transparent;
        color: {p['text']};
        font-weight: 500;
    }}
    QPushButton[variant="nav"]:hover, QPushButton#NavBtn:hover {{
        background: rgba(255, 255, 255, 0.56);
        border: 1px solid rgba(255, 255, 255, 0.78);
    }}
    QPushButton[variant="nav"]:checked, QPushButton#NavBtn[active="true"] {{
        background: rgba(99, 102, 241, 0.19);
        border: 1px solid rgba(255, 255, 255, 0.88);
        color: #3730A3;
        font-weight: 700;
    }}
    QPushButton[variant="tool"], QPushButton#ToolBtn {{
        min-width: 18px;
        padding: 6px 10px;
        font-weight: 600;
    }}
    QPushButton[variant="tool"]:checked, QPushButton#ToolBtn:checked {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6366F1, stop:1 #4F46E5);
        color: #FFFFFF;
        border: 1px solid rgba(255, 255, 255, 0.50);
    }}
    QPushButton#GoogleBtn {{
        background: rgba(255, 255, 255, 0.82);
        border: 1px solid rgba(255, 255, 255, 0.95);
        color: #181B29;
        font-weight: 600;
        padding: 9px 14px;
        border-radius: 10px;
    }}
    QLineEdit, QComboBox, QDateTimeEdit {{
        background: rgba(255, 255, 255, 0.66);
        border: 1px solid rgba(255, 255, 255, 0.90);
        border-radius: 10px;
        padding: 7px 10px;
        min-height: 22px;
        color: {p['text']};
        selection-background-color: {p['primary']};
        selection-color: #FFFFFF;
    }}
    QSpinBox {{
        background: rgba(255, 255, 255, 0.66);
        border: 1px solid rgba(255, 255, 255, 0.90);
        border-radius: 10px;
        padding: 4px 20px 4px 8px;
        min-height: 22px;
        color: {p['text']};
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        width: 18px;
        border: none;
        background: transparent;
    }}
    QLineEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
        border: 1.5px solid {p['primary']};
        background: rgba(255, 255, 255, 0.86);
    }}
    QComboBox::drop-down {{ border: none; padding-right: 6px; }}
    QComboBox QAbstractItemView {{
        background: rgba(255, 255, 255, 0.95);
        border: 1px solid rgba(255, 255, 255, 0.95);
        selection-background-color: rgba(99, 102, 241, 0.18);
        selection-color: #312E81;
    }}
    QTextEdit, QPlainTextEdit {{
        background: rgba(255, 255, 255, 0.60);
        border: 1px solid rgba(255, 255, 255, 0.84);
        border-radius: 12px;
        padding: 10px;
        color: {p['text']};
    }}
    QTextEdit#terminal, QPlainTextEdit#terminal {{
        background: {p['term_bg']};
        color: {p['term_fg']};
        border: 1px solid rgba(255, 255, 255, 0.25);
        border-radius: 12px;
        font-family: "Consolas", "Cascadia Code", monospace;
        font-size: 12px;
    }}
    QPlainTextEdit#editor {{
        font-family: "Consolas", "Cascadia Code", monospace;
        font-size: 13px;
    }}
    QCheckBox {{ spacing: 8px; color: {p['text']}; }}
    QListWidget, QTreeWidget, QTableWidget {{
        background: rgba(255, 255, 255, 0.46);
        border: 1px solid rgba(255, 255, 255, 0.82);
        border-radius: 12px;
        alternate-background-color: rgba(255, 255, 255, 0.26);
        gridline-color: rgba(255, 255, 255, 0.55);
        outline: 0;
        color: {p['text']};
    }}
    QListWidget::item, QTreeWidget::item {{
        padding: 8px;
        border-radius: 8px;
    }}
    QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{
        background: rgba(99, 102, 241, 0.20);
        color: #312E81;
    }}
    QHeaderView::section {{
        background: rgba(255, 255, 255, 0.52);
        border: none;
        border-bottom: 1px solid rgba(255, 255, 255, 0.80);
        padding: 9px;
        font-weight: 600;
        color: {p['text']};
        text-align: left;
    }}
    QTabWidget::pane {{
        border: 1px solid rgba(255, 255, 255, 0.82);
        border-radius: 12px;
        background: rgba(255, 255, 255, 0.48);
    }}
    QTabBar::tab {{
        background: rgba(255, 255, 255, 0.40);
        border: 1px solid rgba(255, 255, 255, 0.72);
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
        padding: 8px 14px;
        color: {p['muted']};
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background: rgba(255, 255, 255, 0.76);
        color: {p['primary']};
        font-weight: 700;
        border-bottom: 2px solid {p['primary']};
    }}
    QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; }}
    QScrollBar::handle:vertical {{ min-height: 28px; background: rgba(99, 102, 241, 0.34); border-radius: 4px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 9px; }}
    QScrollBar::handle:horizontal {{ background: rgba(99, 102, 241, 0.34); border-radius: 4px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QProgressBar {{
        border: 1px solid rgba(255, 255, 255, 0.72);
        border-radius: 6px;
        background: rgba(255, 255, 255, 0.42);
        height: 10px;
        text-align: center;
        color: {p['text']};
    }}
    QProgressBar::chunk {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366F1, stop:1 #38BDF8);
        border-radius: 5px;
    }}
    QSplitter::handle {{ background: rgba(255, 255, 255, 0.40); }}
    QDialog {{ background: #EFF3FF; }}
    QToolTip {{ background: rgba(24, 28, 44, 0.94); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.2); padding: 6px 8px; border-radius: 8px; }}
    """


def build_stylesheet(theme: str = "glass") -> str:
    if theme == "glass":
        return build_glass_stylesheet("glass")
    p = get_palette(theme)
    return f"""
    /* Studio Modern UI native Qt desktop visual system */
    * {{
        font-family: "Inter", "Segoe UI", "DejaVu Sans", sans-serif;
        font-size: 13px;
        color: {p['text']};
    }}
    QMainWindow, QWidget#root, QWidget#page, QWidget#AuthPanel {{
        background: {p['bg']};
    }}
    QFrame#sidebar, QWidget#Sidebar {{
        background: {p['sidebar']};
        border-right: 1px solid {p['line']};
    }}
    QFrame#topbar, QWidget#TopBar {{
        background: {p['topbar']};
        border-bottom: 1px solid {p['line']};
    }}
    QFrame#card, QFrame#white, QFrame#panel, QFrame#Card, QWidget#Card, QFrame#StatCard {{
        background: {p['card']};
        border: 1px solid {p['line']};
        border-radius: 12px;
    }}
    QFrame#SurfaceAlt, QWidget#SurfaceAlt {{
        background: {p['alt_row']};
        border: 1px solid {p['line']};
        border-radius: 10px;
    }}
    QFrame#indigoCard, QWidget#AuthHero {{
        background: {p['indigo_bg']};
        border: 1px solid {p['indigo_line']};
        border-radius: 12px;
    }}
    QFrame#greenCard, QWidget#RemoteBannerSafe {{
        background: {p['green_bg']};
        border: 1px solid {p['green_line']};
        border-radius: 12px;
    }}
    QFrame#dangerCard, QWidget#RemoteBanner {{
        background: {p['danger_bg']};
        border: 1px solid {p['danger_line']};
        border-radius: 12px;
    }}
    QLabel {{ background: transparent; }}
    QLabel[role="title"], QLabel#PageTitle {{ font-size: 28px; font-weight: 700; color: {p['text']}; }}
    QLabel[role="section"], QLabel#SectionTitle {{ font-size: 17px; font-weight: 700; color: {p['text']}; }}
    QLabel[role="brand"] {{ font-size: 16px; font-weight: 700; color: {p['text']}; }}
    QLabel[role="strong"] {{ font-weight: 600; color: {p['text']}; }}
    QLabel[role="muted"], QLabel#Muted {{ color: {p['muted']}; font-size: 12px; }}
    QLabel[role="subhead"] {{ color: {p['subhead']}; font-size: 14px; }}
    QLabel[role="accent"] {{ color: {p['primary']}; font-weight: 600; }}
    QLabel[role="live"] {{
        color: {p['live_fg']};
        background: {p['live_bg']};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[role="offline"] {{
        color: {p['offline_fg']};
        background: {p['offline_bg']};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[role="dangerPill"] {{
        color: {p['danger_fg']};
        background: {p['danger_bg']};
        border: 1px solid {p['danger_line']};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[role="avatar"] {{
        background: {p['primary']};
        color: #FFFFFF;
        font-weight: 700;
        border-radius: 19px;
    }}
    QLabel[role="code"], QLabel#CodeBadge {{
        background: {p['code_bg']};
        color: {p['text']};
        border: 1px solid {p['indigo_line']};
        border-radius: 8px;
        font-family: "Consolas", "Cascadia Code", monospace;
        font-size: 26px;
        font-weight: 700;
        letter-spacing: 3px;
        padding: 12px 16px;
    }}
    QPushButton {{
        border: 1px solid {p['btn_line']};
        border-radius: 7px;
        padding: 7px 13px;
        background: {p['card']};
        color: {p['text']};
        font-weight: 600;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background: {p['nav_hover_bg']};
        border-color: {p['indigo_line']};
    }}
    QPushButton:pressed {{
        background: {p['nav_active_bg']};
    }}
    QPushButton:focus {{
        border: 2px solid {p['primary']};
    }}
    QPushButton:disabled {{
        background: {p['offline_bg']};
        color: {p['muted']};
        border-color: {p['line']};
    }}
    QPushButton[variant="primary"], QPushButton#PrimaryBtn, QPushButton#SuccessBtn {{
        background: {p['primary']};
        border-color: {p['primary']};
        color: #FFFFFF;
    }}
    QPushButton[variant="primary"]:hover, QPushButton#PrimaryBtn:hover, QPushButton#SuccessBtn:hover {{
        background: {p['primary_hover']};
    }}
    QPushButton[variant="primary"]:pressed, QPushButton#PrimaryBtn:pressed {{
        background: {p['primary_pressed']};
    }}
    QPushButton[variant="danger"], QPushButton#DangerBtn {{
        background: {p['card']};
        color: {p['danger_fg']};
        border: 1px solid {p['danger_line']};
    }}
    QPushButton[variant="danger"]:hover, QPushButton#DangerBtn:hover {{
        background: {p['danger_bg']};
    }}
    QPushButton[variant="link"] {{
        border: 0;
        padding: 4px 6px;
        color: {p['primary']};
        background: transparent;
        font-weight: 600;
    }}
    QPushButton[variant="link"]:hover {{
        text-decoration: underline;
        background: transparent;
    }}
    QPushButton[variant="nav"], QPushButton#NavBtn {{
        text-align: left;
        border: 0;
        border-radius: 8px;
        padding: 9px 12px;
        background: transparent;
        color: {p['text']};
        font-weight: 500;
    }}
    QPushButton[variant="nav"]:hover, QPushButton#NavBtn:hover {{
        background: {p['nav_hover_bg']};
    }}
    QPushButton[variant="nav"]:checked, QPushButton#NavBtn[active="true"] {{
        background: {p['nav_active_bg']};
        color: {p['nav_active_fg']};
        font-weight: 700;
    }}
    QPushButton[variant="tool"], QPushButton#ToolBtn {{
        min-width: 18px;
        padding: 6px 10px;
        font-weight: 600;
    }}
    QPushButton[variant="tool"]:checked, QPushButton#ToolBtn:checked {{
        background: {p['primary']};
        color: #FFFFFF;
        border-color: {p['primary']};
    }}
    QPushButton#GoogleBtn {{
        background: #FFFFFF;
        border: 1px solid #D1D6E1;
        color: #181B29;
        font-weight: 600;
        padding: 9px 14px;
        border-radius: 7px;
    }}
    QPushButton#GoogleBtn:hover {{
        background: #F5F6FA;
        border-color: {p['primary']};
    }}
    QLineEdit, QComboBox, QDateTimeEdit {{
        background: {p['card']};
        border: 1px solid {p['input_line']};
        border-radius: 7px;
        padding: 7px 10px;
        min-height: 22px;
        color: {p['text']};
        selection-background-color: {p['primary']};
        selection-color: #FFFFFF;
    }}
    QSpinBox {{
        background: {p['card']};
        border: 1px solid {p['input_line']};
        border-radius: 7px;
        padding: 4px 20px 4px 8px;
        min-height: 22px;
        color: {p['text']};
        selection-background-color: {p['primary']};
        selection-color: #FFFFFF;
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        width: 18px;
        border: none;
        background: transparent;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
        background: {p['nav_hover_bg']};
    }}
    QLineEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
        border: 1px solid {p['primary']};
    }}
    QComboBox::drop-down {{ border: none; padding-right: 6px; }}
    QComboBox QAbstractItemView {{
        background: {p['card']};
        border: 1px solid {p['line']};
        selection-background-color: {p['sel_bg']};
        selection-color: {p['sel_fg']};
    }}
    QTextEdit, QPlainTextEdit {{
        background: {p['card']};
        border: 1px solid {p['line']};
        border-radius: 8px;
        padding: 10px;
        color: {p['text']};
        selection-background-color: {p['sel_bg']};
        selection-color: {p['text']};
    }}
    QTextEdit#terminal, QPlainTextEdit#terminal {{
        background: {p['term_bg']};
        color: {p['term_fg']};
        border: 0;
        border-radius: 8px;
        font-family: "Consolas", "Cascadia Code", monospace;
        font-size: 12px;
    }}
    QPlainTextEdit#editor {{
        font-family: "Consolas", "Cascadia Code", monospace;
        font-size: 13px;
    }}
    QCheckBox {{ spacing: 8px; color: {p['text']}; }}
    QListWidget, QTreeWidget, QTableWidget {{
        background: {p['card']};
        border: 1px solid {p['line']};
        border-radius: 8px;
        alternate-background-color: {p['alt_row']};
        gridline-color: {p['line']};
        outline: 0;
        color: {p['text']};
    }}
    QListWidget::item, QTreeWidget::item {{
        padding: 8px;
        border-radius: 6px;
    }}
    QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{
        background: {p['sel_bg']};
        color: {p['sel_fg']};
    }}
    QHeaderView::section {{
        background: {p['sidebar']};
        border: none;
        border-bottom: 1px solid {p['line']};
        padding: 9px;
        font-weight: 600;
        color: {p['text']};
        text-align: left;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['line']};
        border-radius: 8px;
        background: {p['card']};
    }}
    QTabBar::tab {{
        background: {p['sidebar']};
        border: 1px solid {p['line']};
        padding: 8px 15px;
        color: {p['muted']};
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background: {p['indigo_bg']};
        color: {p['primary']};
        font-weight: 700;
        border-bottom: 2px solid {p['primary']};
    }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; }}
    QScrollBar::handle:vertical {{ min-height: 28px; background: {p['scroll']}; border-radius: 4px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 9px; }}
    QScrollBar::handle:horizontal {{ background: {p['scroll']}; border-radius: 4px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QProgressBar {{
        border: 0;
        border-radius: 4px;
        background: {p['offline_bg']};
        height: 8px;
        text-align: center;
        color: {p['text']};
    }}
    QProgressBar::chunk {{
        background: {p['primary']};
        border-radius: 4px;
    }}
    QSplitter::handle {{ background: {p['line']}; }}
    QGroupBox {{
        border: 1px solid {p['line']};
        border-radius: 10px;
        margin-top: 12px;
        padding-top: 12px;
        font-weight: 700;
        background: {p['card']};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        color: {p['text']};
    }}
    QDialog {{ background: {p['card']}; }}
    QToolTip {{ background: {p['remote_bg']}; color: #FFFFFF; border: 0; padding: 6px 8px; border-radius: 6px; }}
    """
