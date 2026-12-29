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
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..bento_renderer import active_bento_slot_count, ensure_bento_slots
from ..i18n import tr
from ..models import (
    BentoSettings,
    BentoSlot,
    GridSettings,
    MosaicItem,
    MosaicSettings,
    StripItem,
    SummarySettings,
    SummarySlot,
)
from .background_widget import BackgroundControlWidget
from .canvas_size_widget import CanvasSizeWidget
from .carousel_widget import CarouselSplitWidget
from .widgets import ColorButton, SliderRow, make_divider
from .wrapped_sidebar import WrappedSidebarPage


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
    mosaic_item_hero_requested = Signal(int)
    mosaic_item_removed = Signal(int)

    # Summary (01..12) mode signals
    summary_settings_changed = Signal(object)  # SummarySettings
    summary_slot_selected = Signal(int)
    summary_slot_upload_requested = Signal(int)
    summary_batch_upload_requested = Signal()
    summary_slot_flipped = Signal(int)
    summary_slots_swapped = Signal(int, int)
    summary_slot_cleared = Signal(int)

    # Bento / Classic Grid mode signals
    bento_settings_changed = Signal(object)  # BentoSettings
    bento_shuffle_requested = Signal()
    bento_slot_selected = Signal(int)
    bento_slot_upload_requested = Signal(int)
    bento_batch_upload_requested = Signal()
    bento_slots_swapped = Signal(int, int)
    bento_slot_cleared = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("LeftSidebar")
        self.setFixedWidth(312)

        self._grid_settings = GridSettings()
        self._strips: List[StripItem] = []
        self._pixmaps: Dict[str, QPixmap] = {}
        self._selected_strip_idx: Optional[int] = 0

        self._mosaic_settings = MosaicSettings()
        self._mosaic_items: List[MosaicItem] = []
        self._selected_mosaic_idx: Optional[int] = None
        self._last_mosaic_list_sig: Optional[tuple] = None

        self._summary_settings = SummarySettings()
        self._summary_slots: List[SummarySlot] = []
        self._selected_summary_idx: Optional[int] = 0

        self._bento_settings = BentoSettings()
        self._bento_slots: List[BentoSlot] = []
        self._selected_bento_idx: Optional[int] = 0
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
        self._build_summary_page()
        self._build_bento_page()
        self.wrapped_page = WrappedSidebarPage()
        self._stack.addWidget(self.wrapped_page)
        self.retranslate_ui()

    def _build_grid_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 18, 14)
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

        self._grid_bg_widget = BackgroundControlWidget(
            self._grid_settings.bg_mode,
            self._grid_settings.background_color,
            self._grid_settings.bg_blur,
            self._grid_settings.bg_dim,
        )
        self._grid_bg_widget.changed.connect(self._on_grid_bg_changed)
        lay.addWidget(self._grid_bg_widget)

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
        lay.setContentsMargins(14, 14, 18, 14)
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

        lay.addWidget(make_divider())

        self._mosaic_bg_widget = BackgroundControlWidget(
            self._mosaic_settings.bg_mode,
            self._mosaic_settings.background_color,
            self._mosaic_settings.bg_blur,
            self._mosaic_settings.bg_dim,
        )
        self._mosaic_bg_widget.changed.connect(self._on_mosaic_bg_changed)
        lay.addWidget(self._mosaic_bg_widget)

        lay.addWidget(make_divider())

        self._mosaic_carousel = CarouselSplitWidget(self._mosaic_settings.carousel_splits)
        self._mosaic_carousel.splits_changed.connect(self._on_mosaic_splits_changed)
        self._mosaic_carousel.ig_ratio_requested.connect(self._apply_mosaic_ig_ratio)
        lay.addWidget(self._mosaic_carousel)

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

    def _build_summary_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 18, 14)
        lay.setSpacing(10)

        self._sum_sec_lbl = QLabel()
        self._sum_sec_lbl.setProperty("role", "section")
        lay.addWidget(self._sum_sec_lbl)

        self._sum_size_widget = CanvasSizeWidget(
            self._summary_settings.aspect_preset,
            self._summary_settings.orientation,
            self._summary_settings.custom_width,
            self._summary_settings.custom_height,
        )
        self._sum_size_widget.changed.connect(self._on_summary_size_changed)
        lay.addWidget(self._sum_size_widget)

        lay.addWidget(make_divider())

        # Header title controls
        self._sum_show_title_chk = QCheckBox()
        self._sum_show_title_chk.setChecked(self._summary_settings.show_title)
        self._sum_show_title_chk.toggled.connect(lambda _: self._emit_summary_settings())
        lay.addWidget(self._sum_show_title_chk)

        self._sum_title_input = QLineEdit(self._summary_settings.title_text)
        self._sum_title_input.textChanged.connect(lambda _: self._emit_summary_settings())
        lay.addWidget(self._sum_title_input)

        self._sum_title_font_lbl = QLabel()
        self._sum_title_font_lbl.setStyleSheet("color: #a3a3a3; font-size: 11px;")
        lay.addWidget(self._sum_title_font_lbl)

        self._sum_title_font = QFontComboBox()
        self._sum_title_font.setCurrentFont(QFont(self._summary_settings.title_font_family))
        self._sum_title_font.currentFontChanged.connect(lambda _: self._emit_summary_settings())
        lay.addWidget(self._sum_title_font)

        self._sum_title_size_slider = SliderRow(
            tr("summary_title_size"), 40, 160, 92, step=2, unit="px", default_val=92
        )
        self._sum_title_size_slider.value_changed.connect(lambda _: self._emit_summary_settings())
        lay.addWidget(self._sum_title_size_slider)

        lay.addWidget(make_divider())

        # Slot count (6 / 9 / 12) & Columns (2 / 3 / 4)
        sc_row = QHBoxLayout()
        self._sum_slots_lbl = QLabel()
        self._sum_slots_lbl.setStyleSheet("color: #a3a3a3;")
        sc_row.addWidget(self._sum_slots_lbl)
        self._sum_count_group = QButtonGroup(self)
        self._sum_count_group.setExclusive(True)
        self._sum_count_btns: Dict[int, QPushButton] = {}
        for cnt in (6, 9, 12):
            b = QPushButton(str(cnt))
            b.setCheckable(True)
            b.setChecked(cnt == 12)
            b.setStyleSheet("padding: 3px 8px; font-size: 11px;")
            self._sum_count_group.addButton(b, cnt)
            self._sum_count_btns[cnt] = b
            sc_row.addWidget(b)
        self._sum_count_group.idClicked.connect(self._on_summary_count_clicked)
        lay.addLayout(sc_row)

        col_row = QHBoxLayout()
        self._sum_cols_lbl = QLabel()
        self._sum_cols_lbl.setStyleSheet("color: #a3a3a3;")
        col_row.addWidget(self._sum_cols_lbl)
        self._sum_col_group = QButtonGroup(self)
        self._sum_col_group.setExclusive(True)
        self._sum_col_btns: Dict[int, QPushButton] = {}
        for c in (2, 3, 4):
            b = QPushButton(str(c))
            b.setCheckable(True)
            b.setChecked(c == 3)
            b.setStyleSheet("padding: 3px 8px; font-size: 11px;")
            self._sum_col_group.addButton(b, c)
            self._sum_col_btns[c] = b
            col_row.addWidget(b)
        self._sum_col_group.idClicked.connect(self._on_summary_cols_clicked)
        lay.addLayout(col_row)

        self._sum_num_font_lbl = QLabel()
        self._sum_num_font_lbl.setStyleSheet("color: #a3a3a3; font-size: 11px;")
        lay.addWidget(self._sum_num_font_lbl)

        self._sum_num_font = QFontComboBox()
        self._sum_num_font.setCurrentFont(QFont(self._summary_settings.number_font_family))
        self._sum_num_font.currentFontChanged.connect(lambda _: self._emit_summary_settings())
        lay.addWidget(self._sum_num_font)

        self._sum_shade_slider = SliderRow(
            tr("summary_num_shade"), 0, 80, 38, step=1, unit="%", default_val=38
        )
        self._sum_shade_slider.value_changed.connect(lambda _: self._emit_summary_settings())
        lay.addWidget(self._sum_shade_slider)

        self._sum_gap_slider = SliderRow(
            tr("summary_gap"), 6, 80, 28, step=1, unit="px", default_val=28
        )
        self._sum_gap_slider.value_changed.connect(lambda _: self._emit_summary_settings())
        lay.addWidget(self._sum_gap_slider)

        lay.addWidget(make_divider())

        self._sum_bg_widget = BackgroundControlWidget(
            self._summary_settings.bg_mode,
            self._summary_settings.background_color,
            self._summary_settings.bg_blur,
            self._summary_settings.bg_dim,
        )
        self._sum_bg_widget.changed.connect(self._on_summary_bg_changed)
        lay.addWidget(self._sum_bg_widget)

        lay.addWidget(make_divider())

        self._sum_carousel = CarouselSplitWidget(self._summary_settings.carousel_splits)
        self._sum_carousel.splits_changed.connect(self._on_summary_splits_changed)
        self._sum_carousel.ig_ratio_requested.connect(self._apply_summary_ig_ratio)
        lay.addWidget(self._sum_carousel)

        lay.addWidget(make_divider())

        # Slot list 01..12
        sl_hdr = QHBoxLayout()
        self._sum_list_title = QLabel()
        self._sum_list_title.setProperty("role", "section")
        self._sum_batch_btn = QPushButton()
        self._sum_batch_btn.clicked.connect(self.summary_batch_upload_requested.emit)
        sl_hdr.addWidget(self._sum_list_title)
        sl_hdr.addStretch()
        sl_hdr.addWidget(self._sum_batch_btn)
        lay.addLayout(sl_hdr)

        self._sum_list = QListWidget()
        self._sum_list.setMinimumHeight(190)
        lay.addWidget(self._sum_list, 1)

        self._stack.addWidget(page)

    def _build_bento_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 18, 14)
        lay.setSpacing(10)

        self._bento_sec_lbl = QLabel()
        self._bento_sec_lbl.setProperty("role", "section")
        lay.addWidget(self._bento_sec_lbl)

        self._bento_size_widget = CanvasSizeWidget(
            self._bento_settings.aspect_preset,
            self._bento_settings.orientation,
            self._bento_settings.custom_width,
            self._bento_settings.custom_height,
        )
        self._bento_size_widget.changed.connect(self._on_bento_size_changed)
        lay.addWidget(self._bento_size_widget)

        lay.addWidget(make_divider())

        # Style toggle: Equal Grid vs Dynamic Bento
        style_row = QHBoxLayout()
        style_row.setSpacing(5)
        self._bento_equal_btn = QPushButton()
        self._bento_equal_btn.setCheckable(True)
        self._bento_bento_btn = QPushButton()
        self._bento_bento_btn.setCheckable(True)
        self._bento_style_group = QButtonGroup(self)
        self._bento_style_group.setExclusive(True)
        self._bento_style_group.addButton(self._bento_equal_btn, 0)
        self._bento_style_group.addButton(self._bento_bento_btn, 1)
        self._bento_style_group.idClicked.connect(self._on_bento_style_clicked)
        style_row.addWidget(self._bento_equal_btn)
        style_row.addWidget(self._bento_bento_btn)
        lay.addLayout(style_row)

        # Equal Grid controls (Rows & Cols)
        self._bento_equal_box = QWidget()
        eb_lay = QVBoxLayout(self._bento_equal_box)
        eb_lay.setContentsMargins(0, 0, 0, 0)
        eb_lay.setSpacing(8)
        self._bento_rows_slider = SliderRow(
            tr("bento_rows"), 1, 20, 2, step=1, unit="", default_val=2
        )
        self._bento_rows_slider.value_changed.connect(lambda _: self._emit_bento_settings())
        eb_lay.addWidget(self._bento_rows_slider)
        self._bento_cols_slider = SliderRow(
            tr("bento_cols"), 1, 25, 3, step=1, unit="", default_val=3
        )
        self._bento_cols_slider.value_changed.connect(lambda _: self._emit_bento_settings())
        eb_lay.addWidget(self._bento_cols_slider)
        lay.addWidget(self._bento_equal_box)

        # Dynamic Bento controls (Tile count up to 500 & Shuffle)
        self._bento_dyn_box = QWidget()
        db_lay = QVBoxLayout(self._bento_dyn_box)
        db_lay.setContentsMargins(0, 0, 0, 0)
        db_lay.setSpacing(8)
        self._bento_count_slider = SliderRow(
            tr("bento_count"), 3, 500, 6, step=1, unit="", default_val=6
        )
        self._bento_count_slider.value_changed.connect(lambda _: self._emit_bento_settings())
        db_lay.addWidget(self._bento_count_slider)
        self._bento_shuffle_btn = QPushButton()
        self._bento_shuffle_btn.setProperty("role", "primary")
        self._bento_shuffle_btn.clicked.connect(self.bento_shuffle_requested.emit)
        db_lay.addWidget(self._bento_shuffle_btn)
        lay.addWidget(self._bento_dyn_box)

        self._bento_gap_slider = SliderRow(
            tr("bento_gap"), 0, 60, 18, step=1, unit="px", default_val=18
        )
        self._bento_gap_slider.value_changed.connect(lambda _: self._emit_bento_settings())
        lay.addWidget(self._bento_gap_slider)

        self._bento_pad_slider = SliderRow(
            tr("bento_padding"), 0, 80, 24, step=1, unit="px", default_val=24
        )
        self._bento_pad_slider.value_changed.connect(lambda _: self._emit_bento_settings())
        lay.addWidget(self._bento_pad_slider)

        self._bento_rad_slider = SliderRow(
            tr("bento_radius"), 0, 40, 12, step=1, unit="px", default_val=12
        )
        self._bento_rad_slider.value_changed.connect(lambda _: self._emit_bento_settings())
        lay.addWidget(self._bento_rad_slider)

        lay.addWidget(make_divider())

        self._bento_bg_widget = BackgroundControlWidget(
            self._bento_settings.bg_mode,
            self._bento_settings.background_color,
            self._bento_settings.bg_blur,
            self._bento_settings.bg_dim,
        )
        self._bento_bg_widget.changed.connect(self._on_bento_bg_changed)
        lay.addWidget(self._bento_bg_widget)

        lay.addWidget(make_divider())

        self._bento_carousel = CarouselSplitWidget(self._bento_settings.carousel_splits)
        self._bento_carousel.splits_changed.connect(self._on_bento_splits_changed)
        self._bento_carousel.ig_ratio_requested.connect(self._apply_bento_ig_ratio)
        lay.addWidget(self._bento_carousel)

        lay.addWidget(make_divider())

        # Tile list
        bl_hdr = QHBoxLayout()
        self._bento_list_title = QLabel()
        self._bento_list_title.setProperty("role", "section")
        self._bento_batch_btn = QPushButton()
        self._bento_batch_btn.clicked.connect(self.bento_batch_upload_requested.emit)
        bl_hdr.addWidget(self._bento_list_title)
        bl_hdr.addStretch()
        bl_hdr.addWidget(self._bento_batch_btn)
        lay.addLayout(bl_hdr)

        self._bento_list = QListWidget()
        self._bento_list.setMinimumHeight(180)
        lay.addWidget(self._bento_list, 1)

        self._stack.addWidget(page)

    def retranslate_ui(self) -> None:
        # Grid page
        self._grid_sec_lbl.setText(tr("grid_section"))
        self._grid_size_widget.retranslate_ui()
        self._strip_count_slider.set_label(tr("strip_count"), tr("strip_unit"))
        self._angle_slider.set_label(tr("cut_angle"))
        self._border_slider.set_label(tr("border_width"))
        self._bc_lbl.setText(tr("border_color"))
        self._grid_bg_widget.retranslate_ui()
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
        self._mosaic_bg_widget.retranslate_ui()
        self._mosaic_carousel.retranslate_ui()
        self._labels_sec_lbl.setText(tr("mosaic_labels_section"))
        self._show_labels_chk.setText(tr("mosaic_show_labels"))
        self._label_size_slider.set_label(tr("mosaic_label_size"))
        self._label_opacity_slider.set_label(tr("mosaic_label_opacity"))
        self._mosaic_add_btn.setText(tr("mosaic_add_btn"))
        self._mosaic_add_btn.setToolTip(tr("mosaic_add_tip"))

        # Summary page
        self._sum_sec_lbl.setText(tr("summary_section"))
        self._sum_size_widget.retranslate_ui()
        self._sum_show_title_chk.setText(tr("summary_show_title"))
        self._sum_title_input.setPlaceholderText(tr("summary_title_placeholder"))
        self._sum_title_font_lbl.setText(tr("summary_title_font"))
        self._sum_title_size_slider.set_label(tr("summary_title_size"))
        self._sum_slots_lbl.setText(tr("summary_slots_count"))
        self._sum_cols_lbl.setText(tr("summary_cols"))
        self._sum_num_font_lbl.setText(tr("summary_num_font"))
        self._sum_shade_slider.set_label(tr("summary_num_shade"))
        self._sum_gap_slider.set_label(tr("summary_gap"))
        self._sum_bg_widget.retranslate_ui()
        self._sum_carousel.retranslate_ui()
        self._sum_batch_btn.setText(tr("batch_add_btn"))

        # Bento page
        self._bento_sec_lbl.setText(tr("bento_section"))
        self._bento_size_widget.retranslate_ui()
        self._bento_equal_btn.setText(tr("bento_style_equal"))
        self._bento_bento_btn.setText(tr("bento_style_bento"))
        self._bento_rows_slider.set_label(tr("bento_rows"))
        self._bento_cols_slider.set_label(tr("bento_cols"))
        self._bento_count_slider.set_label(tr("bento_count"))
        self._bento_shuffle_btn.setText(tr("bento_shuffle"))
        self._bento_gap_slider.set_label(tr("bento_gap"))
        self._bento_pad_slider.set_label(tr("bento_padding"))
        self._bento_rad_slider.set_label(tr("bento_radius"))
        self._bento_bg_widget.retranslate_ui()
        self._bento_carousel.retranslate_ui()
        self._bento_batch_btn.setText(tr("batch_add_btn"))
        self.wrapped_page.retranslate_ui()

        self.set_grid_state(
            self._grid_settings, self._strips, self._pixmaps, self._selected_strip_idx
        )
        self.set_mosaic_state(
            self._mosaic_settings, self._mosaic_items, self._pixmaps, self._selected_mosaic_idx
        )
        self.set_summary_state(
            self._summary_settings, self._summary_slots, self._pixmaps, self._selected_summary_idx
        )
        self.set_bento_state(
            self._bento_settings, self._bento_slots, self._pixmaps, self._selected_bento_idx
        )

    def set_mode(self, mode: str) -> None:
        idx = {"grid": 0, "mosaic": 1, "summary": 2, "bento": 3, "wrapped": 4}.get(mode, 0)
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
            bg_mode=settings.bg_mode,
            bg_blur=settings.bg_blur,
            bg_dim=settings.bg_dim,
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
        self._grid_bg_widget.set_state(
            settings.bg_mode, settings.background_color, settings.bg_blur, settings.bg_dim
        )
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
            bg_mode=settings.bg_mode,
            bg_blur=settings.bg_blur,
            bg_dim=settings.bg_dim,
            carousel_splits=settings.carousel_splits,
            layout_style=settings.layout_style,
            hero_item_id=settings.hero_item_id,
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
        self._mosaic_bg_widget.set_state(
            settings.bg_mode, settings.background_color, settings.bg_blur, settings.bg_dim
        )
        self._mosaic_carousel.set_splits(settings.carousel_splits)
        self._show_labels_chk.setChecked(settings.show_labels)
        self._label_font_combo.setCurrentFont(QFont(settings.label_font_family))
        self._label_size_slider.set_value(settings.label_font_size, emit=False)
        self._label_opacity_slider.set_value(settings.label_opacity, emit=False)

        self._mosaic_list_title.setText(tr("mosaic_items_title", n=len(items)))

        # Resolve active hero item_id (defaults to first item when unset)
        active_hero_id = settings.hero_item_id
        if items and not any(it.item_id == active_hero_id for it in items):
            active_hero_id = items[0].item_id

        # Skip destroying & recreating QListWidget rows/thumbnails if list content didn't change!
        list_sig = (
            tuple((it.item_id, it.label.strip() or it.image.name) for it in items),
            active_hero_id,
            selected_index,
        )
        if list_sig == self._last_mosaic_list_sig:
            self._syncing = False
            return
        self._last_mosaic_list_sig = list_sig

        self._mosaic_list.clear()

        for i, mitem in enumerate(items):
            li = QListWidgetItem()
            row = QWidget()
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(4, 3, 4, 3)
            r_lay.setSpacing(5)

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

            is_hero = mitem.item_id == active_hero_id
            hero_btn = QPushButton("★")
            hero_btn.setProperty("role", "icon")
            hero_btn.setFixedSize(22, 22)
            hero_btn.setToolTip(tr("mosaic_hero_tip"))
            if is_hero:
                hero_btn.setStyleSheet(
                    "background-color: #3d3012; color: #fbbf24; "
                    "border: 1px solid #b45309; border-radius: 5px; padding: 0px;"
                )
            hero_btn.clicked.connect(
                lambda checked=False, idx=i: self.mosaic_item_hero_requested.emit(idx)
            )
            r_lay.addWidget(hero_btn)

            lasso_btn = QPushButton("✂")
            lasso_btn.setProperty("role", "icon")
            lasso_btn.setFixedSize(24, 22)
            lasso_btn.setToolTip(tr("mosaic_open_lasso"))
            lasso_btn.clicked.connect(
                lambda checked=False, idx=i: self.mosaic_item_lasso_requested.emit(idx)
            )
            r_lay.addWidget(lasso_btn)

            del_btn = QPushButton("✕")
            del_btn.setProperty("role", "icon-danger")
            del_btn.setFixedSize(20, 22)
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

    def set_summary_state(
        self,
        settings: SummarySettings,
        slots: List[SummarySlot],
        pixmaps: Dict[str, QPixmap],
        selected_index: Optional[int],
    ) -> None:
        self._syncing = True
        self._summary_settings = SummarySettings(
            aspect_preset=settings.aspect_preset,
            orientation=settings.orientation,
            custom_width=settings.custom_width,
            custom_height=settings.custom_height,
            slot_count=settings.slot_count,
            columns=settings.columns,
            show_title=settings.show_title,
            title_text=settings.title_text,
            title_font_family=settings.title_font_family,
            title_size=settings.title_size,
            title_color=settings.title_color,
            number_font_family=settings.number_font_family,
            number_shade=settings.number_shade,
            cell_gap=settings.cell_gap,
            background_color=settings.background_color,
            bg_mode=settings.bg_mode,
            bg_blur=settings.bg_blur,
            bg_dim=settings.bg_dim,
            carousel_splits=settings.carousel_splits,
        )
        self._summary_slots = slots
        self._pixmaps = pixmaps
        self._selected_summary_idx = selected_index

        self._sum_size_widget.set_state(
            settings.aspect_preset,
            settings.orientation,
            settings.custom_width,
            settings.custom_height,
        )
        self._sum_show_title_chk.setChecked(settings.show_title)
        if self._sum_title_input.text() != settings.title_text:
            self._sum_title_input.setText(settings.title_text)
        self._sum_title_font.setCurrentFont(QFont(settings.title_font_family))
        self._sum_title_size_slider.set_value(settings.title_size, emit=False)

        self._sum_count_group.blockSignals(True)
        if settings.slot_count in self._sum_count_btns:
            self._sum_count_btns[settings.slot_count].setChecked(True)
        self._sum_count_group.blockSignals(False)

        self._sum_col_group.blockSignals(True)
        if settings.columns in self._sum_col_btns:
            self._sum_col_btns[settings.columns].setChecked(True)
        self._sum_col_group.blockSignals(False)

        self._sum_num_font.setCurrentFont(QFont(settings.number_font_family))
        self._sum_shade_slider.set_value(settings.number_shade, emit=False)
        self._sum_gap_slider.set_value(settings.cell_gap, emit=False)
        self._sum_bg_widget.set_state(
            settings.bg_mode, settings.background_color, settings.bg_blur, settings.bg_dim
        )
        self._sum_carousel.set_splits(settings.carousel_splits)

        visible = slots[: settings.slot_count]
        filled = sum(1 for s in visible if s.image is not None)
        self._sum_list_title.setText(tr("summary_slots_title", filled=filled, total=len(visible)))

        self._sum_list.clear()
        for i, slot in enumerate(visible):
            item = QListWidgetItem()
            row = QWidget()
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(4, 3, 4, 3)
            r_lay.setSpacing(5)

            thumb = QLabel()
            thumb.setFixedSize(30, 30)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setStyleSheet(
                "background-color: #1c1c1c; border: 1px solid #303030; "
                "border-radius: 4px; color: #9a9a9a; font-size: 10px; font-weight: 700;"
            )
            if slot.image and slot.image.file_path in pixmaps:
                thumb.setPixmap(
                    pixmaps[slot.image.file_path].scaled(
                        30,
                        30,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                thumb.setText(slot.number_text)
            r_lay.addWidget(thumb)

            label_txt = f"{slot.number_text} · {slot.image.name}" if slot.image else f"{slot.number_text}"
            sel_btn = QPushButton(label_txt)
            sel_btn.setProperty("role", "ghost")
            sel_btn.setStyleSheet("text-align: left; padding: 2px 4px; font-size: 11px;")
            sel_btn.clicked.connect(lambda checked=False, idx=i: self.summary_slot_selected.emit(idx))
            r_lay.addWidget(sel_btn, 1)

            add_btn = QPushButton("+")
            add_btn.setProperty("role", "icon")
            add_btn.setFixedSize(22, 22)
            add_btn.clicked.connect(
                lambda checked=False, idx=i: self.summary_slot_upload_requested.emit(idx)
            )
            r_lay.addWidget(add_btn)

            flip_btn = QPushButton("⇄")
            flip_btn.setProperty("role", "icon")
            flip_btn.setFixedSize(20, 22)
            flip_btn.setToolTip(tr("summary_flip_side"))
            flip_btn.clicked.connect(lambda checked=False, idx=i: self.summary_slot_flipped.emit(idx))
            r_lay.addWidget(flip_btn)

            up_btn = QPushButton("↑")
            up_btn.setProperty("role", "icon")
            up_btn.setFixedSize(19, 22)
            up_btn.setEnabled(i > 0)
            up_btn.setToolTip(tr("strip_up_tip"))
            up_btn.clicked.connect(
                lambda checked=False, idx=i: self.summary_slots_swapped.emit(idx, idx - 1)
            )
            r_lay.addWidget(up_btn)

            dn_btn = QPushButton("↓")
            dn_btn.setProperty("role", "icon")
            dn_btn.setFixedSize(19, 22)
            dn_btn.setEnabled(i < len(visible) - 1)
            dn_btn.setToolTip(tr("strip_down_tip"))
            dn_btn.clicked.connect(
                lambda checked=False, idx=i: self.summary_slots_swapped.emit(idx, idx + 1)
            )
            r_lay.addWidget(dn_btn)

            if slot.image is not None:
                clr_btn = QPushButton("✕")
                clr_btn.setProperty("role", "icon-danger")
                clr_btn.setFixedSize(20, 22)
                clr_btn.clicked.connect(
                    lambda checked=False, idx=i: self.summary_slot_cleared.emit(idx)
                )
                r_lay.addWidget(clr_btn)

            item.setSizeHint(row.sizeHint())
            self._sum_list.addItem(item)
            self._sum_list.setItemWidget(item, row)
            if selected_index == i:
                item.setSelected(True)

        self._syncing = False

    def _on_summary_size_changed(self, preset_id: str, orientation: str, cw: int, ch: int) -> None:
        self._summary_settings.aspect_preset = preset_id
        self._summary_settings.orientation = orientation
        self._summary_settings.custom_width = cw
        self._summary_settings.custom_height = ch
        self._emit_summary_settings()

    def _on_summary_count_clicked(self, cnt: int) -> None:
        self._summary_settings.slot_count = cnt
        self._emit_summary_settings()

    def _on_summary_cols_clicked(self, cols: int) -> None:
        self._summary_settings.columns = cols
        self._emit_summary_settings()

    def _on_summary_bg_changed(self, bg_mode: str, bg_color: str, bg_blur: int, bg_dim: int) -> None:
        self._summary_settings.bg_mode = bg_mode
        self._summary_settings.background_color = bg_color
        self._summary_settings.bg_blur = bg_blur
        self._summary_settings.bg_dim = bg_dim
        self._emit_summary_settings()

    def _on_summary_splits_changed(self, n: int) -> None:
        self._summary_settings.carousel_splits = n
        self._emit_summary_settings()

    def _apply_summary_ig_ratio(self, slide_w_ratio: int, slide_h_ratio: int) -> None:
        n = max(2, self._summary_settings.carousel_splits)
        total_w = 1080 * n
        total_h = round(1080 * (slide_h_ratio / float(slide_w_ratio)))
        self._summary_settings.aspect_preset = "custom"
        self._summary_settings.orientation = "landscape"
        self._summary_settings.custom_width = total_w
        self._summary_settings.custom_height = total_h
        self._sum_size_widget.set_state("custom", "landscape", total_w, total_h)
        self._emit_summary_settings()

    def _emit_summary_settings(self) -> None:
        if self._syncing:
            return
        ss = SummarySettings(
            aspect_preset=self._summary_settings.aspect_preset,
            orientation=self._summary_settings.orientation,
            custom_width=self._summary_settings.custom_width,
            custom_height=self._summary_settings.custom_height,
            slot_count=self._summary_settings.slot_count,
            columns=self._summary_settings.columns,
            show_title=self._sum_show_title_chk.isChecked(),
            title_text=self._sum_title_input.text(),
            title_font_family=self._sum_title_font.currentFont().family(),
            title_size=round(self._sum_title_size_slider.value()),
            title_color=self._summary_settings.title_color,
            number_font_family=self._sum_num_font.currentFont().family(),
            number_shade=round(self._sum_shade_slider.value()),
            cell_gap=round(self._sum_gap_slider.value()),
            background_color=self._summary_settings.background_color,
            bg_mode=self._summary_settings.bg_mode,
            bg_blur=self._summary_settings.bg_blur,
            bg_dim=self._summary_settings.bg_dim,
            carousel_splits=self._summary_settings.carousel_splits,
        )
        self._summary_settings = ss
        self.summary_settings_changed.emit(ss)

    def set_bento_state(
        self,
        settings: BentoSettings,
        slots: List[BentoSlot],
        pixmaps: Dict[str, QPixmap],
        selected_index: Optional[int],
    ) -> None:
        self._syncing = True
        self._bento_settings = BentoSettings(
            aspect_preset=settings.aspect_preset,
            orientation=settings.orientation,
            custom_width=settings.custom_width,
            custom_height=settings.custom_height,
            style=settings.style,
            rows=settings.rows,
            cols=settings.cols,
            bento_count=settings.bento_count,
            bento_seed=settings.bento_seed,
            gap=settings.gap,
            outer_padding=settings.outer_padding,
            corner_radius=settings.corner_radius,
            background_color=settings.background_color,
            bg_mode=settings.bg_mode,
            bg_blur=settings.bg_blur,
            bg_dim=settings.bg_dim,
            carousel_splits=settings.carousel_splits,
        )
        self._bento_slots = slots
        self._pixmaps = pixmaps
        self._selected_bento_idx = selected_index

        self._bento_size_widget.set_state(
            settings.aspect_preset,
            settings.orientation,
            settings.custom_width,
            settings.custom_height,
        )
        is_bento = settings.style == "bento"
        self._bento_style_group.blockSignals(True)
        self._bento_bento_btn.setChecked(is_bento)
        self._bento_equal_btn.setChecked(not is_bento)
        self._bento_style_group.blockSignals(False)
        self._bento_equal_box.setVisible(not is_bento)
        self._bento_dyn_box.setVisible(is_bento)

        self._bento_rows_slider.set_value(settings.rows, emit=False)
        self._bento_cols_slider.set_value(settings.cols, emit=False)
        self._bento_count_slider.set_value(settings.bento_count, emit=False)
        self._bento_gap_slider.set_value(settings.gap, emit=False)
        self._bento_pad_slider.set_value(settings.outer_padding, emit=False)
        self._bento_rad_slider.set_value(settings.corner_radius, emit=False)
        self._bento_bg_widget.set_state(
            settings.bg_mode, settings.background_color, settings.bg_blur, settings.bg_dim
        )
        self._bento_carousel.set_splits(settings.carousel_splits)

        active_n = active_bento_slot_count(settings)
        ensure_bento_slots(slots, active_n)
        visible = slots[:active_n]
        filled = sum(1 for s in visible if s.image is not None)
        self._bento_list_title.setText(tr("bento_slots_title", filled=filled, total=len(visible)))

        self._bento_list.clear()
        # Cap sidebar row widgets at 60 so 500-tile Bento walls remain 60fps instant!
        for i, slot in enumerate(visible[:60]):
            item = QListWidgetItem()
            row = QWidget()
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(4, 3, 4, 3)
            r_lay.setSpacing(5)

            thumb = QLabel()
            thumb.setFixedSize(30, 30)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setStyleSheet(
                "background-color: #1c1c1c; border: 1px solid #303030; "
                "border-radius: 4px; color: #9a9a9a; font-size: 10px; font-weight: 700;"
            )
            if slot.image and slot.image.file_path in pixmaps:
                thumb.setPixmap(
                    pixmaps[slot.image.file_path].scaled(
                        30,
                        30,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                thumb.setText(f"#{i + 1}")
            r_lay.addWidget(thumb)

            label_txt = f"#{i + 1} · {slot.image.name}" if slot.image else f"#{i + 1}"
            sel_btn = QPushButton(label_txt)
            sel_btn.setProperty("role", "ghost")
            sel_btn.setStyleSheet("text-align: left; padding: 2px 4px; font-size: 11px;")
            sel_btn.clicked.connect(lambda checked=False, idx=i: self.bento_slot_selected.emit(idx))
            r_lay.addWidget(sel_btn, 1)

            add_btn = QPushButton("+")
            add_btn.setProperty("role", "icon")
            add_btn.setFixedSize(22, 22)
            add_btn.clicked.connect(
                lambda checked=False, idx=i: self.bento_slot_upload_requested.emit(idx)
            )
            r_lay.addWidget(add_btn)

            up_btn = QPushButton("↑")
            up_btn.setProperty("role", "icon")
            up_btn.setFixedSize(20, 22)
            up_btn.setEnabled(i > 0)
            up_btn.clicked.connect(
                lambda checked=False, idx=i: self.bento_slots_swapped.emit(idx, idx - 1)
            )
            r_lay.addWidget(up_btn)

            dn_btn = QPushButton("↓")
            dn_btn.setProperty("role", "icon")
            dn_btn.setFixedSize(20, 22)
            dn_btn.setEnabled(i < len(visible) - 1)
            dn_btn.clicked.connect(
                lambda checked=False, idx=i: self.bento_slots_swapped.emit(idx, idx + 1)
            )
            r_lay.addWidget(dn_btn)

            if slot.image is not None:
                clr_btn = QPushButton("✕")
                clr_btn.setProperty("role", "icon-danger")
                clr_btn.setFixedSize(20, 22)
                clr_btn.clicked.connect(
                    lambda checked=False, idx=i: self.bento_slot_cleared.emit(idx)
                )
                r_lay.addWidget(clr_btn)

            item.setSizeHint(row.sizeHint())
            self._bento_list.addItem(item)
            self._bento_list.setItemWidget(item, row)
            if selected_index == i:
                item.setSelected(True)

        self._syncing = False

    def _on_bento_size_changed(self, preset_id: str, orientation: str, cw: int, ch: int) -> None:
        self._bento_settings.aspect_preset = preset_id
        self._bento_settings.orientation = orientation
        self._bento_settings.custom_width = cw
        self._bento_settings.custom_height = ch
        self._emit_bento_settings()

    def _on_bento_style_clicked(self, idx: int) -> None:
        self._bento_settings.style = "bento" if idx == 1 else "equal"
        self._bento_equal_box.setVisible(idx == 0)
        self._bento_dyn_box.setVisible(idx == 1)
        self._emit_bento_settings()

    def _on_bento_bg_changed(self, bg_mode: str, bg_color: str, bg_blur: int, bg_dim: int) -> None:
        self._bento_settings.bg_mode = bg_mode
        self._bento_settings.background_color = bg_color
        self._bento_settings.bg_blur = bg_blur
        self._bento_settings.bg_dim = bg_dim
        self._emit_bento_settings()

    def _on_bento_splits_changed(self, n: int) -> None:
        self._bento_settings.carousel_splits = n
        self._emit_bento_settings()

    def _apply_bento_ig_ratio(self, slide_w_ratio: int, slide_h_ratio: int) -> None:
        n = max(2, self._bento_settings.carousel_splits)
        total_w = 1080 * n
        total_h = round(1080 * (slide_h_ratio / float(slide_w_ratio)))
        self._bento_settings.aspect_preset = "custom"
        self._bento_settings.orientation = "landscape"
        self._bento_settings.custom_width = total_w
        self._bento_settings.custom_height = total_h
        self._bento_size_widget.set_state("custom", "landscape", total_w, total_h)
        self._emit_bento_settings()

    def _emit_bento_settings(self) -> None:
        if self._syncing:
            return
        bs = BentoSettings(
            aspect_preset=self._bento_settings.aspect_preset,
            orientation=self._bento_settings.orientation,
            custom_width=self._bento_settings.custom_width,
            custom_height=self._bento_settings.custom_height,
            style=self._bento_settings.style,
            rows=round(self._bento_rows_slider.value()),
            cols=round(self._bento_cols_slider.value()),
            bento_count=round(self._bento_count_slider.value()),
            bento_seed=self._bento_settings.bento_seed,
            gap=round(self._bento_gap_slider.value()),
            outer_padding=round(self._bento_pad_slider.value()),
            corner_radius=round(self._bento_rad_slider.value()),
            background_color=self._bento_settings.background_color,
            bg_mode=self._bento_settings.bg_mode,
            bg_blur=self._bento_settings.bg_blur,
            bg_dim=self._bento_settings.bg_dim,
            carousel_splits=self._bento_settings.carousel_splits,
        )
        self._bento_settings = bs
        self.bento_settings_changed.emit(bs)

    def _on_grid_bg_changed(self, bg_mode: str, bg_color: str, bg_blur: int, bg_dim: int) -> None:
        self._grid_settings.bg_mode = bg_mode
        self._grid_settings.background_color = bg_color
        self._grid_settings.bg_blur = bg_blur
        self._grid_settings.bg_dim = bg_dim
        self._emit_grid_settings()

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
            bg_mode=self._grid_settings.bg_mode,
            bg_blur=self._grid_settings.bg_blur,
            bg_dim=self._grid_settings.bg_dim,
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

    def _on_mosaic_bg_changed(self, bg_mode: str, bg_color: str, bg_blur: int, bg_dim: int) -> None:
        self._mosaic_settings.bg_mode = bg_mode
        self._mosaic_settings.background_color = bg_color
        self._mosaic_settings.bg_blur = bg_blur
        self._mosaic_settings.bg_dim = bg_dim
        self._emit_mosaic_settings()

    def _on_mosaic_splits_changed(self, n: int) -> None:
        self._mosaic_settings.carousel_splits = n
        self._emit_mosaic_settings()

    def _apply_mosaic_ig_ratio(self, slide_w_ratio: int, slide_h_ratio: int) -> None:
        n = max(2, self._mosaic_settings.carousel_splits)
        total_w = 1080 * n
        total_h = round(1080 * (slide_h_ratio / float(slide_w_ratio)))
        self._mosaic_settings.aspect_preset = "custom"
        self._mosaic_settings.orientation = "landscape"
        self._mosaic_settings.custom_width = total_w
        self._mosaic_settings.custom_height = total_h
        self._mosaic_size_widget.set_state("custom", "landscape", total_w, total_h)
        self._emit_mosaic_settings()

    def _emit_mosaic_settings(self) -> None:
        if self._syncing:
            return
        ms = MosaicSettings(
            aspect_preset=self._mosaic_settings.aspect_preset,
            orientation=self._mosaic_settings.orientation,
            custom_width=self._mosaic_settings.custom_width,
            custom_height=self._mosaic_settings.custom_height,
            background_color=self._mosaic_settings.background_color,
            bg_mode=self._mosaic_settings.bg_mode,
            bg_blur=self._mosaic_settings.bg_blur,
            bg_dim=self._mosaic_settings.bg_dim,
            carousel_splits=self._mosaic_settings.carousel_splits,
            layout_style=self._mosaic_settings.layout_style,
            hero_item_id=self._mosaic_settings.hero_item_id,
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
