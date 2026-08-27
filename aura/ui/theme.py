"""Colour palette, type scale and the global stylesheet.

An OLED-first dark theme: the canvas is true black so those pixels are
genuinely off, and depth comes from hairline borders, faint glass fills
and accent glow rather than from lifting the background to grey.
"""
from __future__ import annotations

from PySide6.QtGui import QColor

# Canvas. Kept at pure black -- any lift here is what costs an OLED panel.
BG_BASE = QColor("#000000")
BG_TOP = BG_BASE          # retained so the window backdrop reads consistently
BG_MID = BG_BASE
BG_BOTTOM = BG_BASE

# Elevated surfaces sit only a hair above black; borders do the real work.
SURFACE = QColor(255, 255, 255, 10)
SURFACE_HOVER = QColor(255, 255, 255, 20)
SURFACE_SUNKEN = QColor(0, 0, 0, 160)

ACCENT = QColor("#22d3ee")
ACCENT_SOFT = QColor("#67e8f9")
ACCENT_DIM = QColor("#0e7490")
ON_ACCENT = QColor("#00181d")   # text/icons drawn on top of ACCENT
SIDEBAR_ACTIVE = QColor(34, 211, 238, 30)

# Slightly off-white: pure white on pure black is harsh at this contrast.
TEXT = QColor("#f2f6f7")
TEXT_DIM = QColor(242, 246, 247, 178)
TEXT_MUTED = QColor(242, 246, 247, 122)
TEXT_FAINT = QColor(242, 246, 247, 74)

LINE = QColor(255, 255, 255, 46)
LINE_SOFT = QColor(255, 255, 255, 20)
CARD = QColor(255, 255, 255, 9)
CARD_BORDER = QColor(255, 255, 255, 26)
CARD_EDGE = QColor(255, 255, 255, 46)   # glassy highlight along a card's top

DANGER = QColor("#ff7a6b")
GOOD = QColor("#4ade80")
WARN = QColor("#fbbf24")

FONT_FAMILY = "Segoe UI"


def rgba(color: QColor, alpha: float | None = None) -> str:
    """CSS ``rgba()`` string, optionally overriding alpha (0-1)."""
    a = color.alphaF() if alpha is None else alpha
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {a:.3f})"


def glow(color: QColor, alpha: int) -> QColor:
    """A copy of ``color`` at a fixed 0-255 alpha, for bloom passes."""
    out = QColor(color)
    out.setAlpha(alpha)
    return out


# Accent schemes. A preset may request one; DS Mode runs neon yellow.
ACCENT_SCHEMES: dict[str, dict[str, str]] = {
    "cyan": {
        "ACCENT": "#22d3ee",
        "ACCENT_SOFT": "#67e8f9",
        "ACCENT_DIM": "#0e7490",
        "ON_ACCENT": "#00181d",
    },
    "neon": {
        "ACCENT": "#e4ff1a",
        "ACCENT_SOFT": "#f2ff7a",
        "ACCENT_DIM": "#8fa300",
        "ON_ACCENT": "#141a00",
    },
}

_current_scheme = "cyan"


def current_scheme() -> str:
    return _current_scheme


def apply_scheme(name: str) -> bool:
    """Swap the accent palette. Returns True when something actually changed."""
    global _current_scheme, ACCENT, ACCENT_SOFT, ACCENT_DIM, ON_ACCENT
    global SIDEBAR_ACTIVE, STYLESHEET

    scheme = ACCENT_SCHEMES.get(name)
    if scheme is None or name == _current_scheme:
        return False

    ACCENT = QColor(scheme["ACCENT"])
    ACCENT_SOFT = QColor(scheme["ACCENT_SOFT"])
    ACCENT_DIM = QColor(scheme["ACCENT_DIM"])
    ON_ACCENT = QColor(scheme["ON_ACCENT"])
    SIDEBAR_ACTIVE = QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 30)
    _current_scheme = name
    STYLESHEET = build_stylesheet()
    return True


