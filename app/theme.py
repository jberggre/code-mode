"""Palette and stylesheet for the widget."""

from __future__ import annotations

COLORS = {
    "bg": "#0d1117",
    "panel": "#0d1117",
    "card": "#151a21",
    "border": "#242b34",
    "track": "#232a33",
    "text": "#e6edf3",
    "muted": "#7d8794",
    "subtle": "#5d6672",
    "accent": "#f0a020",
    "ok": "#3fb950",
    "warn": "#d29922",
    "bad": "#f85149",
}


def rgba(color: str, alpha: int) -> str:
    """A palette entry as QSS rgba(), so one colour has one definition."""
    value = COLORS.get(color, color).lstrip("#")
    red, green, blue = (int(value[index : index + 2], 16) for index in (0, 2, 4))
    return f"rgba({red}, {green}, {blue}, {alpha})"


def translucent_stylesheet(panel_alpha: int = 150, card_alpha: int = 188) -> str:
    """Window-local override that lets the desktop show through the widget."""
    return f"""
    QFrame#panel {{
        background-color: {rgba("panel", panel_alpha)};
        border: 1px solid {rgba("border", 200)};
        border-radius: 15px;
    }}
    QFrame#card {{
        background-color: {rgba("card", card_alpha)};
        border: 1px solid {rgba("border", 190)};
        border-radius: 10px;
    }}
    """


