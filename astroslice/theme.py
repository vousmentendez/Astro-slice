"""Minimalist color-accurate studio themes: Dark (#121212), Neutral Gray (#2b2b2e), and Light (#f3f3f5)."""
from __future__ import annotations

from typing import Dict

SUPPORTED_THEMES = ("dark", "gray", "light")

_PALETTES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#121212",
        "canvas_bg": "#121212",
        "topbar": "#181818",
        "sidebar": "#1a1a1a",
        "bottombar": "#161616",
        "box": "#141414",
        "border": "#2a2a2a",
        "border_soft": "#262626",
        "border_strong": "#4d4d4d",
        "text": "#e5e5e5",
        "text_bright": "#ffffff",
        "text_sec": "#b5b5b5",
        "text_muted": "#808080",
        "text_mono": "#d4d4d4",
        "btn_bg": "#242424",
        "btn_fg": "#d8d8d8",
        "btn_border": "#333333",
        "btn_hover": "#2f2f2f",
        "btn_pressed": "#1c1c1c",
        "btn_disabled_bg": "#1b1b1b",
        "btn_disabled_fg": "#555555",
        "checked_bg": "#e5e5e5",
        "checked_fg": "#121212",
        "checked_hover": "#ffffff",
        "danger_hover_bg": "#4c1d1d",
        "danger_hover_border": "#7f2d2d",
        "danger_hover_fg": "#fca5a5",
        "input_bg": "#141414",
        "input_fg": "#ececec",
        "input_border": "#323232",
        "input_focus": "#707070",
        "dropdown_bg": "#1c1c1c",
        "popup_bg": "#1e1e1e",
        "popup_sel": "#383838",
        "slider_groove": "#323232",
        "slider_sub": "#9a9a9a",
        "slider_handle": "#e8e8e8",
        "slider_handle_border": "#1a1a1a",
        "list_item_bg": "#1a1a1a",
        "list_item_hover": "#222222",
        "list_item_sel": "#2b2b2b",
        "scroll_bg": "#161616",
        "scroll_handle": "#363636",
        "scroll_hover": "#4f4f4f",
    },
    "gray": {
        "bg": "#2b2b2e",
        "canvas_bg": "#2b2b2e",
        "topbar": "#323236",
        "sidebar": "#343438",
        "bottombar": "#303034",
        "box": "#29292c",
        "border": "#46464b",
        "border_soft": "#404045",
        "border_strong": "#686870",
        "text": "#ededf0",
        "text_bright": "#ffffff",
        "text_sec": "#c8c8ce",
        "text_muted": "#9c9ca4",
        "text_mono": "#e0e0e5",
        "btn_bg": "#404045",
        "btn_fg": "#ededf0",
        "btn_border": "#525258",
        "btn_hover": "#4c4c52",
        "btn_pressed": "#36363a",
        "btn_disabled_bg": "#353539",
        "btn_disabled_fg": "#74747c",
        "checked_bg": "#ededf0",
        "checked_fg": "#1e1e20",
        "checked_hover": "#ffffff",
        "danger_hover_bg": "#5a2424",
        "danger_hover_border": "#8c3838",
        "danger_hover_fg": "#fecaca",
        "input_bg": "#262629",
        "input_fg": "#f2f2f5",
        "input_border": "#4e4e54",
        "input_focus": "#8a8a94",
        "dropdown_bg": "#36363a",
        "popup_bg": "#323236",
        "popup_sel": "#4c4c52",
        "slider_groove": "#4a4a50",
        "slider_sub": "#b0b0b8",
        "slider_handle": "#f2f2f5",
        "slider_handle_border": "#343438",
        "list_item_bg": "#38383d",
        "list_item_hover": "#424248",
        "list_item_sel": "#4d4d54",
        "scroll_bg": "#2e2e32",
        "scroll_handle": "#525258",
        "scroll_hover": "#6a6a72",
    },
    "light": {
        "bg": "#ededf0",
        "canvas_bg": "#e4e4e8",
        "topbar": "#ffffff",
        "sidebar": "#f7f7f9",
        "bottombar": "#ffffff",
        "box": "#efeff2",
        "border": "#d4d4d8",
        "border_soft": "#e0e0e5",
        "border_strong": "#a1a1aa",
        "text": "#18181b",
        "text_bright": "#09090b",
        "text_sec": "#52525b",
        "text_muted": "#71717a",
        "text_mono": "#27272a",
        "btn_bg": "#ffffff",
        "btn_fg": "#18181b",
        "btn_border": "#d4d4d8",
        "btn_hover": "#f0f0f3",
        "btn_pressed": "#e4e4e7",
        "btn_disabled_bg": "#f4f4f5",
        "btn_disabled_fg": "#a1a1aa",
        "checked_bg": "#18181b",
        "checked_fg": "#ffffff",
        "checked_hover": "#27272a",
        "danger_hover_bg": "#fee2e2",
        "danger_hover_border": "#f87171",
        "danger_hover_fg": "#b91c1c",
        "input_bg": "#ffffff",
        "input_fg": "#18181b",
        "input_border": "#d4d4d8",
        "input_focus": "#52525b",
        "dropdown_bg": "#f4f4f5",
        "popup_bg": "#ffffff",
        "popup_sel": "#e4e4e7",
        "slider_groove": "#d4d4d8",
        "slider_sub": "#52525b",
        "slider_handle": "#18181b",
        "slider_handle_border": "#ffffff",
        "list_item_bg": "#ffffff",
        "list_item_hover": "#f4f4f6",
        "list_item_sel": "#e4e4e8",
        "scroll_bg": "#f4f4f6",
        "scroll_handle": "#c4c4cc",
        "scroll_hover": "#a1a1aa",
    },
}


