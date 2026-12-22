from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..models import CropRect, GridSettings, LoadedImage, StripItem
from .widgets import ColorButton, SliderRow, make_divider

GRID_ASPECT_IDS = ["16:9", "21:9", "3:1", "4:5", "1:1", "custom"]
CROP_ASPECT_IDS = ["free", "1:1", "4:5", "3:4", "16:9"]


class LeftSidebar(QFrame):
    grid_settings_changed = Signal(object)  # GridSettings
    strip_selected = Signal(int)
    strip_upload_requested = Signal(int)
    batch_upload_requested = Signal()
    strips_swapped = Signal(int, int)
    strip_cleared = Signal(int)

    single_upload_requested = Signal()
    crop_aspect_changed = Signal(str)
    crop_reset_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("LeftSidebar")
        self.setFixedWidth(285)

        self._grid_settings = GridSettings()
        self._strips: List[StripItem] = []
        self._pixmaps: Dict[str, QPixmap] = {}
        self._selected_index: Optional[int] = 0
        self._single_image: Optional[LoadedImage] = None
        self._crop_rect = CropRect()
        self._crop_aspect = "free"
        self._syncing = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        self._stack = QStackedWidget()
        scroll.setWidget(self._stack)

        self._build_grid_page()
        self._build_single_page()
        self.retranslate_ui()

    def _build_grid_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        self._grid_sec_lbl = QLabel()
        self._grid_sec_lbl.setProperty("role", "section")
        lay.addWidget(self._grid_sec_lbl)

        self._ar_lbl = QLabel()
        self._ar_lbl.setStyleSheet("color: #a3a3a3;")
        lay.addWidget(self._ar_lbl)

        ar_grid = QGridLayout()
        ar_grid.setSpacing(5)
        self._grid_ar_btns: Dict[str, QPushButton] = {}
        for idx, preset_id in enumerate(GRID_ASPECT_IDS):
            btn = QPushButton(preset_id)
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False, pid=preset_id: self._select_grid_aspect(pid))
            self._grid_ar_btns[preset_id] = btn
            ar_grid.addWidget(btn, idx // 3, idx % 3)
        lay.addLayout(ar_grid)

        self._custom_dim_box = QWidget()
        cd_lay = QHBoxLayout(self._custom_dim_box)
        cd_lay.setContentsMargins(0, 0, 0, 0)
        cd_lay.setSpacing(6)
        self._custom_w = QSpinBox()
        self._custom_w.setRange(100, 12000)
        self._custom_w.setPrefix("W: ")
        self._custom_w.valueChanged.connect(lambda _: self._emit_grid_settings())
        self._custom_h = QSpinBox()
        self._custom_h.setRange(100, 12000)
        self._custom_h.setPrefix("H: ")
        self._custom_h.valueChanged.connect(lambda _: self._emit_grid_settings())
        cd_lay.addWidget(self._custom_w)
        cd_lay.addWidget(self._custom_h)
        lay.addWidget(self._custom_dim_box)

        self._strip_count_slider = SliderRow(
            tr("strip_count"), 2, 15, 5, step=1, unit=tr("strip_unit"), default_val=5
        )
        self._strip_count_slider.value_changed.connect(lambda _: self._emit_grid_settings())
        lay.addWidget(self._strip_count_slider)

        self._angle_slider = SliderRow(
            tr("cut_angle"), -45, 45, 15, step=1, unit="°", default_val=15
        )
        self._angle_slider.value_changed.connect(lambda _: self._emit_grid_settings())
        lay.addWidget(self._angle_slider)

        self._border_slider = SliderRow(
            tr("border_width"), 0, 40, 4, step=1, unit="px", default_val=4
        )
        self._border_slider.value_changed.connect(lambda _: self._emit_grid_settings())
        lay.addWidget(self._border_slider)

        bc_row = QHBoxLayout()
        self._bc_lbl = QLabel()
        self._bc_lbl.setStyleSheet("color: #a3a3a3;")
        bc_row.addWidget(self._bc_lbl)
        bc_row.addStretch()

        for quick_hex in ("#000000", "#ffffff", "#1e1e1e"):
            sw = QPushButton()
            sw.setFixedSize(18, 18)
            sw.setToolTip(quick_hex)
            sw.setStyleSheet(
                f"background-color: {quick_hex}; border: 1px solid #525252; "
                f"border-radius: 9px; padding: 0;"
            )
            sw.clicked.connect(lambda checked=False, h=quick_hex: self._set_border_color(h))
            bc_row.addWidget(sw)

        self._border_color_btn = ColorButton("#000000")
        self._border_color_btn.color_changed.connect(lambda _: self._emit_grid_settings())
        bc_row.addWidget(self._border_color_btn)
        lay.addLayout(bc_row)

        lay.addWidget(make_divider())

        sm_hdr = QHBoxLayout()
        self._sm_title = QLabel()
        self._sm_title.setProperty("role", "section")
        self._batch_btn = QPushButton()
        self._batch_btn.clicked.connect(self.batch_upload_requested.emit)
        sm_hdr.addWidget(self._sm_title)
        sm_hdr.addStretch()
        sm_hdr.addWidget(self._batch_btn)
        lay.addLayout(sm_hdr)

        self._strip_list = QListWidget()
        self._strip_list.setMinimumHeight(240)
        lay.addWidget(self._strip_list, 1)

        self._stack.addWidget(page)

    def _build_single_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        self._single_sec_lbl = QLabel()
        self._single_sec_lbl.setProperty("role", "section")
        lay.addWidget(self._single_sec_lbl)

        self._single_upload_btn = QPushButton()
        self._single_upload_btn.clicked.connect(self.single_upload_requested.emit)
        lay.addWidget(self._single_upload_btn)

        self._single_info_box = QFrame()
        self._single_info_box.setStyleSheet(
            "background-color: #141414; border: 1px solid #2a2a2a; border-radius: 8px;"
        )
        info_lay = QVBoxLayout(self._single_info_box)
        info_lay.setContentsMargins(10, 8, 10, 8)
        info_lay.setSpacing(3)
        self._single_name_lbl = QLabel()
        self._single_name_lbl.setWordWrap(True)
        self._single_orig_lbl = QLabel("")
        self._single_orig_lbl.setProperty("role", "mono")
        self._single_crop_lbl = QLabel("")
        self._single_crop_lbl.setProperty("role", "mono")
        info_lay.addWidget(self._single_name_lbl)
        info_lay.addWidget(self._single_orig_lbl)
        info_lay.addWidget(self._single_crop_lbl)
        lay.addWidget(self._single_info_box)

        lay.addWidget(make_divider())

        crop_hdr = QHBoxLayout()
        self._crop_sec_lbl = QLabel()
        self._crop_sec_lbl.setProperty("role", "section")
        self._crop_reset_btn = QPushButton()
        self._crop_reset_btn.setProperty("role", "ghost")
        self._crop_reset_btn.clicked.connect(self.crop_reset_requested.emit)
        crop_hdr.addWidget(self._crop_sec_lbl)
        crop_hdr.addStretch()
        crop_hdr.addWidget(self._crop_reset_btn)
        lay.addLayout(crop_hdr)

        crop_grid = QGridLayout()
        crop_grid.setSpacing(5)
        self._crop_ar_btns: Dict[str, QPushButton] = {}
        for idx, cid in enumerate(CROP_ASPECT_IDS):
            btn = QPushButton(cid)
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False, c=cid: self.crop_aspect_changed.emit(c))
            self._crop_ar_btns[cid] = btn
            crop_grid.addWidget(btn, idx // 3, idx % 3)
        lay.addLayout(crop_grid)

        self._crop_tip_lbl = QLabel()
        self._crop_tip_lbl.setProperty("role", "muted")
        self._crop_tip_lbl.setWordWrap(True)
        lay.addWidget(self._crop_tip_lbl)
        lay.addStretch()

        self._stack.addWidget(page)

    def retranslate_ui(self) -> None:
        self._grid_sec_lbl.setText(tr("grid_section"))
        self._ar_lbl.setText(tr("aspect_ratio"))
        self._grid_ar_btns["custom"].setText(tr("aspect_free"))
        self._strip_count_slider.set_label(tr("strip_count"), tr("strip_unit"))
        self._angle_slider.set_label(tr("cut_angle"))
        self._border_slider.set_label(tr("border_width"))
        self._bc_lbl.setText(tr("border_color"))
        self._batch_btn.setText(tr("batch_add_btn"))
        self._batch_btn.setToolTip(tr("batch_add_tip"))

        self._single_sec_lbl.setText(tr("single_section"))
        self._crop_sec_lbl.setText(tr("crop_lock_section"))
        self._crop_reset_btn.setText(tr("crop_full_btn"))
        self._crop_ar_btns["free"].setText(tr("crop_free"))
        self._crop_tip_lbl.setText(tr("crop_tip"))

        self.set_grid_state(self._grid_settings, self._strips, self._pixmaps, self._selected_index)
        self.set_single_state(self._single_image, self._crop_rect, self._crop_aspect)

    def set_mode(self, mode: str) -> None:
        self._stack.setCurrentIndex(0 if mode == "grid" else 1)

    def set_grid_state(
        self,
        settings: GridSettings,
        strips: List[StripItem],
        pixmaps: Dict[str, QPixmap],
        selected_index: Optional[int],
    ) -> None:
        self._syncing = True
        self._grid_settings = settings
        self._strips = strips
        self._pixmaps = pixmaps
        self._selected_index = selected_index

        for pid, btn in self._grid_ar_btns.items():
            btn.setChecked(settings.aspect_preset == pid)

        self._custom_dim_box.setVisible(settings.aspect_preset == "custom")
        self._custom_w.setValue(settings.custom_width)
        self._custom_h.setValue(settings.custom_height)

        self._strip_count_slider.set_value(settings.strip_count, emit=False)
        self._angle_slider.set_value(settings.angle, emit=False)
        self._border_slider.set_value(settings.border_width, emit=False)
        self._border_color_btn.set_color(settings.border_color, emit=False)

        visible = strips[: settings.strip_count]
        filled = sum(1 for s in visible if s.image is not None)
        self._sm_title.setText(tr("strip_list_title", filled=filled, total=len(visible)))

        self._strip_list.clear()
        for i, strip in enumerate(visible):
            item = QListWidgetItem()
            row = QWidget()
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(4, 3, 4, 3)
            r_lay.setSpacing(6)

            thumb = QLabel()
            thumb.setFixedSize(32, 32)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setStyleSheet(
                "background-color: #202020; border: 1px solid #303030; "
                "border-radius: 4px; color: #737373; font-size: 10px;"
            )
            if strip.image and strip.image.file_path in pixmaps:
                scaled = pixmaps[strip.image.file_path].scaled(
                    32,
                    32,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                thumb.setPixmap(scaled)
            else:
                thumb.setText(f"#{i + 1}")
            r_lay.addWidget(thumb)

            name_text = (
                tr("strip_item_filled", num=i + 1, name=strip.image.name)
                if strip.image
                else tr("strip_item_empty", num=i + 1)
            )
            sel_btn = QPushButton(name_text)
            sel_btn.setProperty("role", "ghost")
            sel_btn.setStyleSheet("text-align: left; padding: 2px 4px; font-size: 11px;")
            sel_btn.clicked.connect(lambda checked=False, idx=i: self.strip_selected.emit(idx))
            r_lay.addWidget(sel_btn, 1)

            add_btn = QPushButton("+")
            add_btn.setFixedSize(22, 22)
            add_btn.setToolTip(tr("strip_pick_tip"))
            add_btn.clicked.connect(
                lambda checked=False, idx=i: self.strip_upload_requested.emit(idx)
            )
            r_lay.addWidget(add_btn)

            up_btn = QPushButton("↑")
            up_btn.setFixedSize(20, 22)
            up_btn.setEnabled(i > 0)
            up_btn.setToolTip(tr("strip_up_tip"))
            up_btn.clicked.connect(
                lambda checked=False, idx=i: self.strips_swapped.emit(idx, idx - 1)
            )
            r_lay.addWidget(up_btn)

            dn_btn = QPushButton("↓")
            dn_btn.setFixedSize(20, 22)
            dn_btn.setEnabled(i < len(visible) - 1)
            dn_btn.setToolTip(tr("strip_down_tip"))
            dn_btn.clicked.connect(
                lambda checked=False, idx=i: self.strips_swapped.emit(idx, idx + 1)
            )
            r_lay.addWidget(dn_btn)

            if strip.image is not None:
                clr_btn = QPushButton("✕")
                clr_btn.setProperty("role", "danger")
                clr_btn.setFixedSize(20, 22)
                clr_btn.setToolTip(tr("strip_clear_tip"))
                clr_btn.clicked.connect(
                    lambda checked=False, idx=i: self.strip_cleared.emit(idx)
                )
                r_lay.addWidget(clr_btn)

            item.setSizeHint(row.sizeHint())
            self._strip_list.addItem(item)
            self._strip_list.setItemWidget(item, row)
            if selected_index == i:
                item.setSelected(True)

        self._syncing = False

    def set_single_state(
        self,
        image: Optional[LoadedImage],
        crop: CropRect,
        aspect_preset: str,
    ) -> None:
        self._single_image = image
        self._crop_rect = crop
        self._crop_aspect = aspect_preset

        self._single_upload_btn.setText(
            tr("single_change_btn") if image else tr("single_open_btn")
        )
        if image:
            cw = round(crop.width * image.natural_width)
            ch = round(crop.height * image.natural_height)
            self._single_name_lbl.setText(image.name)
            self._single_orig_lbl.setText(
                tr("orig_dims", w=image.natural_width, h=image.natural_height)
            )
            self._single_crop_lbl.setText(tr("crop_dims", w=cw, h=ch))
        else:
            self._single_name_lbl.setText(tr("no_image"))
            self._single_orig_lbl.setText("")
            self._single_crop_lbl.setText("")

        for cid, btn in self._crop_ar_btns.items():
            btn.setChecked(cid == aspect_preset)
            btn.setEnabled(image is not None)

    def _select_grid_aspect(self, preset_id: str) -> None:
        self._grid_settings.aspect_preset = preset_id
        for pid, btn in self._grid_ar_btns.items():
            btn.setChecked(pid == preset_id)
        self._custom_dim_box.setVisible(preset_id == "custom")
        self._emit_grid_settings()

    def _set_border_color(self, hex_color: str) -> None:
        self._border_color_btn.set_color(hex_color, emit=False)
        self._emit_grid_settings()

    def _emit_grid_settings(self) -> None:
        if self._syncing:
            return
        gs = GridSettings(
            aspect_preset=self._grid_settings.aspect_preset,
            custom_width=self._custom_w.value(),
            custom_height=self._custom_h.value(),
            strip_count=round(self._strip_count_slider.value()),
            angle=round(self._angle_slider.value()),
            border_width=round(self._border_slider.value()),
            border_color=self._border_color_btn.color(),
            background_color=self._grid_settings.background_color,
        )
        self._grid_settings = gs
        self.grid_settings_changed.emit(gs)