def stylesheet() -> str:
    return f"""
    QWidget {{
        color: {COLORS["text"]};
        font-family: "Segoe UI", "Inter", "DejaVu Sans", sans-serif;
        font-size: 12px;
    }}
    QFrame#panel {{
        background-color: rgba(13, 17, 23, 247);
        border: 1px solid {COLORS["border"]};
        border-radius: 15px;
    }}
    QLabel {{ background: transparent; }}
    QFrame#logoDot {{ background: {COLORS["accent"]}; border-radius: 3px; }}
    QLabel#appTitle {{ font-size: 13px; font-weight: 600; letter-spacing: 0.2px; }}
    QLabel#appSubtitle {{ color: {COLORS["subtle"]}; font-size: 10px; padding-top: 2px; }}
    QFrame#card {{
        background-color: {COLORS["card"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 10px;
    }}
    QLabel#providerName {{ font-size: 12px; font-weight: 600; }}
    QLabel#chip {{
        color: #9aa4b2;
        background-color: #1c232c;
        border: 1px solid #2a323d;
        border-radius: 7px;
        padding: 1px 6px;
        font-size: 9px;
    }}
    QLabel#windowLabel {{ color: #c2cbd8; font-size: 11px; }}
    QLabel#windowValue {{ color: {COLORS["muted"]}; font-size: 10px; }}
    QLabel#resetText {{ color: {COLORS["subtle"]}; font-size: 9px; }}
    QLabel#runwayText {{ color: {COLORS["muted"]}; font-size: 9px; }}
    QLabel#runwayWarn {{ color: {COLORS["warn"]}; font-size: 9px; }}
    QLabel#muted {{ color: {COLORS["muted"]}; font-size: 10px; }}
    QLabel#errorText {{ color: #f0a3a0; font-size: 11px; }}
    QLabel#hintText {{ color: {COLORS["muted"]}; font-size: 9px; }}
    QLabel#footer {{ color: {COLORS["subtle"]}; font-size: 9px; }}
    QLabel#staleText {{ color: {COLORS["warn"]}; font-size: 9px; }}
    QLabel#sectionTitle {{
        color: {COLORS["muted"]};
        font-size: 9px;
        font-weight: 600;
        letter-spacing: 1px;
    }}
    QPushButton#iconButton {{
        background: transparent;
        border: none;
        color: {COLORS["muted"]};
        font-size: 13px;
        border-radius: 5px;
        padding: 0;
    }}
    QPushButton#iconButton:hover {{ background: #1f2630; color: {COLORS["text"]}; }}
    QPushButton#iconButton:disabled {{ color: #3b434d; }}
    QPushButton#pingButton {{
        background: transparent;
        color: {COLORS["accent"]};
        border: 1px solid #2a323d;
        border-radius: 5px;
        padding: 0 7px;
        font-size: 9px;
        font-weight: 600;
    }}
    QPushButton#pingButton:hover {{ background: #1f2630; border-color: #3d4856; }}
    QPushButton#pingButton:disabled {{ color: {COLORS["subtle"]}; }}
    QPushButton#connectButton {{
        background: transparent;
        color: {COLORS["accent"]};
        border: 1px dashed #3a434f;
        border-radius: 8px;
        padding: 5px 8px;
        font-size: 10px;
    }}
    QPushButton#connectButton:hover {{ background: #1a212a; border-color: #4a5563; }}
    QFrame#providerRow {{
        background-color: {COLORS["card"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 9px;
    }}
    QLabel#providerStatus {{ font-size: 9px; font-weight: 600; }}
    QLabel#providerDetail {{ color: #c2cbd8; font-size: 10px; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 2px 0;
    }}
    QScrollBar::handle:vertical {{
        background: #2b333d;
        border-radius: 3px;
        min-height: 26px;
    }}
    QScrollBar::handle:vertical:hover {{ background: #39424e; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QToolTip {{
        background-color: #1c232c;
        color: {COLORS["text"]};
        border: 1px solid #2a323d;
        padding: 3px 6px;
    }}
    QMenu {{
        background-color: #151a21;
        color: {COLORS["text"]};
        border: 1px solid #2a323d;
        padding: 4px;
    }}
    QMenu::item {{ padding: 5px 20px 5px 14px; border-radius: 5px; }}
    QMenu::item:selected {{ background-color: #232b35; }}
    QMenu::separator {{ height: 1px; background: #2a323d; margin: 4px 6px; }}
    QDialog {{ background-color: {COLORS["bg"]}; }}
    QCheckBox {{ color: {COLORS["text"]}; font-size: 11px; spacing: 8px; }}
    QCheckBox:disabled {{ color: {COLORS["subtle"]}; }}
    QCheckBox::indicator {{
        width: 14px;
        height: 14px;
        border-radius: 4px;
        border: 1px solid #2f3945;
        background-color: {COLORS["card"]};
    }}
    QCheckBox::indicator:hover {{ border-color: #3d4856; }}
    QCheckBox::indicator:checked {{
        background-color: {COLORS["accent"]};
        border-color: {COLORS["accent"]};
    }}
    QComboBox, QSpinBox {{
        background-color: {COLORS["card"]};
        color: {COLORS["text"]};
        border: 1px solid #2a323d;
        border-radius: 6px;
        padding: 3px 7px;
        font-size: 11px;
    }}
    QComboBox:hover, QSpinBox:hover {{ border-color: #3d4856; }}
    QComboBox QAbstractItemView {{
        background-color: {COLORS["card"]};
        color: {COLORS["text"]};
        selection-background-color: #232b35;
        border: 1px solid #2a323d;
    }}
    QDialogButtonBox QPushButton {{
        background-color: {COLORS["card"]};
        color: {COLORS["text"]};
        border: 1px solid #2a323d;
        border-radius: 6px;
        padding: 5px 14px;
        font-size: 11px;
        min-width: 62px;
    }}
    QDialogButtonBox QPushButton:hover {{ border-color: #3d4856; }}
    QPushButton#secondaryButton {{
        background-color: {COLORS["card"]};
        color: {COLORS["text"]};
        border: 1px solid #2a323d;
        border-radius: 6px;
        padding: 5px 10px;
        font-size: 11px;
        text-align: left;
    }}
    QPushButton#secondaryButton:hover {{ border-color: #3d4856; }}
    QDialogButtonBox QPushButton#primaryButton {{
        background-color: {COLORS["accent"]};
        border-color: {COLORS["accent"]};
        color: #12161c;
        font-weight: 600;
    }}
    """