def normalize_theme(name: str) -> str:
    return name if name in _PALETTES else "dark"


def get_canvas_bg_hex(theme_name: str = "dark") -> str:
    return _PALETTES[normalize_theme(theme_name)]["canvas_bg"]


def get_theme_stylesheet(theme_name: str = "dark") -> str:
    p = _PALETTES[normalize_theme(theme_name)]
    return f"""
QMainWindow, QDialog {{
    background-color: {p['bg']};
    color: {p['text']};
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 12px;
}}

QWidget {{
    color: {p['text']};
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 12px;
}}

QMenu {{
    background-color: {p['popup_bg']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 4px;
}}

QMenu::item {{
    padding: 5px 14px;
    border-radius: 4px;
}}

QMenu::item:selected {{
    background-color: {p['popup_sel']};
    color: {p['text_bright']};
}}

/* Scoped Panels & Containers */
QFrame#TopBar {{
    background-color: {p['topbar']};
    border-bottom: 1px solid {p['border']};
}}

QFrame#LeftSidebar {{
    background-color: {p['sidebar']};
    border-right: 1px solid {p['border']};
}}

QFrame#RightSidebar {{
    background-color: {p['sidebar']};
    border-left: 1px solid {p['border']};
}}

QFrame#ModeWrap, QFrame#ZoomWrap {{
    background-color: {p['box']};
    border: 1px solid {p['border']};
    border-radius: 8px;
}}

QFrame#BottomBar {{
    background-color: {p['bottombar']};
    border-top: 1px solid {p['border']};
}}

QFrame#SingleInfoBox {{
    background-color: {p['box']};
    border: 1px solid {p['border']};
    border-radius: 8px;
}}

QWidget#AnchorGrid {{
    background-color: {p['box']};
    border-radius: 8px;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

/* Section Titles */
QLabel[role="section"] {{
    color: {p['text_sec']};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}}

QLabel[role="muted"] {{
    color: {p['text_muted']};
    font-size: 11px;
}}

QLabel[role="mono"] {{
    font-family: "Consolas", "Cascadia Mono", monospace;
    color: {p['text_mono']};
    font-size: 11px;
}}

/* Standard Buttons */
QPushButton {{
    background-color: {p['btn_bg']};
    color: {p['btn_fg']};
    border: 1px solid {p['btn_border']};
    border-radius: 6px;
    padding: 5px 10px;
}}

QPushButton:hover {{
    background-color: {p['btn_hover']};
    border-color: {p['border_strong']};
    color: {p['text_bright']};
}}

QPushButton:pressed {{
    background-color: {p['btn_pressed']};
}}

QPushButton:disabled {{
    color: {p['btn_disabled_fg']};
    background-color: {p['btn_disabled_bg']};
    border-color: {p['border_soft']};
}}

QPushButton:checked {{
    background-color: {p['checked_bg']};
    color: {p['checked_fg']};
    border-color: {p['checked_bg']};
    font-weight: 600;
}}

QPushButton:checked:hover {{
    background-color: {p['checked_hover']};
    color: {p['checked_fg']};
    border-color: {p['checked_hover']};
}}

QPushButton[role="primary"] {{
    background-color: {p['checked_bg']};
    color: {p['checked_fg']};
    border: 1px solid {p['checked_bg']};
    font-weight: 600;
    padding: 6px 14px;
}}

QPushButton[role="primary"]:hover {{
    background-color: {p['checked_hover']};
    border-color: {p['checked_hover']};
    color: {p['checked_fg']};
}}

QPushButton[role="primary"]:disabled {{
    background-color: {p['btn_disabled_bg']};
    color: {p['btn_disabled_fg']};
    border-color: {p['border_soft']};
}}

QPushButton[role="danger"] {{
    background-color: {p['btn_bg']};
    color: {p['btn_fg']};
    border: 1px solid {p['btn_border']};
}}

QPushButton[role="danger"]:hover {{
    background-color: {p['danger_hover_bg']};
    border-color: {p['danger_hover_border']};
    color: {p['danger_hover_fg']};
}}

QPushButton[role="ghost"] {{
    background-color: transparent;
    color: {p['text']};
    border: 1px solid transparent;
    padding: 4px 8px;
}}

QPushButton[role="ghost"]:hover {{
    background-color: {p['btn_hover']};
    border-color: {p['border']};
    color: {p['text_bright']};
}}

QPushButton[role="ghost"]:checked {{
    background-color: {p['list_item_sel']};
    color: {p['text_bright']};
    border-color: {p['border_strong']};
}}

/* Compact Icon Buttons */
QPushButton[role="icon"] {{
    background-color: {p['btn_bg']};
    color: {p['btn_fg']};
    border: 1px solid {p['btn_border']};
    border-radius: 5px;
    padding: 0px;
    font-size: 12px;
}}

QPushButton[role="icon"]:hover {{
    background-color: {p['btn_hover']};
    border-color: {p['border_strong']};
    color: {p['text_bright']};
}}

QPushButton[role="icon"]:checked {{
    background-color: {p['checked_bg']};
    color: {p['checked_fg']};
    border-color: {p['checked_bg']};
}}

QPushButton[role="icon"]:disabled {{
    color: {p['btn_disabled_fg']};
    background-color: {p['btn_disabled_bg']};
    border-color: {p['border_soft']};
}}

QPushButton[role="icon-danger"] {{
    background-color: {p['btn_bg']};
    color: {p['text_muted']};
    border: 1px solid {p['btn_border']};
    border-radius: 5px;
    padding: 0px;
    font-size: 11px;
}}

QPushButton[role="icon-danger"]:hover {{
    background-color: {p['danger_hover_bg']};
    border-color: {p['danger_hover_border']};
    color: {p['danger_hover_fg']};
}}

/* Inputs */
QLineEdit, QSpinBox, QComboBox, QFontComboBox {{
    background-color: {p['input_bg']};
    color: {p['input_fg']};
    border: 1px solid {p['input_border']};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {p['popup_sel']};
}}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QFontComboBox:focus {{
    border-color: {p['input_focus']};
}}

QComboBox::drop-down, QFontComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid {p['border']};
    background-color: {p['dropdown_bg']};
    border-top-right-radius: 5px;
    border-bottom-right-radius: 5px;
}}

QComboBox::down-arrow, QFontComboBox::down-arrow {{
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p['text_muted']};
}}

QComboBox QAbstractItemView, QFontComboBox QAbstractItemView {{
    background-color: {p['popup_bg']};
    color: {p['text']};
    border: 1px solid {p['border']};
    selection-background-color: {p['popup_sel']};
}}

/* Sliders */
QSlider::groove:horizontal {{
    height: 4px;
    background: {p['slider_groove']};
    border-radius: 2px;
}}

QSlider::sub-page:horizontal {{
    background: {p['slider_sub']};
    border-radius: 2px;
}}

QSlider::handle:horizontal {{
    background: {p['slider_handle']};
    border: 2px solid {p['slider_handle_border']};
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 7px;
}}

QSlider::handle:horizontal:hover {{
    background: {p['checked_hover']};
}}

/* Checkboxes */
QCheckBox {{
    spacing: 6px;
    color: {p['text']};
}}

QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid {p['border_strong']};
    background-color: {p['input_bg']};
}}

QCheckBox::indicator:checked {{
    background-color: {p['checked_bg']};
    border-color: {p['checked_bg']};
}}

/* ListWidget */
QListWidget {{
    background-color: {p['box']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    outline: none;
    padding: 3px;
}}

QListWidget::item {{
    background-color: {p['list_item_bg']};
    border: 1px solid {p['border_soft']};
    border-radius: 6px;
    padding: 3px 4px;
    margin: 2px 0;
}}

QListWidget::item:hover {{
    border-color: {p['border_strong']};
    background-color: {p['list_item_hover']};
}}

QListWidget::item:selected {{
    background-color: {p['list_item_sel']};
    border-color: {p['input_focus']};
    color: {p['text_bright']};
}}

/* Scrollbars */
QScrollBar:vertical {{
    background: {p['scroll_bg']};
    width: 7px;
    margin: 0;
}}

QScrollBar::handle:vertical {{
    background: {p['scroll_handle']};
    min-height: 24px;
    border-radius: 3px;
}}

QScrollBar::handle:vertical:hover {{
    background: {p['scroll_hover']};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QScrollBar:horizontal {{
    background: {p['scroll_bg']};
    height: 7px;
    margin: 0;
}}

QScrollBar::handle:horizontal {{
    background: {p['scroll_handle']};
    min-width: 24px;
    border-radius: 3px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {p['scroll_hover']};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    height: 0;
}}

/* Divider line */
QFrame[frameShape="4"] {{
    color: {p['border']};
    background-color: {p['border']};
    max-height: 1px;
}}
"""


DARK_STYLESHEET = get_theme_stylesheet("dark")
GRAY_STYLESHEET = get_theme_stylesheet("gray")
LIGHT_STYLESHEET = get_theme_stylesheet("light")
