from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr


class _ClickableLabel(QLabel):
    double_clicked = Signal()

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


class SliderRow(QWidget):
    """Labeled slider with monospace value readout and double-click-to-reset."""

    value_changed = Signal(float)

    def __init__(
        self,
        label: str,
        min_val: float,
        max_val: float,
        value: float,
        step: float = 1.0,
        unit: str = "",
        default_val: Optional[float] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._step = step
        self._unit = unit
        self._default = default_val
        self._scale = round(1.0 / step) if step < 1.0 else 1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        self._title_lbl = QLabel(label)
        self._title_lbl.setStyleSheet("color: #a3a3a3; font-size: 12px;")

        self._val_lbl = _ClickableLabel()
        self._val_lbl.setProperty("role", "mono")
        if default_val is not None:
            self._val_lbl.setToolTip(tr("slider_reset_tip"))
            self._val_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
            self._val_lbl.double_clicked.connect(self._reset_default)

        top.addWidget(self._title_lbl)
        top.addStretch()
        top.addWidget(self._val_lbl)
        layout.addLayout(top)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setMinimum(round(min_val * self._scale))
        self._slider.setMaximum(round(max_val * self._scale))
        self._slider.setSingleStep(1)
        self._slider.valueChanged.connect(self._on_slider_changed)
        layout.addWidget(self._slider)

        self.set_value(value, emit=False)

    def _format_val(self, val: float) -> str:
        if self._step < 1.0:
            decimals = 2 if self._step <= 0.05 else 1
            return f"{val:.{decimals}f}{self._unit}"
        return f"{round(val)}{self._unit}"

    def _on_slider_changed(self, raw: int) -> None:
        val = raw / self._scale
        self._val_lbl.setText(self._format_val(val))
        self.value_changed.emit(val)

    def _reset_default(self) -> None:
        if self._default is not None:
            self.set_value(self._default, emit=True)

    def set_value(self, val: float, emit: bool = False) -> None:
        raw = round(val * self._scale)
        self._slider.blockSignals(not emit)
        self._slider.setValue(raw)
        self._slider.blockSignals(False)
        self._val_lbl.setText(self._format_val(self._slider.value() / self._scale))

    def set_label(self, label: str, unit: Optional[str] = None) -> None:
        self._title_lbl.setText(label)
        if unit is not None:
            self._unit = unit
            self._val_lbl.setText(self._format_val(self.value()))
        if self._default is not None:
            self._val_lbl.setToolTip(tr("slider_reset_tip"))

    def value(self) -> float:
        return self._slider.value() / self._scale


class ColorButton(QPushButton):
    """Compact swatch button that opens QColorDialog."""

    color_changed = Signal(str)

    def __init__(self, hex_color: str = "#000000", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._hex = hex_color
        self.setFixedSize(26, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._pick_color)
        self._refresh_style()

    def set_color(self, hex_color: str, emit: bool = False) -> None:
        self._hex = hex_color
        self._refresh_style()
        if emit:
            self.color_changed.emit(self._hex)

    def color(self) -> str:
        return self._hex

    def _refresh_style(self) -> None:
        self.setStyleSheet(
            f"QPushButton {{ background-color: {self._hex}; "
            f"border: 1px solid #525252; border-radius: 5px; padding: 0; }}"
            f"QPushButton:hover {{ border-color: #d4d4d4; }}"
        )

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._hex), self, tr("dlg_color_title"))
        if chosen.isValid():
            self.set_color(chosen.name(), emit=True)


def make_divider() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Plain)
    return line


class CollapsibleSection(QWidget):
    """Minimalist collapsible accordion section with a clean ▾ / ▸ toggle header."""

    def __init__(
        self,
        title: str,
        content: QWidget,
        expanded: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._content = content
        self._expanded = expanded

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self._btn = QPushButton()
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setStyleSheet(
            "QPushButton { background-color: #191919; color: #d4d4d4; "
            "border: 1px solid #2c2c2c; border-radius: 6px; padding: 6px 10px; "
            "text-align: left; font-size: 11px; font-weight: 700; letter-spacing: 0.4px; }"
            "QPushButton:hover { background-color: #242424; border-color: #4a4a4a; color: #ffffff; }"
        )
        self._btn.clicked.connect(self.toggle)
        lay.addWidget(self._btn)
        lay.addWidget(self._content)

        self._apply_state()

    def set_title(self, title: str) -> None:
        self._title = title
        self._apply_state()

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self._apply_state()

    def toggle(self) -> None:
        self._expanded = not self._expanded
        self._apply_state()

    def _apply_state(self) -> None:
        arrow = "▾" if self._expanded else "▸"
        self._btn.setText(f"{arrow}  {self._title}")
        self._content.setVisible(self._expanded)
