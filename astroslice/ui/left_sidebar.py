from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFontComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..models import CropRect, GridSettings, LoadedImage, MosaicItem, MosaicSettings, StripItem
from .canvas_size_widget import CanvasSizeWidget
from .widgets import ColorButton, SliderRow, make_divider

CROP_ASPECT_IDS = ["free", "1:1", "4:5", "3:4", "16:9"]


class LeftSidebar(QFrame):
    # Grid mode signals
    grid_settings_changed = Signal(object)  # GridSettings
    strip_selected = Signal(int)
    strip_upload_requested = Signal(int)
    batch_upload_requested = Signal()
    strips_swapped = Signal(int, int)
    strip_cleared = Signal(int)

    # Mosaic mode signals
    mosaic_settings_changed = Signal(object)  # MosaicSettings
    mosaic_shuffle_requested = Signal()
    mosaic_apply_expand_requested = Signal()
    mosaic_revert_expand_requested = Signal()
    mosaic_add_requested = Signal()
    mosaic_item_selected = Signal(int)
    mosaic_item_lasso_requested = Signal(int)
    mosaic_item_removed = Signal(int)

    # Single mode signals
    single_upload_requested = Signal()
    crop_aspect_changed = Signal(str)
    crop_reset_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("LeftSidebar")
        self.setFixedWidth(295)

        self._grid_settings = GridSettings()
        self._strips: List[StripItem] = []
        self._pixmaps: Dict[str, QPixmap] = {}
        self._selected_strip_idx: Optional[int] = 0

        self._mosaic_settings = MosaicSettings()
        self._mosaic_items: List[MosaicItem] = []
        self._selected_mosaic_idx: Optional[int] = None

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
        self._build_mosaic_page()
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

        self._grid_size_widget = CanvasSizeWidget(
            self._grid_settings.aspect_preset,
            self._grid_settings.orientation,
            self._grid_settings.custom_width,
            self._grid_settings.custom_height,
        )
        self._grid_size_widget.changed.connect(self._on_grid_size_changed)
        lay.addWidget(self._grid_size_widget)

        lay.addWidget(make_divider())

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

        # Instagram Carousel Split (1=Off, 2, 3, 4, 5, 6)
        self._carousel_sec_lbl = QLabel()
        self._carousel_sec_lbl.setProperty("role", "section")
        lay.addWidget(self._carousel_sec_lbl)

        split_row = QHBoxLayout()
        split_row.setSpacing(4)
        self._split_btns: Dict[int, QPushButton] = {}
        self._split_group = QButtonGroup(self)
        self._split_group.setExclusive(True)
        for n in (1, 2, 3, 4, 5, 6):
            b = QPushButton("Off" if n == 1 else f"{n}")
            b.setCheckable(True)
            b.setChecked(n == 1)
            b.setStyleSheet("padding: 4px 2px; font-size: 11px;")
            self._split_group.addButton(b, n)
            self._split_btns[n] = b
            split_row.addWidget(b)
        self._split_group.idClicked.connect(self._on_carousel_split_clicked)
        lay.addLayout(split_row)

        self._ig_match_row = QWidget()
        im_lay = QHBoxLayout(self._ig_match_row)
        im_lay.setContentsMargins(0, 0, 0, 0)
        im_lay.setSpacing(6)
        self._btn_ig_45 = QPushButton()
        self._btn_ig_45.setStyleSheet("font-size: 11px; padding: 4px 6px;")
        self._btn_ig_45.clicked.connect(lambda: self._apply_ig_carousel_ratio(4, 5))
        self._btn_ig_11 = QPushButton()
        self._btn_ig_11.setStyleSheet("font-size: 11px; padding: 4px 6px;")
        self._btn_ig_11.clicked.connect(lambda: self._apply_ig_carousel_ratio(1, 1))
        im_lay.addWidget(self._btn_ig_45)
        im_lay.addWidget(self._btn_ig_11)
        self._ig_match_row.setVisible(False)
        lay.addWidget(self._ig_match_row)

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
        self._strip_list.setMinimumHeight(210)
        lay.addWidget(self._strip_list, 1)

        self._stack.addWidget(page)

    def _build_mosaic_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(11)

        self._mosaic_sec_lbl = QLabel()
        self._mosaic_sec_lbl.setProperty("role", "section")
        lay.addWidget(self._mosaic_sec_lbl)

        self._mosaic_size_widget = CanvasSizeWidget(
            self._mosaic_settings.aspect_preset,
            self._mosaic_settings.orientation,
            self._mosaic_settings.custom_width,
            self._mosaic_settings.custom_height,
        )
        self._mosaic_size_widget.changed.connect(self._on_mosaic_size_changed)
        lay.addWidget(self._mosaic_size_widget)

        lay.addWidget(make_divider())

        # Auto-Layout Style
        self._style_lbl = QLabel()
        self._style_lbl.setStyleSheet("color: #a3a3a3;")
        lay.addWidget(self._style_lbl)

        style_row = QHBoxLayout()
        style_row.setSpacing(5)
        self._style_btns: Dict[str, QPushButton] = {}
        self._style_group = QButtonGroup(self)
        self._style_group.setExclusive(True)
        for idx, sid in enumerate(("organic", "hero", "staggered")):
            b = QPushButton(sid)
            b.setCheckable(True)
            b.setChecked(sid == self._mosaic_settings.layout_style)
            self._style_group.addButton(b, idx)
            self._style_btns[sid] = b
            style_row.addWidget(b)
        self._style_group.idClicked.connect(self._on_mosaic_style_clicked)
        lay.addLayout(style_row)

        self._util_slider = SliderRow(
            tr("mosaic_utilization"), 55, 95, 82, step=1, unit="%", default_val=82
        )
        self._util_slider.value_changed.connect(lambda _: self._emit_mosaic_settings())
        lay.addWidget(self._util_slider)

        self._spacing_slider = SliderRow(
            tr("mosaic_spacing"), 0, 15, 3, step=1, unit="%", default_val=3
        )
        self._spacing_slider.value_changed.connect(lambda _: self._emit_mosaic_settings())
        lay.addWidget(self._spacing_slider)

        self._util_readout_lbl = QLabel("")
        self._util_readout_lbl.setProperty("role", "mono")
        self._util_readout_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._util_readout_lbl.setStyleSheet(
            "background-color: #141414; border: 1px solid #2b2b2b; "
            "border-radius: 6px; padding: 4px 6px; color: #d4d4d4;"
        )
        self._util_readout_lbl.setVisible(False)
        lay.addWidget(self._util_readout_lbl)

        self._shuffle_btn = QPushButton()
        self._shuffle_btn.setProperty("role", "primary")
        self._shuffle_btn.clicked.connect(self.mosaic_shuffle_requested.emit)
        lay.addWidget(self._shuffle_btn)

        # Voronoi Mask Expansion Preview & Apply / Revert
        self._preview_expand_chk = QCheckBox()
        self._preview_expand_chk.setChecked(self._mosaic_settings.preview_expand)
        self._preview_expand_chk.toggled.connect(lambda _: self._emit_mosaic_settings())
        lay.addWidget(self._preview_expand_chk)

        exp_row = QHBoxLayout()
        exp_row.setSpacing(6)
        self._apply_expand_btn = QPushButton()
        self._apply_expand_btn.setStyleSheet(
            "QPushButton { background-color: #203b2a; color: #bbf7d0; "
            "border: 1px solid #2f6b47; border-radius: 6px; padding: 5px 8px; font-weight: 600; }"
            "QPushButton:hover { background-color: #285238; color: #ffffff; }"
            "QPushButton:disabled { background-color: #1b1b1b; color: #555555; border-color: #262626; }"
        )
        self._apply_expand_btn.clicked.connect(self.mosaic_apply_expand_requested.emit)
        self._revert_expand_btn = QPushButton()
        self._revert_expand_btn.clicked.connect(self.mosaic_revert_expand_requested.emit)
        exp_row.addWidget(self._apply_expand_btn, 1)
        exp_row.addWidget(self._revert_expand_btn)
        lay.addLayout(exp_row)

        # Space Background Color
        bg_row = QHBoxLayout()
        self._mosaic_bg_lbl = QLabel()
        self._mosaic_bg_lbl.setStyleSheet("color: #a3a3a3;")
        bg_row.addWidget(self._mosaic_bg_lbl)
        bg_row.addStretch()
        for qhex in ("#000000", "#030305", "#090c14"):
            sw = QPushButton()
            sw.setFixedSize(18, 18)
            sw.setToolTip(qhex)
            sw.setStyleSheet(
                f"background-color: {qhex}; border: 1px solid #525252; "
                f"border-radius: 9px; padding: 0;"
            )
            sw.clicked.connect(lambda checked=False, h=qhex: self._set_mosaic_bg(h))
            bg_row.addWidget(sw)
        self._mosaic_bg_btn = ColorButton(self._mosaic_settings.background_color)
        self._mosaic_bg_btn.color_changed.connect(lambda _: self._emit_mosaic_settings())
        bg_row.addWidget(self._mosaic_bg_btn)
        lay.addLayout(bg_row)

        lay.addWidget(make_divider())

        # Catalog Labels Settings
        self._labels_sec_lbl = QLabel()
        self._labels_sec_lbl.setProperty("role", "section")
        lay.addWidget(self._labels_sec_lbl)

        self._show_labels_chk = QCheckBox()
        self._show_labels_chk.setChecked(self._mosaic_settings.show_labels)
        self._show_labels_chk.toggled.connect(lambda _: self._emit_mosaic_settings())
        lay.addWidget(self._show_labels_chk)

        self._label_font_combo = QFontComboBox()
        self._label_font_combo.setCurrentFont(QFont(self._mosaic_settings.label_font_family))
        self._label_font_combo.currentFontChanged.connect(lambda _: self._emit_mosaic_settings())
        lay.addWidget(self._label_font_combo)

        self._label_size_slider = SliderRow(
            tr("mosaic_label_size"), 12, 64, 24, step=1, unit="px", default_val=24
        )
        self._label_size_slider.value_changed.connect(lambda _: self._emit_mosaic_settings())
        lay.addWidget(self._label_size_slider)

        self._label_opacity_slider = SliderRow(
            tr("mosaic_label_opacity"), 20, 100, 85, step=1, unit="%", default_val=85
        )
        self._label_opacity_slider.value_changed.connect(lambda _: self._emit_mosaic_settings())
        lay.addWidget(self._label_opacity_slider)

        lay.addWidget(make_divider())

        # Objects List Header
        obj_hdr = QHBoxLayout()
        self._mosaic_list_title = QLabel()
        self._mosaic_list_title.setProperty("role", "section")
        self._mosaic_add_btn = QPushButton()
        self._mosaic_add_btn.clicked.connect(self.mosaic_add_requested.emit)
        obj_hdr.addWidget(self._mosaic_list_title)
        obj_hdr.addStretch()
        obj_hdr.addWidget(self._mosaic_add_btn)
        lay.addLayout(obj_hdr)

        self._mosaic_list = QListWidget()
        self._mosaic_list.setMinimumHeight(180)
        lay.addWidget(self._mosaic_list, 1)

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
        self._single_info_box.setObjectName("SingleInfoBox")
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
        # Grid page
        self._grid_sec_lbl.setText(tr("grid_section"))
        self._grid_size_widget.retranslate_ui()
        self._strip_count_slider.set_label(tr("strip_count"), tr("strip_unit"))
        self._angle_slider.set_label(tr("cut_angle"))
        self._border_slider.set_label(tr("border_width"))
        self._bc_lbl.setText(tr("border_color"))
        self._carousel_sec_lbl.setText(tr("carousel_section"))
        self._split_btns[1].setText(tr("carousel_off"))
        self._btn_ig_45.setText(tr("carousel_match_45"))
        self._btn_ig_11.setText(tr("carousel_match_11"))
        self._batch_btn.setText(tr("batch_add_btn"))
        self._batch_btn.setToolTip(tr("batch_add_tip"))

        # Mosaic page
        self._mosaic_sec_lbl.setText(tr("mosaic_section"))
        self._mosaic_size_widget.retranslate_ui()
        self._style_lbl.setText(tr("mosaic_layout_style"))
        self._style_btns["organic"].setText(tr("mosaic_style_organic"))
        self._style_btns["hero"].setText(tr("mosaic_style_hero"))
        self._style_btns["staggered"].setText(tr("mosaic_style_staggered"))
        self._util_slider.set_label(tr("mosaic_utilization"))
        self._spacing_slider.set_label(tr("mosaic_spacing"))
        self._shuffle_btn.setText(tr("mosaic_shuffle_btn"))
        self._preview_expand_chk.setText(tr("mosaic_preview_expand"))
        self._apply_expand_btn.setText(tr("mosaic_apply_expand"))
        self._revert_expand_btn.setText(tr("mosaic_revert_expand"))
        self._mosaic_bg_lbl.setText(tr("mosaic_bg_color"))
        self._labels_sec_lbl.setText(tr("mosaic_labels_section"))
        self._show_labels_chk.setText(tr("mosaic_show_labels"))
        self._label_size_slider.set_label(tr("mosaic_label_size"))
        self._label_opacity_slider.set_label(tr("mosaic_label_opacity"))
        self._mosaic_add_btn.setText(tr("mosaic_add_btn"))
        self._mosaic_add_btn.setToolTip(tr("mosaic_add_tip"))

        # Single page
        self._single_sec_lbl.setText(tr("single_section"))
        self._crop_sec_lbl.setText(tr("crop_lock_section"))
        self._crop_reset_btn.setText(tr("crop_full_btn"))
        self._crop_ar_btns["free"].setText(tr("crop_free"))
        self._crop_tip_lbl.setText(tr("crop_tip"))

        self.set_grid_state(
            self._grid_settings, self._strips, self._pixmaps, self._selected_strip_idx
        )
        self.set_mosaic_state(
            self._mosaic_settings, self._mosaic_items, self._pixmaps, self._selected_mosaic_idx
        )
        self.set_single_state(self._single_image, self._crop_rect, self._crop_aspect)

    def set_mode(self, mode: str) -> None:
        idx = {"grid": 0, "mosaic": 1, "single": 2}.get(mode, 0)
        self._stack.setCurrentIndex(idx)

    def set_grid_state(
        self,
        settings: GridSettings,
        strips: List[StripItem],
        pixmaps: Dict[str, QPixmap],
        selected_index: Optional[int],
    ) -> None:
        self._syncing = True
        self._grid_settings = GridSettings(
            aspect_preset=settings.aspect_preset,
            orientation=settings.orientation,
            custom_width=settings.custom_width,
            custom_height=settings.custom_height,
            strip_count=settings.strip_count,
            angle=settings.angle,
            border_width=settings.border_width,
            border_color=settings.border_color,
            background_color=settings.background_color,
            carousel_splits=settings.carousel_splits,
        )
        self._strips = strips
        self._pixmaps = pixmaps
        self._selected_strip_idx = selected_index

        self._grid_size_widget.set_state(
            settings.aspect_preset,
            settings.orientation,
            settings.custom_width,
            settings.custom_height,
        )
        self._strip_count_slider.set_value(settings.strip_count, emit=False)
        self._angle_slider.set_value(settings.angle, emit=False)
        self._border_slider.set_value(settings.border_width, emit=False)
        self._border_color_btn.set_color(settings.border_color, emit=False)
        self._split_group.blockSignals(True)
        btn_s = self._split_btns.get(settings.carousel_splits)
        if btn_s is not None:
            btn_s.setChecked(True)
        self._split_group.blockSignals(False)
        self._ig_match_row.setVisible(settings.carousel_splits > 1)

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
            add_btn.setProperty("role", "icon")
            add_btn.setFixedSize(24, 22)
            add_btn.setToolTip(tr("strip_pick_tip"))
            add_btn.clicked.connect(
                lambda checked=False, idx=i: self.strip_upload_requested.emit(idx)
            )
            r_lay.addWidget(add_btn)

            up_btn = QPushButton("↑")
            up_btn.setProperty("role", "icon")
            up_btn.setFixedSize(22, 22)
            up_btn.setEnabled(i > 0)
            up_btn.setToolTip(tr("strip_up_tip"))
            up_btn.clicked.connect(
                lambda checked=False, idx=i: self.strips_swapped.emit(idx, idx - 1)
            )
            r_lay.addWidget(up_btn)

            dn_btn = QPushButton("↓")
            dn_btn.setProperty("role", "icon")
            dn_btn.setFixedSize(22, 22)
            dn_btn.setEnabled(i < len(visible) - 1)
            dn_btn.setToolTip(tr("strip_down_tip"))
            dn_btn.clicked.connect(
                lambda checked=False, idx=i: self.strips_swapped.emit(idx, idx + 1)
            )
            r_lay.addWidget(dn_btn)

            if strip.image is not None:
                clr_btn = QPushButton("✕")
                clr_btn.setProperty("role", "icon-danger")
                clr_btn.setFixedSize(22, 22)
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

    def set_mosaic_state(
        self,
        settings: MosaicSettings,
        items: List[MosaicItem],
        pixmaps: Dict[str, QPixmap],
        selected_index: Optional[int],
        core_util: Optional[float] = None,
        expanded_util: Optional[float] = None,
        has_proposal: bool = False,
        is_expanded: bool = False,
    ) -> None:
        self._syncing = True
        self._mosaic_settings = MosaicSettings(
            aspect_preset=settings.aspect_preset,
            orientation=settings.orientation,
            custom_width=settings.custom_width,
            custom_height=settings.custom_height,
            background_color=settings.background_color,
            layout_style=settings.layout_style,
            target_utilization=settings.target_utilization,
            spacing=settings.spacing,
            preview_expand=settings.preview_expand,
            show_labels=settings.show_labels,
            label_font_family=settings.label_font_family,
            label_font_size=settings.label_font_size,
            label_color=settings.label_color,
            label_opacity=settings.label_opacity,
        )
        self._mosaic_items = items
        self._pixmaps = pixmaps
        self._selected_mosaic_idx = selected_index

        self._mosaic_size_widget.set_state(
            settings.aspect_preset,
            settings.orientation,
            settings.custom_width,
            settings.custom_height,
        )
        self._style_group.blockSignals(True)
        for sid, btn in self._style_btns.items():
            btn.setChecked(sid == settings.layout_style)
        self._style_group.blockSignals(False)
        self._util_slider.set_value(settings.target_utilization, emit=False)
        self._spacing_slider.set_value(settings.spacing, emit=False)
        self._preview_expand_chk.setChecked(settings.preview_expand)

        if core_util is not None and expanded_util is not None and len(items) > 0:
            self._util_readout_lbl.setText(
                tr("mosaic_util_readout", core=core_util, exp=expanded_util)
            )
            self._util_readout_lbl.setVisible(True)
        else:
            self._util_readout_lbl.setVisible(False)

        self._apply_expand_btn.setEnabled(has_proposal and not is_expanded)
        self._revert_expand_btn.setVisible(is_expanded)
        self._mosaic_bg_btn.set_color(settings.background_color, emit=False)
        self._show_labels_chk.setChecked(settings.show_labels)
        self._label_font_combo.setCurrentFont(QFont(settings.label_font_family))
        self._label_size_slider.set_value(settings.label_font_size, emit=False)
        self._label_opacity_slider.set_value(settings.label_opacity, emit=False)

        self._mosaic_list_title.setText(tr("mosaic_items_title", n=len(items)))
        self._mosaic_list.clear()

        for i, mitem in enumerate(items):
            li = QListWidgetItem()
            row = QWidget()
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(4, 3, 4, 3)
            r_lay.setSpacing(6)

            thumb = QLabel()
            thumb.setFixedSize(32, 32)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setStyleSheet(
                "background-color: #101014; border: 1px solid #303030; border-radius: 4px;"
            )
            if mitem.image.file_path in pixmaps:
                thumb.setPixmap(
                    pixmaps[mitem.image.file_path].scaled(
                        32,
                        32,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            r_lay.addWidget(thumb)

            display = mitem.label.strip() or mitem.image.name
            sel_btn = QPushButton(display)
            sel_btn.setProperty("role", "ghost")
            sel_btn.setStyleSheet("text-align: left; padding: 2px 4px; font-size: 11px;")
            sel_btn.clicked.connect(
                lambda checked=False, idx=i: self.mosaic_item_selected.emit(idx)
            )
            r_lay.addWidget(sel_btn, 1)

            lasso_btn = QPushButton("✂")
            lasso_btn.setProperty("role", "icon")
            lasso_btn.setFixedSize(26, 22)
            lasso_btn.setToolTip(tr("mosaic_open_lasso"))
            lasso_btn.clicked.connect(
                lambda checked=False, idx=i: self.mosaic_item_lasso_requested.emit(idx)
            )
            r_lay.addWidget(lasso_btn)

            del_btn = QPushButton("✕")
            del_btn.setProperty("role", "icon-danger")
            del_btn.setFixedSize(22, 22)
            del_btn.setToolTip(tr("strip_clear_tip"))
            del_btn.clicked.connect(
                lambda checked=False, idx=i: self.mosaic_item_removed.emit(idx)
            )
            r_lay.addWidget(del_btn)

            li.setSizeHint(row.sizeHint())
            self._mosaic_list.addItem(li)
            self._mosaic_list.setItemWidget(li, row)
            if selected_index == i:
                li.setSelected(True)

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

    # --- Internal Emitters ---
    def _on_grid_size_changed(self, preset_id: str, orientation: str, cw: int, ch: int) -> None:
        self._grid_settings.aspect_preset = preset_id
        self._grid_settings.orientation = orientation
        self._grid_settings.custom_width = cw
        self._grid_settings.custom_height = ch
        self._emit_grid_settings()

    def _on_carousel_split_clicked(self, n: int) -> None:
        self._grid_settings.carousel_splits = n
        self._ig_match_row.setVisible(n > 1)
        self._emit_grid_settings()

    def _apply_ig_carousel_ratio(self, slide_w_ratio: int, slide_h_ratio: int) -> None:
        n = max(2, self._grid_settings.carousel_splits)
        # 1080px per IG slide width -> exact Instagram native resolution
        total_w = 1080 * n
        total_h = round(1080 * (slide_h_ratio / float(slide_w_ratio)))
        self._grid_settings.aspect_preset = "custom"
        self._grid_settings.orientation = "landscape"
        self._grid_settings.custom_width = total_w
        self._grid_settings.custom_height = total_h
        self._grid_size_widget.set_state("custom", "landscape", total_w, total_h)
        self._emit_grid_settings()

    def _set_border_color(self, hex_color: str) -> None:
        self._border_color_btn.set_color(hex_color, emit=False)
        self._emit_grid_settings()

    def _emit_grid_settings(self) -> None:
        if self._syncing:
            return
        gs = GridSettings(
            aspect_preset=self._grid_settings.aspect_preset,
            orientation=self._grid_settings.orientation,
            custom_width=self._grid_settings.custom_width,
            custom_height=self._grid_settings.custom_height,
            strip_count=round(self._strip_count_slider.value()),
            angle=round(self._angle_slider.value()),
            border_width=round(self._border_slider.value()),
            border_color=self._border_color_btn.color(),
            background_color=self._grid_settings.background_color,
            carousel_splits=self._grid_settings.carousel_splits,
        )
        self._grid_settings = gs
        self.grid_settings_changed.emit(gs)

    def _on_mosaic_size_changed(self, preset_id: str, orientation: str, cw: int, ch: int) -> None:
        self._mosaic_settings.aspect_preset = preset_id
        self._mosaic_settings.orientation = orientation
        self._mosaic_settings.custom_width = cw
        self._mosaic_settings.custom_height = ch
        self._emit_mosaic_settings()

    def _on_mosaic_style_clicked(self, idx: int) -> None:
        styles = ("organic", "hero", "staggered")
        self._mosaic_settings.layout_style = styles[idx]
        self._emit_mosaic_settings()

    def _set_mosaic_bg(self, hex_color: str) -> None:
        self._mosaic_bg_btn.set_color(hex_color, emit=False)
        self._emit_mosaic_settings()

    def _emit_mosaic_settings(self) -> None:
        if self._syncing:
            return
        ms = MosaicSettings(
            aspect_preset=self._mosaic_settings.aspect_preset,
            orientation=self._mosaic_settings.orientation,
            custom_width=self._mosaic_settings.custom_width,
            custom_height=self._mosaic_settings.custom_height,
            background_color=self._mosaic_bg_btn.color(),
            layout_style=self._mosaic_settings.layout_style,
            target_utilization=round(self._util_slider.value(), 1),
            spacing=round(self._spacing_slider.value(), 1),
            preview_expand=self._preview_expand_chk.isChecked(),
            show_labels=self._show_labels_chk.isChecked(),
            label_font_family=self._label_font_combo.currentFont().family(),
            label_font_size=round(self._label_size_slider.value()),
            label_color=self._mosaic_settings.label_color,
            label_opacity=round(self._label_opacity_slider.value()),
        )
        self._mosaic_settings = ms
        self.mosaic_settings_changed.emit(ms)
