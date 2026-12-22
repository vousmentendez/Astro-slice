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

/* Panels & Containers */
#TopBar {
    background-color: #181818;
    border-bottom: 1px solid #2a2a2a;
}

#LeftSidebar {
    background-color: #1a1a1a;
    border-right: 1px solid #2a2a2a;
}

#RightSidebar {
    background-color: #1a1a1a;
    border-left: 1px solid #2a2a2a;
}

#FloatingHud {
    background-color: rgba(30, 30, 30, 238);
    border: 1px solid #3a3a3a;
    border-radius: 10px;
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

/* Buttons */
QPushButton {
    background-color: #242424;
    color: #e5e5e5;
    border: 1px solid #333333;
    border-radius: 6px;
    padding: 5px 10px;
}

QPushButton:hover {
    background-color: #2f2f2f;
    border-color: #4a4a4a;
}

QPushButton:pressed {
    background-color: #1c1c1c;
}

QPushButton:disabled {
    color: #555555;
    background-color: #1c1c1c;
    border-color: #262626;
}

QPushButton[checked="true"], QPushButton:checked {
    background-color: #e5e5e5;
    color: #121212;
    border-color: #e5e5e5;
    font-weight: 600;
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
}

QPushButton[role="primary"]:disabled {
    background-color: #2e2e2e;
    color: #666666;
    border-color: #2e2e2e;
}

QPushButton[role="danger"]:hover {
    background-color: #4c1d1d;
    border-color: #7f2d2d;
    color: #fca5a5;
}

QPushButton[role="ghost"] {
    background-color: transparent;
    border: 1px solid transparent;
    padding: 4px 8px;
}

QPushButton[role="ghost"]:hover {
    background-color: #2a2a2a;
    border-color: #363636;
}

QPushButton[role="ghost"]:checked {
    background-color: #303030;
    color: #ffffff;
    border-color: #444444;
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
    border: none;
    width: 20px;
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

/* ListWidget for Strip Manager & Presets */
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
    padding: 4px 6px;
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
