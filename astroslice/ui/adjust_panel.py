from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..adjustments import ColorAdjustments
from ..i18n import tr
from .widgets import SliderRow


class QuickAdjustPanel(QWidget):
    """
    Lightroom-style Quick Adjustments panel for the Right Sidebar.
    Controls Exposure, Contrast, Highlights, Shadows, Saturation, Warmth, and Sharpness.
    """

    adjustments_changed = Signal(object)  # ColorAdjustments

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._adj = ColorAdjustments()
        self._syncing = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        hdr = QHBoxLayout()
        self._title_lbl = QLabel()
        self._title_lbl.setProperty("role", "section")
        self._enable_chk = QCheckBox()
        self._enable_chk.setChecked(True)
        self._enable_chk.toggled.connect(lambda _: self._emit())
        self._reset_btn = QPushButton()
        self._reset_btn.setProperty("role", "ghost")
        self._reset_btn.clicked.connect(self._on_reset)
        hdr.addWidget(self._title_lbl)
        hdr.addStretch()
        hdr.addWidget(self._enable_chk)
        hdr.addWidget(self._reset_btn)
        lay.addLayout(hdr)

        self._target_lbl = QLabel("")
        self._target_lbl.setProperty("role", "mono")
        self._target_lbl.setStyleSheet(
            "background-color: #141414; border: 1px solid #2a2a2a; "
            "border-radius: 5px; padding: 4px 8px; color: #a3a3a3; font-size: 11px;"
        )
        self._target_lbl.setVisible(False)
        lay.addWidget(self._target_lbl)

        self._exposure_slider = SliderRow(
            tr("adj_exposure"), -2.0, 2.0, 0.0, step=0.05, unit=" EV", default_val=0.0
        )
        self._contrast_slider = SliderRow(
            tr("adj_contrast"), -50, 50, 0, step=1, unit="", default_val=0
        )
        self._highlights_slider = SliderRow(
            tr("adj_highlights"), -50, 50, 0, step=1, unit="", default_val=0
        )
        self._shadows_slider = SliderRow(
            tr("adj_shadows"), -50, 50, 0, step=1, unit="", default_val=0
        )
        self._saturation_slider = SliderRow(
            tr("adj_saturation"), -100, 100, 0, step=1, unit="", default_val=0
        )
        self._temp_slider = SliderRow(
            tr("adj_temperature"), -50, 50, 0, step=1, unit="", default_val=0
        )
        self._sharp_slider = SliderRow(
            tr("adj_sharpness"), 0, 100, 0, step=1, unit="", default_val=0
        )

        for sl in (
            self._exposure_slider,
            self._contrast_slider,
            self._highlights_slider,
            self._shadows_slider,
            self._saturation_slider,
            self._temp_slider,
            self._sharp_slider,
        ):
            sl.value_changed.connect(lambda _: self._emit())
            lay.addWidget(sl)

        self._hint_lbl = QLabel()
        self._hint_lbl.setProperty("role", "muted")
        self._hint_lbl.setWordWrap(True)
        lay.addWidget(self._hint_lbl)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._title_lbl.setText(tr("adj_section"))
        self._enable_chk.setText(tr("adj_enable"))
        self._reset_btn.setText(tr("reset_btn"))
        self._exposure_slider.set_label(tr("adj_exposure"), " EV")
        self._contrast_slider.set_label(tr("adj_contrast"))
        self._highlights_slider.set_label(tr("adj_highlights"))
        self._shadows_slider.set_label(tr("adj_shadows"))
        self._saturation_slider.set_label(tr("adj_saturation"))
        self._temp_slider.set_label(tr("adj_temperature"))
        self._sharp_slider.set_label(tr("adj_sharpness"))
        self._hint_lbl.setText(tr("adj_hint"))

    def set_state(self, adj: ColorAdjustments, target_name: str = "") -> None:
        self._syncing = True
        self._adj = adj.copy()
        has_target = bool(target_name)
        self._target_lbl.setText(target_name)
        self._target_lbl.setVisible(has_target)
        for sl in (
            self._exposure_slider,
            self._contrast_slider,
            self._highlights_slider,
            self._shadows_slider,
            self._saturation_slider,
            self._temp_slider,
            self._sharp_slider,
        ):
            sl.setEnabled(has_target)
        self._enable_chk.setEnabled(has_target)
        self._reset_btn.setEnabled(has_target)
        self._enable_chk.setChecked(adj.enabled)
        self._exposure_slider.set_value(adj.exposure, emit=False)
        self._contrast_slider.set_value(adj.contrast, emit=False)
        self._highlights_slider.set_value(adj.highlights, emit=False)
        self._shadows_slider.set_value(adj.shadows, emit=False)
        self._saturation_slider.set_value(adj.saturation, emit=False)
        self._temp_slider.set_value(adj.temperature, emit=False)
        self._sharp_slider.set_value(adj.sharpness, emit=False)
        self._syncing = False

    def _on_reset(self) -> None:
        self._adj.reset()
        self._adj.enabled = True
        self.set_state(self._adj)
        self.adjustments_changed.emit(self._adj.copy())

    def _emit(self) -> None:
        if self._syncing:
            return
        self._adj = ColorAdjustments(
            enabled=self._enable_chk.isChecked(),
            exposure=round(self._exposure_slider.value(), 2),
            contrast=round(self._contrast_slider.value()),
            highlights=round(self._highlights_slider.value()),
            shadows=round(self._shadows_slider.value()),
            saturation=round(self._saturation_slider.value()),
            temperature=round(self._temp_slider.value()),
            sharpness=round(self._sharp_slider.value()),
        )
        self.adjustments_changed.emit(self._adj.copy())
