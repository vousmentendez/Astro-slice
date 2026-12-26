"""Minimalist neutral dark mode stylesheet (#121212 / #1e1e1e) for color-accurate photo editing."""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #121212;
    color: #e5e5e5;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 12px;
}

QWidget {
    color: #e5e5e5;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 12px;
}

/* Scoped Panels & Containers (never bleed into child buttons!) */
QFrame#TopBar {
    background-color: #181818;
    border-bottom: 1px solid #2a2a2a;
}

QFrame#LeftSidebar {
    background-color: #1a1a1a;
    border-right: 1px solid #2a2a2a;
}

QFrame#RightSidebar {
    background-color: #1a1a1a;
    border-left: 1px solid #2a2a2a;
}

QFrame#ModeWrap, QFrame#ZoomWrap {
    background-color: #121212;
    border: 1px solid #2b2b2b;
    border-radius: 8px;
}

QFrame#BottomBar {
    background-color: #161616;
    border-top: 1px solid #282828;
}

QFrame#SingleInfoBox {
    background-color: #141414;
    border: 1px solid #2a2a2a;
    border-radius: 8px;
}

QWidget#AnchorGrid {
    background-color: #141414;
    border-radius: 8px;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QScrollArea > QWidget > QWidget {
    background-color: transparent;
}

/* Section Titles */
QLabel[role="section"] {
    color: #b5b5b5;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}

QLabel[role="muted"] {
    color: #808080;
    font-size: 11px;
}

QLabel[role="mono"] {
    font-family: "Consolas", "Cascadia Mono", monospace;
    color: #d4d4d4;
    font-size: 11px;
}

/* Standard Buttons */
QPushButton {
    background-color: #242424;
    color: #d8d8d8;
    border: 1px solid #333333;
    border-radius: 6px;
    padding: 5px 10px;
}

QPushButton:hover {
    background-color: #2f2f2f;
    border-color: #4d4d4d;
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #1c1c1c;
}

QPushButton:disabled {
    color: #555555;
    background-color: #1b1b1b;
    border-color: #262626;
}

QPushButton:checked {
    background-color: #e5e5e5;
    color: #121212;
    border-color: #e5e5e5;
    font-weight: 600;
}

QPushButton:checked:hover {
    background-color: #ffffff;
    color: #121212;
    border-color: #ffffff;
}

QPushButton[role="primary"] {
    background-color: #e8e8e8;
    color: #121212;
    border: 1px solid #e8e8e8;
    font-weight: 600;
    padding: 6px 14px;
}

QPushButton[role="primary"]:hover {
    background-color: #ffffff;
    border-color: #ffffff;
    color: #121212;
}

QPushButton[role="primary"]:disabled {
    background-color: #2e2e2e;
    color: #666666;
    border-color: #2e2e2e;
}

QPushButton[role="danger"] {
    background-color: #242424;
    color: #d4d4d4;
    border: 1px solid #333333;
}

QPushButton[role="danger"]:hover {
    background-color: #4c1d1d;
    border-color: #7f2d2d;
    color: #fca5a5;
}

QPushButton[role="ghost"] {
    background-color: transparent;
    color: #d4d4d4;
    border: 1px solid transparent;
    padding: 4px 8px;
}

QPushButton[role="ghost"]:hover {
    background-color: #2a2a2a;
    border-color: #363636;
    color: #ffffff;
}

QPushButton[role="ghost"]:checked {
    background-color: #303030;
    color: #ffffff;
    border-color: #484848;
}

/* Compact Icon Buttons (zero horizontal padding so symbols never clip!) */
QPushButton[role="icon"] {
    background-color: #242424;
    color: #d8d8d8;
    border: 1px solid #333333;
    border-radius: 5px;
    padding: 0px;
    font-size: 12px;
}

QPushButton[role="icon"]:hover {
    background-color: #323232;
    border-color: #505050;
    color: #ffffff;
}

QPushButton[role="icon"]:checked {
    background-color: #e5e5e5;
    color: #121212;
    border-color: #e5e5e5;
}

QPushButton[role="icon"]:disabled {
    color: #4a4a4a;
    background-color: #1a1a1a;
    border-color: #252525;
}

QPushButton[role="icon-danger"] {
    background-color: #242424;
    color: #a3a3a3;
    border: 1px solid #333333;
    border-radius: 5px;
    padding: 0px;
    font-size: 11px;
}

QPushButton[role="icon-danger"]:hover {
    background-color: #4c1d1d;
    border-color: #7f2d2d;
    color: #fca5a5;
}

/* Inputs */
QLineEdit, QSpinBox, QComboBox, QFontComboBox {
    background-color: #141414;
    color: #ececec;
    border: 1px solid #323232;
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: #4a4a4a;
}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QFontComboBox:focus {
    border-color: #707070;
}

QComboBox::drop-down, QFontComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid #2b2b2b;
    background-color: #1c1c1c;
    border-top-right-radius: 5px;
    border-bottom-right-radius: 5px;
}

QComboBox::down-arrow, QFontComboBox::down-arrow {
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #a3a3a3;
}

QComboBox QAbstractItemView, QFontComboBox QAbstractItemView {
    background-color: #1e1e1e;
    color: #e5e5e5;
    border: 1px solid #3a3a3a;
    selection-background-color: #383838;
}

/* Sliders */
QSlider::groove:horizontal {
    height: 4px;
    background: #323232;
    border-radius: 2px;
}

QSlider::sub-page:horizontal {
    background: #9a9a9a;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: #e8e8e8;
    border: 2px solid #1a1a1a;
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 7px;
}

QSlider::handle:horizontal:hover {
    background: #ffffff;
}

/* Checkboxes */
QCheckBox {
    spacing: 6px;
    color: #d4d4d4;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid #4a4a4a;
    background-color: #141414;
}

QCheckBox::indicator:checked {
    background-color: #e5e5e5;
    border-color: #e5e5e5;
}

/* ListWidget for Strip Manager, Objects & Presets */
QListWidget {
    background-color: #141414;
    border: 1px solid #2a2a2a;
    border-radius: 8px;
    outline: none;
    padding: 3px;
}

QListWidget::item {
    background-color: #1a1a1a;
    border: 1px solid #262626;
    border-radius: 6px;
    padding: 3px 4px;
    margin: 2px 0;
}

QListWidget::item:hover {
    border-color: #404040;
    background-color: #222222;
}

QListWidget::item:selected {
    background-color: #2b2b2b;
    border-color: #707070;
    color: #ffffff;
}

/* Scrollbars */
QScrollBar:vertical {
    background: #161616;
    width: 7px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #363636;
    min-height: 24px;
    border-radius: 3px;
}

QScrollBar::handle:vertical:hover {
    background: #4f4f4f;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}

QScrollBar:horizontal {
    background: #161616;
    height: 7px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: #363636;
    min-width: 24px;
    border-radius: 3px;
}

QScrollBar::handle:horizontal:hover {
    background: #4f4f4f;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}

/* Divider line */
QFrame[frameShape="4"] {
    color: #2a2a2a;
    background-color: #2a2a2a;
    max-height: 1px;
}
"""
