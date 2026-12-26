from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from .widgets import ColorButton, SliderRow


class BackgroundControlWidget(QWidget):
    """
    Reusable Background Picker shared by all 4 layouts:
    - Solid Color (quick swatches + color picker)
    - Blurred Photo (ambient blur of loaded photos with Blur Strength & Darken sliders)
    """

    # Emits (bg_mode, bg_color, bg_blur, bg_dim)
    changed = Signal(str, str, int, int)

    def __init__(
        self,
        bg_mode: str = "solid",
        bg_color: str = "#000000",
        bg_blur: int = 35,
        bg_dim: int = 45,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._bg_mode = bg_mode
        self._syncing = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        self._title_lbl = QLabel()
        self._title_lbl.setProperty("role", "section")
        lay.addWidget(self._title_lbl)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(5)
        self._btn_solid = QPushButton()
        self._btn_solid.setCheckable(True)
        self._btn_blur = QPushButton()
        self._btn_blur.setCheckable(True)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self._btn_solid, 0)
        self._mode_group.addButton(self._btn_blur, 1)
        self._mode_group.idClicked.connect(self._on_mode_clicked)
        mode_row.addWidget(self._btn_solid)
        mode_row.addWidget(self._btn_blur)
        lay.addLayout(mode_row)

        self._stack = QStackedWidget()

        # Page 0: Solid color
        solid_page = QWidget()
        sp = QHBoxLayout(solid_page)
        sp.setContentsMargins(0, 2, 0, 2)
        sp.setSpacing(6)
        self._color_lbl = QLabel()
        self._color_lbl.setStyleSheet("color: #a3a3a3;")
        sp.addWidget(self._color_lbl)
        sp.addStretch()
        for qhex in ("#000000", "#080a10", "#181818", "#ffffff"):
            sw = QPushButton()
            sw.setFixedSize(18, 18)
            sw.setToolTip(qhex)
            sw.setStyleSheet(
                f"background-color: {qhex}; border: 1px solid #525252; "
                f"border-radius: 9px; padding: 0;"
            )
            sw.clicked.connect(lambda checked=False, h=qhex: self._pick_quick(h))
            sp.addWidget(sw)
        self._color_btn = ColorButton(bg_color)
        self._color_btn.color_changed.connect(lambda _: self._emit())
        sp.addWidget(self._color_btn)
        self._stack.addWidget(solid_page)

        # Page 1: Blurred photo
        blur_page = QWidget()
        bp = QVBoxLayout(blur_page)
        bp.setContentsMargins(0, 2, 0, 2)
        bp.setSpacing(8)
        self._blur_slider = SliderRow(
            tr("bg_blur_amount"), 5, 100, bg_blur, step=1, unit="%", default_val=35
        )
        self._blur_slider.value_changed.connect(lambda _: self._emit())
        bp.addWidget(self._blur_slider)

        self._dim_slider = SliderRow(
            tr("bg_dim_amount"), 0, 85, bg_dim, step=1, unit="%", default_val=45
        )
        self._dim_slider.value_changed.connect(lambda _: self._emit())
        bp.addWidget(self._dim_slider)
        self._stack.addWidget(blur_page)

        lay.addWidget(self._stack)

        self.retranslate_ui()
        self.set_state(bg_mode, bg_color, bg_blur, bg_dim)

    def retranslate_ui(self) -> None:
        self._title_lbl.setText(tr("bg_section"))
        self._btn_solid.setText(tr("bg_mode_solid"))
        self._btn_blur.setText(tr("bg_mode_blur"))
        self._color_lbl.setText(tr("bg_color_label"))
        self._blur_slider.set_label(tr("bg_blur_amount"))
        self._dim_slider.set_label(tr("bg_dim_amount"))

    def set_state(self, bg_mode: str, bg_color: str, bg_blur: int, bg_dim: int) -> None:
        self._syncing = True
        self._bg_mode = bg_mode
        is_blur = bg_mode == "blur"
        self._mode_group.blockSignals(True)
        self._btn_blur.setChecked(is_blur)
        self._btn_solid.setChecked(not is_blur)
        self._mode_group.blockSignals(False)
        self._stack.setCurrentIndex(1 if is_blur else 0)
        self._color_btn.set_color(bg_color, emit=False)
        self._blur_slider.set_value(bg_blur, emit=False)
        self._dim_slider.set_value(bg_dim, emit=False)
        self._syncing = False

    def _on_mode_clicked(self, idx: int) -> None:
        self._bg_mode = "blur" if idx == 1 else "solid"
        self._stack.setCurrentIndex(idx)
        self._emit()

    def _pick_quick(self, hex_color: str) -> None:
        self._color_btn.set_color(hex_color, emit=False)
        self._emit()

    def _emit(self) -> None:
        if self._syncing:
            return
        self.changed.emit(
            self._bg_mode,
            self._color_btn.color(),
            round(self._blur_slider.value()),
            round(self._dim_slider.value()),
        )
