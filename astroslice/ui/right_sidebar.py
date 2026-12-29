from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..adjustments import ColorAdjustments
from ..i18n import tr
from ..models import MosaicItem, StripItem, WatermarkConfig, WatermarkPreset
from .adjust_panel import QuickAdjustPanel
from .watermark_panel import WatermarkPanel
from .widgets import CollapsibleSection, SliderRow, make_divider


class RightSidebar(QFrame):
    # Grid strip signals
    strip_transform_edited = Signal(int, float, float, float, float)  # idx, ox, oy, scale, rot
    strip_reset_requested = Signal(int)

    # Mosaic object signals
    mosaic_item_edited = Signal(int, object)  # idx, dict of updates
    mosaic_lasso_requested = Signal(int)
    mosaic_hero_requested = Signal(int)
    mosaic_layer_moved = Signal(int, int)  # idx, delta (+1 forward, -1 backward)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("RightSidebar")
        self.setFixedWidth(312)

        self._selected_strip_index: Optional[int] = None
        self._selected_strip: Optional[StripItem] = None

        self._selected_mosaic_index: Optional[int] = None
        self._selected_mosaic: Optional[MosaicItem] = None
        self._selected_mosaic_is_hero: bool = False
        self._mosaic_total: int = 0
        self._syncing = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(14, 14, 20, 14)
        lay.setSpacing(12)
        scroll.setWidget(content)

        self._build_strip_section(lay)
        self._build_mosaic_section(lay)

        self.adjust_panel = QuickAdjustPanel()
        self._adjust_collapsible = CollapsibleSection(tr("adj_section"), self.adjust_panel, expanded=True)
        lay.addWidget(self._adjust_collapsible)

        self.watermark_panel = WatermarkPanel()
        self._wm_collapsible = CollapsibleSection(tr("wm_section"), self.watermark_panel, expanded=False)
        lay.addWidget(self._wm_collapsible)
        lay.addStretch()

        self.retranslate_ui()

    def _build_strip_section(self, parent_lay: QVBoxLayout) -> None:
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
            b.clicked.connect(lambda checked=False, d=deg: self._rot_slider.set_value(d, emit=True))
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
        parent_lay.addWidget(self._strip_section)

    def _build_mosaic_section(self, parent_lay: QVBoxLayout) -> None:
        self._mosaic_section = QWidget()
        m_lay = QVBoxLayout(self._mosaic_section)
        m_lay.setContentsMargins(0, 0, 0, 0)
        m_lay.setSpacing(10)

        self._m_title = QLabel()
        self._m_title.setProperty("role", "section")
        m_lay.addWidget(self._m_title)

        self._m_empty_hint = QLabel()
        self._m_empty_hint.setProperty("role", "muted")
        self._m_empty_hint.setWordWrap(True)
        m_lay.addWidget(self._m_empty_hint)

        self._m_controls = QWidget()
        mc = QVBoxLayout(self._m_controls)
        mc.setContentsMargins(0, 0, 0, 0)
        mc.setSpacing(9)

        self._m_lasso_btn = QPushButton()
        self._m_lasso_btn.setProperty("role", "primary")
        self._m_lasso_btn.clicked.connect(self._on_open_lasso)
        mc.addWidget(self._m_lasso_btn)

        self._m_hero_btn = QPushButton()
        self._m_hero_btn.clicked.connect(self._on_set_hero)
        mc.addWidget(self._m_hero_btn)

        self._m_scale_slider = SliderRow(
            tr("scale_label"), 6, 120, 34, step=1, unit="%", default_val=34
        )
        self._m_scale_slider.value_changed.connect(lambda _: self._emit_mosaic_edit())
        mc.addWidget(self._m_scale_slider)

        self._m_rot_slider = SliderRow(
            tr("rotate_label"), -180, 180, 0, step=1, unit="°", default_val=0
        )
        self._m_rot_slider.value_changed.connect(lambda _: self._emit_mosaic_edit())
        mc.addWidget(self._m_rot_slider)

        self._m_feather_slider = SliderRow(
            tr("mosaic_feather"), 0, 100, 22, step=1, unit="%", default_val=22
        )
        self._m_feather_slider.value_changed.connect(lambda _: self._emit_mosaic_edit())
        mc.addWidget(self._m_feather_slider)

        self._m_black_slider = SliderRow(
            tr("mosaic_black_cut"), 0, 80, 10, step=1, unit="", default_val=10
        )
        self._m_black_slider.value_changed.connect(lambda _: self._emit_mosaic_edit())
        mc.addWidget(self._m_black_slider)

        self._m_bm_lbl = QLabel()
        self._m_bm_lbl.setStyleSheet("color: #a3a3a3;")
        mc.addWidget(self._m_bm_lbl)

        bm_row = QHBoxLayout()
        bm_row.setSpacing(5)
        self._m_bm_btns: Dict[str, QPushButton] = {}
        self._m_bm_group = QButtonGroup(self)
        self._m_bm_group.setExclusive(True)
        for idx, (bid, blabel) in enumerate(
            [("screen", "Screen"), ("lighten", "Lighten"), ("normal", "Normal")]
        ):
            b = QPushButton(blabel)
            b.setCheckable(True)
            self._m_bm_group.addButton(b, idx)
            self._m_bm_btns[bid] = b
            bm_row.addWidget(b)
        self._m_bm_group.idClicked.connect(lambda _: self._emit_mosaic_edit())
        mc.addLayout(bm_row)

        self._m_label_lbl = QLabel()
        self._m_label_lbl.setStyleSheet("color: #a3a3a3;")
        mc.addWidget(self._m_label_lbl)

        self._m_label_input = QLineEdit()
        self._m_label_input.textChanged.connect(lambda _: self._emit_mosaic_edit())
        mc.addWidget(self._m_label_input)

        self._m_show_lbl_chk = QCheckBox()
        self._m_show_lbl_chk.toggled.connect(lambda _: self._emit_mosaic_edit())
        mc.addWidget(self._m_show_lbl_chk)

        layer_row = QHBoxLayout()
        layer_row.setSpacing(6)
        self._m_back_btn = QPushButton()
        self._m_back_btn.clicked.connect(lambda: self._emit_layer_move(-1))
        self._m_fwd_btn = QPushButton()
        self._m_fwd_btn.clicked.connect(lambda: self._emit_layer_move(1))
        layer_row.addWidget(self._m_back_btn)
        layer_row.addWidget(self._m_fwd_btn)
        mc.addLayout(layer_row)

        m_lay.addWidget(self._m_controls)
        m_lay.addWidget(make_divider())
        parent_lay.addWidget(self._mosaic_section)

    def retranslate_ui(self) -> None:
        self._reset_btn.setText(tr("reset_btn"))
        self._empty_hint.setText(tr("strip_empty_hint"))
        self._scale_slider.set_label(tr("scale_label"))
        self._rot_slider.set_label(tr("rotate_label"))
        self._ox_slider.set_label(tr("offset_x_label"))
        self._oy_slider.set_label(tr("offset_y_label"))

        self._m_title.setText(tr("mosaic_edit_section"))
        self._m_empty_hint.setText(tr("mosaic_empty_hint"))
        self._m_lasso_btn.setText(tr("mosaic_open_lasso"))
        self._m_scale_slider.set_label(tr("scale_label"))
        self._m_rot_slider.set_label(tr("rotate_label"))
        self._m_feather_slider.set_label(tr("mosaic_feather"))
        self._m_black_slider.set_label(tr("mosaic_black_cut"))
        self._m_bm_lbl.setText(tr("mosaic_blend_mode"))
        self._m_label_lbl.setText(tr("mosaic_item_label"))
        self._m_show_lbl_chk.setText(tr("mosaic_show_item_label"))
        self._m_back_btn.setText(tr("mosaic_layer_down"))
        self._m_fwd_btn.setText(tr("mosaic_layer_up"))

        self.set_selected_strip(self._selected_strip_index, self._selected_strip)
        self.set_selected_mosaic(
            self._selected_mosaic_index,
            self._selected_mosaic,
            self._mosaic_total,
            self._selected_mosaic_is_hero,
        )
        self.adjust_panel.retranslate_ui()
        self._adjust_collapsible.set_title(tr("adj_section"))
        self.watermark_panel.retranslate_ui()
        self._wm_collapsible.set_title(tr("wm_section"))

    def set_mode(self, mode: str) -> None:
        self._strip_section.setVisible(mode in ("grid", "summary", "bento"))
        self._mosaic_section.setVisible(mode == "mosaic")

    def set_selected_strip(self, index: Optional[int], strip: Optional[StripItem]) -> None:
        self._syncing = True
        self._selected_strip_index = index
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

    def set_selected_mosaic(
        self,
        index: Optional[int],
        item: Optional[MosaicItem],
        total: int,
        is_hero: bool = False,
    ) -> None:
        self._syncing = True
        self._selected_mosaic_index = index
        self._selected_mosaic = item
        self._mosaic_total = total
        self._selected_mosaic_is_hero = is_hero

        if index is None or item is None:
            self._m_controls.setVisible(False)
            self._m_empty_hint.setVisible(True)
        else:
            self._m_controls.setVisible(True)
            self._m_empty_hint.setVisible(False)
            self._m_hero_btn.setText(tr("mosaic_is_hero") if is_hero else tr("mosaic_set_hero"))
            self._m_hero_btn.setToolTip(tr("mosaic_hero_tip"))
            if is_hero:
                self._m_hero_btn.setStyleSheet(
                    "QPushButton { background-color: #3d3012; color: #fbbf24; "
                    "border: 1px solid #b45309; border-radius: 6px; padding: 5px 8px; font-weight: 600; }"
                )
            else:
                self._m_hero_btn.setStyleSheet("")
            self._m_scale_slider.set_value(round(item.scale * 100), emit=False)
            self._m_rot_slider.set_value(round(item.rotation), emit=False)
            self._m_feather_slider.set_value(item.feather, emit=False)
            self._m_black_slider.set_value(item.black_cut, emit=False)
            for bid, b in self._m_bm_btns.items():
                b.setChecked(item.blend_mode == bid)
            if self._m_label_input.text() != item.label:
                self._m_label_input.setText(item.label)
            self._m_show_lbl_chk.setChecked(item.show_label)
            self._m_back_btn.setEnabled(index > 0)
            self._m_fwd_btn.setEnabled(index < total - 1)

        self._syncing = False

    def set_adjustments_state(self, adj: ColorAdjustments, target_name: str = "") -> None:
        self.adjust_panel.set_state(adj, target_name)

    def set_watermark_state(self, config: WatermarkConfig, presets: List[WatermarkPreset]) -> None:
        self.watermark_panel.set_state(config, presets)

    def _on_reset_strip(self) -> None:
        if self._selected_strip_index is not None:
            self.strip_reset_requested.emit(self._selected_strip_index)

    def _emit_strip_edit(self) -> None:
        if self._syncing or self._selected_strip_index is None:
            return
        self.strip_transform_edited.emit(
            self._selected_strip_index,
            self._ox_slider.value() / 100.0,
            self._oy_slider.value() / 100.0,
            self._scale_slider.value(),
            self._rot_slider.value(),
        )

    def _on_open_lasso(self) -> None:
        if self._selected_mosaic_index is not None:
            self.mosaic_lasso_requested.emit(self._selected_mosaic_index)

    def _on_set_hero(self) -> None:
        if self._selected_mosaic_index is not None:
            self.mosaic_hero_requested.emit(self._selected_mosaic_index)

    def _emit_layer_move(self, delta: int) -> None:
        if self._selected_mosaic_index is not None:
            self.mosaic_layer_moved.emit(self._selected_mosaic_index, delta)

    def _emit_mosaic_edit(self) -> None:
        if self._syncing or self._selected_mosaic_index is None:
            return
        blend = "screen"
        for bid, b in self._m_bm_btns.items():
            if b.isChecked():
                blend = bid
                break
        self.mosaic_item_edited.emit(
            self._selected_mosaic_index,
            {
                "scale": self._m_scale_slider.value() / 100.0,
                "rotation": self._m_rot_slider.value(),
                "feather": round(self._m_feather_slider.value(), 1),
                "black_cut": round(self._m_black_slider.value()),
                "blend_mode": blend,
                "label": self._m_label_input.text().strip(),
                "show_label": self._m_show_lbl_chk.isChecked(),
            },
        )