def build_stylesheet() -> str:
    return f"""
* {{
    font-family: "{FONT_FAMILY}", "Inter", "Segoe UI Variable", sans-serif;
    color: {rgba(TEXT)};
}}

QWidget#Root {{
    background: transparent;
}}

QLabel[role="h1"]      {{ font-size: 26px; font-weight: 600; letter-spacing: 0.2px; }}
QLabel[role="h2"]      {{ font-size: 19px; font-weight: 600; }}
QLabel[role="section"] {{ font-size: 13px; font-weight: 600;
                          letter-spacing: 0.6px;
                          color: {rgba(TEXT_DIM)}; }}
QLabel[role="body"]    {{ font-size: 13px; color: {rgba(TEXT_DIM)}; }}
QLabel[role="muted"]   {{ font-size: 12px; color: {rgba(TEXT_MUTED)}; }}
QLabel[role="scale"]   {{ font-size: 11px; color: {rgba(TEXT_DIM)}; }}
QLabel[role="value"]   {{ font-size: 13px; font-weight: 600;
                          color: {rgba(ACCENT_SOFT)}; }}
QLabel[role="danger"]  {{ font-size: 12px; color: {rgba(DANGER)}; }}

/* ---------------------------------------------------------------- buttons */
QPushButton {{
    background: {rgba(SURFACE)};
    border: 1px solid {rgba(CARD_BORDER)};
    border-radius: 6px;
    padding: 9px 22px;
    font-size: 14px;
}}
QPushButton:hover  {{ background: {rgba(SURFACE_HOVER)};
                      border-color: {rgba(LINE)}; }}
QPushButton:pressed{{ background: {rgba(SURFACE_SUNKEN)}; }}
QPushButton:disabled {{ color: {rgba(TEXT_FAINT)};
                        background: transparent;
                        border-color: {rgba(LINE_SOFT)}; }}

QPushButton[variant="primary"] {{
    background: {rgba(ACCENT)};
    border: 1px solid {rgba(ACCENT)};
    color: {rgba(ON_ACCENT)};
    font-weight: 600;
}}
QPushButton[variant="primary"]:hover   {{ background: {rgba(ACCENT_SOFT)};
                                          border-color: {rgba(ACCENT_SOFT)}; }}
QPushButton[variant="primary"]:pressed {{ background: {rgba(ACCENT_DIM)}; }}
QPushButton[variant="primary"]:disabled {{
    background: {rgba(SURFACE)};
    border-color: {rgba(LINE_SOFT)};
    color: {rgba(TEXT_FAINT)};
}}

QPushButton[variant="ghost"] {{
    background: transparent;
    border: none;
    padding: 6px 12px;
    color: {rgba(TEXT_MUTED)};
}}
QPushButton[variant="ghost"]:hover {{ background: {rgba(SURFACE)};
                                      color: {rgba(TEXT)}; }}
QPushButton[variant="ghost"]:disabled {{ background: transparent;
                                         color: {rgba(TEXT_FAINT)}; }}

/* ------------------------------------------------------------ form fields */
QComboBox {{
    background: {rgba(SURFACE)};
    border: 1px solid {rgba(CARD_BORDER)};
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 13px;
    min-height: 18px;
}}
QComboBox:hover {{ border-color: {rgba(LINE)}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: #08090a;
    border: 1px solid {rgba(CARD_BORDER)};
    selection-background-color: {rgba(ACCENT_DIM)};
    outline: none;
    padding: 4px;
}}

QLineEdit {{
    background: {rgba(SURFACE_SUNKEN)};
    border: 1px solid {rgba(CARD_BORDER)};
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 13px;
    selection-background-color: {rgba(ACCENT_DIM)};
}}
QLineEdit:focus {{ border-color: {rgba(ACCENT)}; }}

QTextEdit {{
    background: {rgba(SURFACE_SUNKEN)};
    border: 1px solid {rgba(CARD_BORDER)};
    border-radius: 8px;
    padding: 10px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    color: {rgba(TEXT_DIM)};
    selection-background-color: {rgba(ACCENT_DIM)};
}}

/* ----------------------------------------------------------------- menus */
QMenu {{
    background: #08090a;
    border: 1px solid {rgba(CARD_BORDER)};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 18px;
    border-radius: 5px;
    font-size: 13px;
    color: {rgba(TEXT_DIM)};
}}
QMenu::item:selected {{
    background: {rgba(SIDEBAR_ACTIVE)};
    color: {rgba(TEXT)};
}}

QDialog, QMessageBox, QInputDialog {{ background: #050607; }}

/* -------------------------------------------------------------- scrollbar */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {rgba(TEXT_FAINT)};
    border-radius: 4px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{ background: {rgba(TEXT_MUTED)}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ------------------------------------------------------------- misc chrome */
QToolTip {{
    background: #08090a;
    border: 1px solid {rgba(CARD_BORDER)};
    color: {rgba(TEXT)};
    padding: 6px 9px;
    border-radius: 6px;
    font-size: 12px;
}}

QSlider::groove:horizontal {{
    height: 3px;
    background: {rgba(LINE_SOFT)};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {rgba(ACCENT)};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {rgba(TEXT)};
    width: 13px; height: 13px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: {rgba(ACCENT_SOFT)}; }}
"""


STYLESHEET = build_stylesheet()
