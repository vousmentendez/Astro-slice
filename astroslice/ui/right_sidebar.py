from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..models import StripItem, WatermarkConfig, WatermarkPreset
from .watermark_panel import WatermarkPanel
from .widgets import SliderRow, make_divider


class RightSidebar(QFrame):
    strip_transform_edited = Signal(int, float, float, float, float)  # idx, ox, oy, scale, rot
    strip_reset_requested = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("RightSidebar")
        self.setFixedWidth(285)

        self._selected_index: Optional[int] = None
        self._selected_strip: Optional[StripItem] = None
        self._syncing = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)
        scroll.setWidget(content)

        # --- Selected Strip Transform Section ---
        self._strip_section = QWidget()
        s_lay = QVBoxLayout(self._strip_section)
        s_lay.setContentsMargins(0, 0, 0, 0)
        s_lay.setSpacing(10)

        s_hdr = QHBoxLayout()
        self._strip_title = QLabel()
        self._strip_title.setProperty("role", "section")
        self._reset_btn = QPushButton()
        self._reset_btn.setProperty("role", "ghost")
        self._reset_btn.clicked.connect(self._on_reset_strip)
        s_hdr.addWidget(self._strip_title)
        s_hdr.addStretch()
        s_hdr.addWidget(self._reset_btn)
        s_lay.addLayout(s_hdr)

        self._empty_hint = QLabel()
        self._empty_hint.setProperty("role", "muted")
        self._empty_hint.setWordWrap(True)
        s_lay.addWidget(self._empty_hint)

        self._controls_box = QWidget()
        c_lay = QVBoxLayout(self._controls_box)
        c_lay.setContentsMargins(0, 0, 0, 0)
        c_lay.setSpacing(10)

        self._img_meta_lbl = QLabel("")
        self._img_meta_lbl.setProperty("role", "mono")
        self._img_meta_lbl.setWordWrap(True)
        self._img_meta_lbl.setStyleSheet(
            "background-color: #141414; border: 1px solid #2a2a2a; "
            "border-radius: 6px; padding: 5px 8px; color: #a3a3a3;"
        )
        c_lay.addWidget(self._img_meta_lbl)

        self._scale_slider = SliderRow(
            tr("scale_label"), 0.2, 5.0, 1.0, step=0.02, unit="×", default_val=1.0
        )
        self._scale_slider.value_changed.connect(lambda _: self._emit_strip_edit())
        c_lay.addWidget(self._scale_slider)

        self._rot_slider = SliderRow(
            tr("rotate_label"), -180, 180, 0, step=1, unit="°", default_val=0
        )
        self._rot_slider.value_changed.connect(lambda _: self._emit_strip_edit())
        c_lay.addWidget(self._rot_slider)

        rot_row = QHBoxLayout()
        rot_row.setSpacing(6)
        for deg in (-90, 0, 90):
            lbl = f"+{deg}°" if deg > 0 else f"{deg}°"
            b = QPushButton(lbl)
            b.clicked.connect(lambda checked=False, d=deg: self._set_quick_rot(d))
            rot_row.addWidget(b)
        c_lay.addLayout(rot_row)

        self._ox_slider = SliderRow(tr("offset_x_label"), -100, 100, 0, step=1, unit="%", default_val=0)
        self._ox_slider.value_changed.connect(lambda _: self._emit_strip_edit())
        c_lay.addWidget(self._ox_slider)

        self._oy_slider = SliderRow(tr("offset_y_label"), -100, 100, 0, step=1, unit="%", default_val=0)
        self._oy_slider.value_changed.connect(lambda _: self._emit_strip_edit())
        c_lay.addWidget(self._oy_slider)

        s_lay.addWidget(self._controls_box)
        s_lay.addWidget(make_divider())

        lay.addWidget(self._strip_section)

        self.watermark_panel = WatermarkPanel()
        lay.addWidget(self.watermark_panel)
        lay.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._reset_btn.setText(tr("reset_btn"))
        self._empty_hint.setText(tr("strip_empty_hint"))
        self._scale_slider.set_label(tr("scale_label"))
        self._rot_slider.set_label(tr("rotate_label"))
        self._ox_slider.set_label(tr("offset_x_label"))
        self._oy_slider.set_label(tr("offset_y_label"))
        self.set_selected_strip(self._selected_index, self._selected_strip)
        self.watermark_panel.retranslate_ui()

    def set_mode(self, mode: str) -> None:
        self._strip_section.setVisible(mode == "grid")

    def set_selected_strip(self, index: Optional[int], strip: Optional[StripItem]) -> None:
        self._syncing = True
        self._selected_index = index
        self._selected_strip = strip

        if index is None or strip is None or strip.image is None:
            self._strip_title.setText(
                tr("strip_edit_num", num=index + 1)
                if index is not None
                else tr("strip_edit_section")
            )
            self._reset_btn.setVisible(False)
            self._controls_box.setVisible(False)
            self._empty_hint.setVisible(True)
        else:
            self._strip_title.setText(tr("strip_edit_num", num=index + 1))
            self._reset_btn.setVisible(True)
            self._controls_box.setVisible(True)
            self._empty_hint.setVisible(False)
            self._img_meta_lbl.setText(
                f"{strip.image.name}\n{strip.image.natural_width} × {strip.image.natural_height} px"
            )
            self._scale_slider.set_value(strip.scale, emit=False)
            self._rot_slider.set_value(strip.rotation, emit=False)
            self._ox_slider.set_value(round(strip.offset_x * 100), emit=False)
            self._oy_slider.set_value(round(strip.offset_y * 100), emit=False)

        self._syncing = False

    def set_watermark_state(self, config: WatermarkConfig, presets: List[WatermarkPreset]) -> None:
        self.watermark_panel.set_state(config, presets)

    def _set_quick_rot(self, deg: int) -> None:
        self._rot_slider.set_value(deg, emit=True)

    def _on_reset_strip(self) -> None:
        if self._selected_index is not None:
            self.strip_reset_requested.emit(self._selected_index)

    def _emit_strip_edit(self) -> None:
        if self._syncing or self._selected_index is None:
            return
        self.strip_transform_edited.emit(
            self._selected_index,
            self._ox_slider.value() / 100.0,
            self._oy_slider.value() / 100.0,
            self._scale_slider.value(),
            self._rot_slider.value(),
        )
