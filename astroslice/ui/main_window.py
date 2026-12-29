from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image
from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..adjustments import ColorAdjustments, apply_adjustments_pil, apply_adjustments_qimage
from ..bento_renderer import (
    active_bento_slot_count,
    create_default_bento_slots,
    ensure_bento_slots,
)
from ..geometry import clamp, get_mosaic_logical_dimensions
from ..i18n import SUPPORTED_LANGUAGES, get_language, get_language_badge, set_language, tr
from ..image_utils import load_image_with_preview, load_logo_pixmap, load_original_pil
from ..models import (
    BentoSettings,
    BentoSlot,
    GridSettings,
    MosaicItem,
    MosaicSettings,
    StripItem,
    SummarySettings,
    SummarySlot,
    WatermarkConfig,
    WatermarkPreset,
)
from ..mosaic_expand import (
    ExpansionProposal,
    apply_manual_lasso_expand,
    compute_expansion_proposal,
)
from ..mosaic_layout import apply_auto_layout
from ..mosaic_renderer import build_masked_cutout_qimage
from ..paths import resource_path
from ..storage import (
    load_app_config,
    load_mosaic_session,
    save_app_config,
    save_mosaic_session,
)
from ..summary_renderer import create_default_summary_slots
from ..theme import get_canvas_bg_hex, get_theme_stylesheet, normalize_theme
from ..updater import UpdateCheckerThread
from ..wrapped_models import (
    WrappedDeckSettings,
    WrappedSlide,
    create_default_wrapped_deck,
    create_slide_from_preset,
    get_wechat_strip_entries,
    retranslate_wrapped_slides,
)
from .bento_canvas import BentoCanvasView
from .export_dialog import ExportDialog
from .lasso_dialog import LassoMaskDialog
from .left_sidebar import LeftSidebar
from .mosaic_canvas import MosaicCanvasView
from .right_sidebar import RightSidebar
from .strip_canvas import StripCanvasView
from .summary_canvas import SummaryCanvasView
from .welcome_dialog import render_layout_icon
from .wrapped_canvas import WrappedCanvasView
from .wrapped_mode_dialog import WrappedModeDialog
from .wrapped_preset_dialog import WrappedPresetPickerDialog

MAX_STRIPS = 15


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.resize(1420, 880)
        self.setMinimumSize(1060, 680)

        # Load config, language & UI theme (defaults to English 'en', 'dark')
        self._watermark, self._presets, saved_lang, saved_theme = load_app_config()
        set_language(saved_lang)
        self._ui_theme: str = normalize_theme(saved_theme)
        self._logo_pixmap: Optional[QPixmap] = load_logo_pixmap(self._watermark.logo_path)

        # App Icon
        icon_ico = resource_path("assets/icon.ico")
        icon_png = resource_path("assets/icon.png")
        if icon_ico.exists():
            self.setWindowIcon(QIcon(str(icon_ico)))
        elif icon_png.exists():
            self.setWindowIcon(QIcon(str(icon_png)))

        # Core Application State
        self._mode: str = "grid"  # 'grid' | 'mosaic' | 'summary' | 'bento' | 'wrapped'
        self._grid_settings = GridSettings()
        self._strips: List[StripItem] = [
            StripItem(strip_id=f"strip-{i + 1}") for i in range(MAX_STRIPS)
        ]
        self._raw_pixmaps: Dict[str, QPixmap] = {}
        self._pixmaps: Dict[str, QPixmap] = {}
        self._adjustments_by_path: Dict[str, ColorAdjustments] = {}
        self._selected_wrapped_card_idx: int = -1
        self._selected_strip_idx: Optional[int] = 0

        # Nebula Mosaic State (auto-restored from session.json so user never re-lassos!)
        self._mosaic_settings, self._mosaic_items = load_mosaic_session()
        self._mosaic_src_pils: Dict[str, Image.Image] = {}  # file_path -> preview PIL (max 1200px)
        self._mosaic_cutouts: Dict[str, QImage] = {}  # item_id -> premultiplied cutout QImage
        self._selected_mosaic_idx: Optional[int] = 0 if self._mosaic_items else None
        self._layout_seed: int = 1
        self._expansion_proposal: Optional[ExpansionProposal] = None
        self._is_mosaic_expanded: bool = any(
            it.expanded_mask_box is not None for it in self._mosaic_items
        )
        self._lasso_intro_shown: bool = False

        # Debounce timers so Mosaic sliders & Catalog Name typing run at silky 60fps
        self._pending_cutout_idx: Optional[int] = None
        self._mosaic_relayout_timer = QTimer(self)
        self._mosaic_relayout_timer.setSingleShot(True)
        self._mosaic_relayout_timer.setInterval(130)
        self._mosaic_relayout_timer.timeout.connect(self._run_debounced_mosaic_relayout)

        self._mosaic_cutout_timer = QTimer(self)
        self._mosaic_cutout_timer.setSingleShot(True)
        self._mosaic_cutout_timer.setInterval(65)
        self._mosaic_cutout_timer.timeout.connect(self._run_debounced_mosaic_cutout)

        self._mosaic_redraw_timer = QTimer(self)
        self._mosaic_redraw_timer.setSingleShot(True)
        self._mosaic_redraw_timer.setInterval(45)
        self._mosaic_redraw_timer.timeout.connect(self._redraw_mosaic_canvas_only)

        self._adjust_timer = QTimer(self)
        self._adjust_timer.setSingleShot(True)
        self._adjust_timer.setInterval(55)
        self._adjust_timer.timeout.connect(self._apply_adjustments_to_previews)

        self._wrapped_redraw_timer = QTimer(self)
        self._wrapped_redraw_timer.setSingleShot(True)
        self._wrapped_redraw_timer.setInterval(35)
        self._wrapped_redraw_timer.timeout.connect(self._redraw_wrapped_canvas_only)

        # Hydrate preview pixmaps & cutouts for restored session items
        for it in self._mosaic_items:
            try:
                _m, pix = load_image_with_preview(it.image.file_path)
                self._raw_pixmaps[it.image.file_path] = pix
                self._pixmaps[it.image.file_path] = pix
                self._rebuild_mosaic_cutout(it)
            except Exception:
                pass
        if self._mosaic_items and not self._is_mosaic_expanded:
            self._recompute_expansion_proposal()

        # Year-End Summary (01..12) State
        self._summary_settings = SummarySettings()
        self._summary_slots: List[SummarySlot] = create_default_summary_slots(12)
        self._selected_summary_idx: Optional[int] = 0

        # Classic / Bento Grid State
        self._bento_settings = BentoSettings()
        self._bento_slots: List[BentoSlot] = create_default_bento_slots()
        self._selected_bento_idx: Optional[int] = 0

        # Astro Wrapped Multi-Slide Deck State
        self._wrapped_settings = WrappedDeckSettings()
        self._wrapped_slides: List[WrappedSlide] = create_default_wrapped_deck(
            self._wrapped_settings.global_kicker
        )
        self._selected_wrapped_idx: int = 0
        self._wrapped_mode_prompted: bool = False
        self._last_zoom_pct: int = 100

        # Update info
        self._update_info: Optional[tuple[str, str, str]] = None

        self._build_ui()
        self._connect_signals()
        self._apply_ui_theme(self._ui_theme, save=False)
        self._retranslate_all()
        self._sync_all_views()

        # Non-blocking GitHub Releases update check
        self._updater = UpdateCheckerThread(self)
        self._updater.update_available.connect(self._on_update_available)
        self._updater.start()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # --- Top Bar ---
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(48)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(8)

        self._toggle_left_btn = QPushButton("◧")
        self._toggle_left_btn.setProperty("role", "icon")
        self._toggle_left_btn.setCheckable(True)
        self._toggle_left_btn.setChecked(True)
        self._toggle_left_btn.setFixedSize(30, 28)
        tb.addWidget(self._toggle_left_btn)

        # App Logo + Name
        logo_lbl = QLabel()
        logo_lbl.setFixedSize(26, 26)
        logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_png = resource_path("assets/icon.png")
        if icon_png.exists():
            logo_pix = QPixmap(str(icon_png)).scaled(
                24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            logo_lbl.setPixmap(logo_pix)
        else:
            logo_lbl.setText("AS")
            logo_lbl.setStyleSheet(
                "background-color: #ececec; color: #121212; font-weight: 800; "
                "border-radius: 6px; font-size: 11px;"
            )
        brand_name = QLabel("AstroSlice")
        brand_name.setStyleSheet("font-size: 14px; font-weight: 600;")
        tb.addWidget(logo_lbl)
        tb.addWidget(brand_name)

        self._update_btn = QPushButton()
        self._update_btn.setVisible(False)
        self._update_btn.setStyleSheet(
            "QPushButton { background-color: #20382a; color: #86efac; "
            "border: 1px solid #2f6b47; border-radius: 11px; "
            "padding: 3px 10px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: #284b36; color: #bbf7d0; }"
        )
        tb.addWidget(self._update_btn)

        tb.addStretch()

        # Center Mode Switcher: Diagonal Grid | Nebula Mosaic | Year Summary | Bento / Grid
        mode_wrap = QFrame()
        mode_wrap.setObjectName("ModeWrap")
        mw_lay = QHBoxLayout(mode_wrap)
        mw_lay.setContentsMargins(3, 3, 3, 3)
        mw_lay.setSpacing(3)

        self._btn_mode_grid = QPushButton()
        self._btn_mode_grid.setCheckable(True)
        self._btn_mode_grid.setChecked(True)
        self._btn_mode_mosaic = QPushButton()
        self._btn_mode_mosaic.setCheckable(True)
        self._btn_mode_summary = QPushButton()
        self._btn_mode_summary.setCheckable(True)
        self._btn_mode_bento = QPushButton()
        self._btn_mode_bento.setCheckable(True)
        self._btn_mode_wrapped = QPushButton()
        self._btn_mode_wrapped.setCheckable(True)

        for m_key, m_btn in (
            ("grid", self._btn_mode_grid),
            ("mosaic", self._btn_mode_mosaic),
            ("summary", self._btn_mode_summary),
            ("bento", self._btn_mode_bento),
            ("wrapped", self._btn_mode_wrapped),
        ):
            m_btn.setIcon(QIcon(render_layout_icon(m_key, 24, 16)))
            m_btn.setIconSize(QSize(22, 15))

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self._btn_mode_grid, 0)
        self._mode_group.addButton(self._btn_mode_mosaic, 1)
        self._mode_group.addButton(self._btn_mode_summary, 2)
        self._mode_group.addButton(self._btn_mode_bento, 3)
        self._mode_group.addButton(self._btn_mode_wrapped, 4)

        mw_lay.addWidget(self._btn_mode_grid)
        mw_lay.addWidget(self._btn_mode_mosaic)
        mw_lay.addWidget(self._btn_mode_summary)
        mw_lay.addWidget(self._btn_mode_bento)
        mw_lay.addWidget(self._btn_mode_wrapped)
        tb.addWidget(mode_wrap)

        tb.addStretch()

        # Zoom Controls
        zoom_wrap = QFrame()
        zoom_wrap.setObjectName("ZoomWrap")
        zw_lay = QHBoxLayout(zoom_wrap)
        zw_lay.setContentsMargins(3, 2, 3, 2)
        zw_lay.setSpacing(2)

        self._zoom_out_btn = QPushButton("−")
        self._zoom_out_btn.setProperty("role", "icon")
        self._zoom_out_btn.setFixedSize(26, 26)

        self._zoom_fit_btn = QPushButton("Fit")
        self._zoom_fit_btn.setProperty("role", "ghost")
        self._zoom_fit_btn.setMinimumWidth(72)

        self._zoom_in_btn = QPushButton("+")
        self._zoom_in_btn.setProperty("role", "icon")
        self._zoom_in_btn.setFixedSize(26, 26)

        zw_lay.addWidget(self._zoom_out_btn)
        zw_lay.addWidget(self._zoom_fit_btn)
        zw_lay.addWidget(self._zoom_in_btn)
        tb.addWidget(zoom_wrap)

        # Theme Switcher Button (Dark / Neutral Gray / Light)
        self._theme_btn = QPushButton()
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_menu = QMenu(self)
        self._theme_actions: Dict[str, QAction] = {}
        for t_code in ("dark", "gray", "light"):
            act = QAction(t_code, self)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, tc=t_code: self._apply_ui_theme(tc, save=True))
            self._theme_menu.addAction(act)
            self._theme_actions[t_code] = act
        self._theme_btn.setMenu(self._theme_menu)
        tb.addWidget(self._theme_btn)

        # Language Switcher Button
        self._lang_btn = QPushButton()
        self._lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lang_menu = QMenu(self)
        self._lang_actions: Dict[str, QAction] = {}
        for code, display_name, _badge in SUPPORTED_LANGUAGES:
            act = QAction(display_name, self)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, c=code: self._switch_language(c))
            self._lang_menu.addAction(act)
            self._lang_actions[code] = act
        self._lang_btn.setMenu(self._lang_menu)
        tb.addWidget(self._lang_btn)

        # Export Button
        self._export_btn = QPushButton()
        self._export_btn.setProperty("role", "primary")
        tb.addWidget(self._export_btn)

        self._toggle_right_btn = QPushButton("◨")
        self._toggle_right_btn.setProperty("role", "icon")
        self._toggle_right_btn.setCheckable(True)
        self._toggle_right_btn.setChecked(True)
        self._toggle_right_btn.setFixedSize(30, 28)
        tb.addWidget(self._toggle_right_btn)

        main_lay.addWidget(top_bar)

        # --- Main Workspace Body ---
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self._left_sidebar = LeftSidebar()
        body.addWidget(self._left_sidebar)

        center_col = QVBoxLayout()
        center_col.setContentsMargins(0, 0, 0, 0)
        center_col.setSpacing(0)

        self._canvas_stack = QStackedWidget()
        self._strip_canvas = StripCanvasView()
        self._mosaic_canvas = MosaicCanvasView()
        self._summary_canvas = SummaryCanvasView()
        self._bento_canvas = BentoCanvasView()
        self._wrapped_canvas = WrappedCanvasView()
        self._canvas_stack.addWidget(self._strip_canvas)
        self._canvas_stack.addWidget(self._mosaic_canvas)
        self._canvas_stack.addWidget(self._summary_canvas)
        self._canvas_stack.addWidget(self._bento_canvas)
        self._canvas_stack.addWidget(self._wrapped_canvas)
        center_col.addWidget(self._canvas_stack, 1)

        # Bottom Context Bar
        self._bottom_bar = QFrame()
        self._bottom_bar.setObjectName("BottomBar")
        self._bottom_bar.setFixedHeight(42)
        bb_lay = QHBoxLayout(self._bottom_bar)
        bb_lay.setContentsMargins(12, 4, 12, 4)

        self._bottom_stack = QStackedWidget()
        bb_lay.addWidget(self._bottom_stack)

        # Bottom page 0: Grid Quick Strip Actions
        grid_hud = QWidget()
        gh_lay = QHBoxLayout(grid_hud)
        gh_lay.setContentsMargins(0, 0, 0, 0)
        gh_lay.setSpacing(6)
        gh_lay.addStretch()

        self._hud_strip_lbl = QLabel()
        self._hud_strip_lbl.setProperty("role", "mono")
        self._hud_strip_lbl.setStyleSheet(
            "background-color: #242424; padding: 3px 8px; border-radius: 5px; color: #e5e5e5;"
        )
        self._hud_add_btn = QPushButton()
        self._hud_left_btn = QPushButton()
        self._hud_right_btn = QPushButton()
        self._hud_reset_btn = QPushButton()
        self._hud_clear_btn = QPushButton()
        self._hud_clear_btn.setProperty("role", "danger")

        gh_lay.addWidget(self._hud_strip_lbl)
        gh_lay.addWidget(self._hud_add_btn)
        gh_lay.addWidget(self._hud_left_btn)
        gh_lay.addWidget(self._hud_right_btn)
        gh_lay.addWidget(self._hud_reset_btn)
        gh_lay.addWidget(self._hud_clear_btn)
        gh_lay.addStretch()
        self._bottom_stack.addWidget(grid_hud)

        # Bottom page 1: Mosaic Quick Actions
        mosaic_hud = QWidget()
        mh_lay = QHBoxLayout(mosaic_hud)
        mh_lay.setContentsMargins(0, 0, 0, 0)
        mh_lay.setSpacing(6)
        mh_lay.addStretch()

        self._hud_mosaic_lbl = QLabel()
        self._hud_mosaic_lbl.setProperty("role", "mono")
        self._hud_mosaic_lbl.setStyleSheet(
            "background-color: #242424; padding: 3px 8px; border-radius: 5px; color: #e5e5e5;"
        )
        self._hud_mosaic_lasso_btn = QPushButton()
        self._hud_mosaic_draw_expand_btn = QPushButton()
        self._hud_mosaic_draw_expand_btn.setCheckable(True)
        self._hud_mosaic_shuffle_btn = QPushButton()
        self._hud_mosaic_expand_btn = QPushButton()
        self._hud_mosaic_expand_btn.setStyleSheet(
            "QPushButton { background-color: #203b2a; color: #bbf7d0; "
            "border: 1px solid #2f6b47; border-radius: 6px; padding: 4px 10px; font-weight: 600; }"
            "QPushButton:hover { background-color: #285238; color: #ffffff; }"
            "QPushButton:disabled { background-color: #1b1b1b; color: #555555; border-color: #262626; }"
        )
        self._hud_mosaic_del_btn = QPushButton()
        self._hud_mosaic_del_btn.setProperty("role", "danger")

        mh_lay.addWidget(self._hud_mosaic_lbl)
        mh_lay.addWidget(self._hud_mosaic_lasso_btn)
        mh_lay.addWidget(self._hud_mosaic_draw_expand_btn)
        mh_lay.addWidget(self._hud_mosaic_shuffle_btn)
        mh_lay.addWidget(self._hud_mosaic_expand_btn)
        mh_lay.addWidget(self._hud_mosaic_del_btn)
        mh_lay.addStretch()
        self._bottom_stack.addWidget(mosaic_hud)

        # Bottom page 2: Summary (01..12) Quick Actions
        sum_hud = QWidget()
        su_lay = QHBoxLayout(sum_hud)
        su_lay.setContentsMargins(0, 0, 0, 0)
        su_lay.setSpacing(6)
        su_lay.addStretch()

        self._hud_sum_lbl = QLabel()
        self._hud_sum_lbl.setProperty("role", "mono")
        self._hud_sum_lbl.setStyleSheet(
            "background-color: #242424; padding: 3px 8px; border-radius: 5px; color: #e5e5e5;"
        )
        self._hud_sum_add_btn = QPushButton()
        self._hud_sum_left_btn = QPushButton()
        self._hud_sum_right_btn = QPushButton()
        self._hud_sum_flip_btn = QPushButton()
        self._hud_sum_reset_btn = QPushButton()
        self._hud_sum_clear_btn = QPushButton()
        self._hud_sum_clear_btn.setProperty("role", "danger")

        su_lay.addWidget(self._hud_sum_lbl)
        su_lay.addWidget(self._hud_sum_add_btn)
        su_lay.addWidget(self._hud_sum_left_btn)
        su_lay.addWidget(self._hud_sum_right_btn)
        su_lay.addWidget(self._hud_sum_flip_btn)
        su_lay.addWidget(self._hud_sum_reset_btn)
        su_lay.addWidget(self._hud_sum_clear_btn)
        su_lay.addStretch()
        self._bottom_stack.addWidget(sum_hud)

        # Bottom page 3: Bento / Classic Grid Quick Actions
        bento_hud = QWidget()
        bh_lay = QHBoxLayout(bento_hud)
        bh_lay.setContentsMargins(0, 0, 0, 0)
        bh_lay.setSpacing(6)
        bh_lay.addStretch()

        self._hud_bento_lbl = QLabel()
        self._hud_bento_lbl.setProperty("role", "mono")
        self._hud_bento_lbl.setStyleSheet(
            "background-color: #242424; padding: 3px 8px; border-radius: 5px; color: #e5e5e5;"
        )
        self._hud_bento_add_btn = QPushButton()
        self._hud_bento_left_btn = QPushButton()
        self._hud_bento_right_btn = QPushButton()
        self._hud_bento_shuffle_btn = QPushButton()
        self._hud_bento_reset_btn = QPushButton()
        self._hud_bento_clear_btn = QPushButton()
        self._hud_bento_clear_btn.setProperty("role", "danger")

        bh_lay.addWidget(self._hud_bento_lbl)
        bh_lay.addWidget(self._hud_bento_add_btn)
        bh_lay.addWidget(self._hud_bento_left_btn)
        bh_lay.addWidget(self._hud_bento_right_btn)
        bh_lay.addWidget(self._hud_bento_shuffle_btn)
        bh_lay.addWidget(self._hud_bento_reset_btn)
        bh_lay.addWidget(self._hud_bento_clear_btn)
        bh_lay.addStretch()
        self._bottom_stack.addWidget(bento_hud)

        # Bottom page 4: Astro Wrapped Slide Navigation HUD
        wrapped_hud = QWidget()
        wh_lay = QHBoxLayout(wrapped_hud)
        wh_lay.setContentsMargins(0, 0, 0, 0)
        wh_lay.setSpacing(6)
        wh_lay.addStretch()

        self._hud_wrap_prev_btn = QPushButton("←")
        self._hud_wrap_prev_btn.setProperty("role", "icon")
        self._hud_wrap_prev_btn.setFixedSize(28, 26)
        self._hud_wrap_lbl = QLabel("Slide 1 / 4")
        self._hud_wrap_lbl.setProperty("role", "mono")
        self._hud_wrap_lbl.setStyleSheet(
            "background-color: #242424; padding: 3px 10px; border-radius: 5px; color: #e5e5e5;"
        )
        self._hud_wrap_next_btn = QPushButton("→")
        self._hud_wrap_next_btn.setProperty("role", "icon")
        self._hud_wrap_next_btn.setFixedSize(28, 26)
        self._hud_wrap_photo_btn = QPushButton()
        self._hud_wrap_reset_btn = QPushButton()

        wh_lay.addWidget(self._hud_wrap_prev_btn)
        wh_lay.addWidget(self._hud_wrap_lbl)
        wh_lay.addWidget(self._hud_wrap_next_btn)
        wh_lay.addWidget(self._hud_wrap_photo_btn)
        wh_lay.addWidget(self._hud_wrap_reset_btn)
        wh_lay.addStretch()
        self._bottom_stack.addWidget(wrapped_hud)

        center_col.addWidget(self._bottom_bar)
        body.addLayout(center_col, 1)

        self._right_sidebar = RightSidebar()
        body.addWidget(self._right_sidebar)

        main_lay.addLayout(body, 1)

    def _connect_signals(self) -> None:
        self._toggle_left_btn.toggled.connect(self._left_sidebar.setVisible)
        self._toggle_right_btn.toggled.connect(self._right_sidebar.setVisible)
        self._mode_group.idClicked.connect(self._on_mode_switched)
        self._zoom_in_btn.clicked.connect(self._on_zoom_in)
        self._zoom_out_btn.clicked.connect(self._on_zoom_out)
        self._zoom_fit_btn.clicked.connect(self._on_zoom_fit)
        self._export_btn.clicked.connect(self._open_export_dialog)
        self._update_btn.clicked.connect(self._show_update_dialog)

        # StripCanvas
        self._strip_canvas.strip_selected.connect(self._on_strip_selected)
        self._strip_canvas.strip_transform_changed.connect(self._on_canvas_strip_transform)
        self._strip_canvas.files_dropped_on_strip.connect(self._on_files_dropped_on_strip)
        self._strip_canvas.watermark_moved.connect(self._on_watermark_dragged)
        self._strip_canvas.zoom_scale_changed.connect(self._on_zoom_scale_updated)

        # MosaicCanvas
        self._mosaic_canvas.files_dropped.connect(self._add_mosaic_files)
        self._mosaic_canvas.empty_clicked.connect(self._pick_mosaic_files)
        self._mosaic_canvas.item_selected.connect(self._on_mosaic_selected)
        self._mosaic_canvas.item_double_clicked.connect(self._open_lasso_dialog)
        self._mosaic_canvas.item_transformed.connect(self._on_canvas_mosaic_transform)
        self._mosaic_canvas.expand_lasso_drawn.connect(self._on_manual_expand_lasso_drawn)
        self._mosaic_canvas.watermark_moved.connect(self._on_watermark_dragged)
        self._mosaic_canvas.zoom_scale_changed.connect(self._on_zoom_scale_updated)

        # SummaryCanvas
        self._summary_canvas.slot_selected.connect(self._on_summary_slot_selected)
        self._summary_canvas.slot_transformed.connect(self._on_canvas_summary_transform)
        self._summary_canvas.files_dropped_on_slot.connect(self._on_files_dropped_on_summary)
        self._summary_canvas.watermark_moved.connect(self._on_watermark_dragged)
        self._summary_canvas.zoom_scale_changed.connect(self._on_zoom_scale_updated)

        # BentoCanvas
        self._bento_canvas.slot_selected.connect(self._on_bento_slot_selected)
        self._bento_canvas.slot_transformed.connect(self._on_canvas_bento_transform)
        self._bento_canvas.files_dropped_on_slot.connect(self._on_files_dropped_on_bento)
        self._bento_canvas.watermark_moved.connect(self._on_watermark_dragged)
        self._bento_canvas.zoom_scale_changed.connect(self._on_zoom_scale_updated)

        # WrappedCanvas
        self._wrapped_canvas.files_dropped.connect(self._on_files_dropped_on_wrapped)
        self._wrapped_canvas.photo_double_clicked.connect(
            lambda cidx: self._pick_wrapped_photo(self._selected_wrapped_idx, cidx)
        )
        self._wrapped_canvas.slide_clicked_in_strip.connect(self._on_wrapped_slide_selected)
        self._wrapped_canvas.add_slide_clicked_in_strip.connect(self._prompt_add_wrapped_slide)
        self._wrapped_canvas.photo_transformed.connect(self._on_canvas_wrapped_transform)
        self._wrapped_canvas.loupe_moved.connect(self._on_canvas_wrapped_loupe_moved)
        self._wrapped_canvas.card_clicked.connect(self._on_wrapped_card_clicked)
        self._wrapped_canvas.zoom_scale_changed.connect(self._on_zoom_scale_updated)

        # LeftSidebar
        self._left_sidebar.grid_settings_changed.connect(self._on_grid_settings_changed)
        self._left_sidebar.strip_selected.connect(self._on_strip_selected)
        self._left_sidebar.strip_upload_requested.connect(self._pick_image_for_strip)
        self._left_sidebar.batch_upload_requested.connect(self._pick_batch_images)
        self._left_sidebar.strips_swapped.connect(self._swap_strips)
        self._left_sidebar.strip_cleared.connect(self._clear_strip)

        self._left_sidebar.mosaic_settings_changed.connect(self._on_mosaic_settings_changed)
        self._left_sidebar.mosaic_shuffle_requested.connect(self._shuffle_mosaic_layout)
        self._left_sidebar.mosaic_apply_expand_requested.connect(self._apply_mosaic_expansion)
        self._left_sidebar.mosaic_revert_expand_requested.connect(self._revert_mosaic_expansion)
        self._left_sidebar.mosaic_add_requested.connect(self._pick_mosaic_files)
        self._left_sidebar.mosaic_item_selected.connect(self._on_mosaic_selected)
        self._left_sidebar.mosaic_item_lasso_requested.connect(self._open_lasso_dialog)
        self._left_sidebar.mosaic_item_hero_requested.connect(self._set_mosaic_hero)
        self._left_sidebar.mosaic_item_removed.connect(self._remove_mosaic_item)

        self._left_sidebar.summary_settings_changed.connect(self._on_summary_settings_changed)
        self._left_sidebar.summary_slot_selected.connect(self._on_summary_slot_selected)
        self._left_sidebar.summary_slot_upload_requested.connect(self._pick_image_for_summary_slot)
        self._left_sidebar.summary_batch_upload_requested.connect(self._pick_batch_summary_images)
        self._left_sidebar.summary_slot_flipped.connect(self._flip_summary_slot)
        self._left_sidebar.summary_slots_swapped.connect(self._swap_summary_slots)
        self._left_sidebar.summary_slot_cleared.connect(self._clear_summary_slot)

        self._left_sidebar.bento_settings_changed.connect(self._on_bento_settings_changed)
        self._left_sidebar.bento_shuffle_requested.connect(self._shuffle_bento_layout)
        self._left_sidebar.bento_slot_selected.connect(self._on_bento_slot_selected)
        self._left_sidebar.bento_slot_upload_requested.connect(self._pick_image_for_bento_slot)
        self._left_sidebar.bento_batch_upload_requested.connect(self._pick_batch_bento_images)
        self._left_sidebar.bento_slots_swapped.connect(self._swap_bento_slots)
        self._left_sidebar.bento_slot_cleared.connect(self._clear_bento_slot)

        wp = self._left_sidebar.wrapped_page
        wp.deck_settings_changed.connect(self._on_wrapped_deck_changed)
        wp.strip_selected.connect(self._on_wechat_strip_selected)
        wp.strip_added.connect(self._add_wechat_strip)
        wp.strip_deleted.connect(self._delete_wechat_strip)
        wp.slide_selected.connect(self._on_wrapped_slide_selected)
        wp.slide_added_from_preset.connect(self._add_wrapped_slide_preset)
        wp.slide_duplicated.connect(self._duplicate_wrapped_slide)
        wp.slides_swapped.connect(self._swap_wrapped_slides)
        wp.slide_deleted.connect(self._delete_wrapped_slide)
        wp.slide_edited.connect(self._on_wrapped_slide_edited)
        wp.slide_photo_upload_requested.connect(self._pick_wrapped_photo)
        wp.card_gear_upload_requested.connect(self._pick_wrapped_gear_png)
        wp.wall_photos_upload_requested.connect(self._pick_wrapped_wall_photos)

        # RightSidebar & QuickAdjustPanel
        self._right_sidebar.strip_transform_edited.connect(self._on_sidebar_strip_transform)
        self._right_sidebar.strip_reset_requested.connect(self._reset_strip)
        self._right_sidebar.mosaic_item_edited.connect(self._on_sidebar_mosaic_edit)
        self._right_sidebar.mosaic_lasso_requested.connect(self._open_lasso_dialog)
        self._right_sidebar.mosaic_hero_requested.connect(self._set_mosaic_hero)
        self._right_sidebar.mosaic_layer_moved.connect(self._move_mosaic_layer)
        self._right_sidebar.adjust_panel.adjustments_changed.connect(self._on_adjustments_changed)

        wm = self._right_sidebar.watermark_panel
        wm.config_changed.connect(self._on_watermark_changed)
        wm.preset_saved.connect(self._on_save_preset)
        wm.preset_applied.connect(self._on_apply_preset)
        wm.preset_deleted.connect(self._on_delete_preset)

        # Bottom HUD buttons
        self._hud_add_btn.clicked.connect(
            lambda: self._pick_image_for_strip(self._selected_strip_idx or 0)
        )
        self._hud_left_btn.clicked.connect(
            lambda: self._swap_strips(
                self._selected_strip_idx or 0, (self._selected_strip_idx or 0) - 1
            )
        )
        self._hud_right_btn.clicked.connect(
            lambda: self._swap_strips(
                self._selected_strip_idx or 0, (self._selected_strip_idx or 0) + 1
            )
        )
        self._hud_reset_btn.clicked.connect(
            lambda: self._reset_strip(self._selected_strip_idx or 0)
        )
        self._hud_clear_btn.clicked.connect(
            lambda: self._clear_strip(self._selected_strip_idx or 0)
        )

        self._hud_mosaic_lasso_btn.clicked.connect(
            lambda: self._open_lasso_dialog(self._selected_mosaic_idx)
            if self._selected_mosaic_idx is not None
            else None
        )
        self._hud_mosaic_draw_expand_btn.toggled.connect(self._mosaic_canvas.set_lasso_fill_mode)
        self._hud_mosaic_shuffle_btn.clicked.connect(self._shuffle_mosaic_layout)
        self._hud_mosaic_expand_btn.clicked.connect(self._apply_mosaic_expansion)
        self._hud_mosaic_del_btn.clicked.connect(
            lambda: self._remove_mosaic_item(self._selected_mosaic_idx)
            if self._selected_mosaic_idx is not None
            else None
        )

        self._hud_sum_add_btn.clicked.connect(
            lambda: self._pick_image_for_summary_slot(self._selected_summary_idx or 0)
        )
        self._hud_sum_left_btn.clicked.connect(
            lambda: self._swap_summary_slots(
                self._selected_summary_idx or 0, (self._selected_summary_idx or 0) - 1
            )
        )
        self._hud_sum_right_btn.clicked.connect(
            lambda: self._swap_summary_slots(
                self._selected_summary_idx or 0, (self._selected_summary_idx or 0) + 1
            )
        )
        self._hud_sum_flip_btn.clicked.connect(
            lambda: self._flip_summary_slot(self._selected_summary_idx or 0)
        )
        self._hud_sum_reset_btn.clicked.connect(
            lambda: self._reset_summary_slot(self._selected_summary_idx or 0)
        )
        self._hud_sum_clear_btn.clicked.connect(
            lambda: self._clear_summary_slot(self._selected_summary_idx or 0)
        )

        self._hud_bento_add_btn.clicked.connect(
            lambda: self._pick_image_for_bento_slot(self._selected_bento_idx or 0)
        )
        self._hud_bento_left_btn.clicked.connect(
            lambda: self._swap_bento_slots(
                self._selected_bento_idx or 0, (self._selected_bento_idx or 0) - 1
            )
        )
        self._hud_bento_right_btn.clicked.connect(
            lambda: self._swap_bento_slots(
                self._selected_bento_idx or 0, (self._selected_bento_idx or 0) + 1
            )
        )
        self._hud_bento_shuffle_btn.clicked.connect(self._shuffle_bento_layout)
        self._hud_bento_reset_btn.clicked.connect(
            lambda: self._reset_bento_slot(self._selected_bento_idx or 0)
        )
        self._hud_bento_clear_btn.clicked.connect(
            lambda: self._clear_bento_slot(self._selected_bento_idx or 0)
        )

        self._hud_wrap_prev_btn.clicked.connect(self._on_hud_wrap_prev)
        self._hud_wrap_next_btn.clicked.connect(self._on_hud_wrap_next)
        self._hud_wrap_photo_btn.clicked.connect(
            lambda: self._pick_wrapped_photo(self._selected_wrapped_idx, -1)
        )
        self._hud_wrap_reset_btn.clicked.connect(self._reset_wrapped_slide_photo)

    # --- Theme & Localization ---
    def _apply_ui_theme(self, theme_name: str, save: bool = True) -> None:
        self._ui_theme = normalize_theme(theme_name)
        from PySide6.QtGui import QBrush
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(get_theme_stylesheet(self._ui_theme))

        canvas_brush = QBrush(QColor(get_canvas_bg_hex(self._ui_theme)))
        for view in (
            self._strip_canvas,
            self._mosaic_canvas,
            self._summary_canvas,
            self._bento_canvas,
            self._wrapped_canvas,
        ):
            view.setBackgroundBrush(canvas_brush)

        self._update_theme_btn_labels()
        if save:
            save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)

    def _update_theme_btn_labels(self) -> None:
        key_map = {"dark": "theme_dark", "gray": "theme_gray", "light": "theme_light"}
        icon_map = {"dark": "☾", "gray": "◐", "light": "☀"}
        self._theme_btn.setText(f"{icon_map[self._ui_theme]} {tr(key_map[self._ui_theme])}")
        self._theme_btn.setToolTip(tr("theme_tip"))
        for tc, act in self._theme_actions.items():
            act.setText(tr(key_map[tc]))
            act.setChecked(tc == self._ui_theme)

    def sync_language_from_i18n(self) -> None:
        retranslate_wrapped_slides(self._wrapped_slides, get_language())
        save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)
        self._retranslate_all()
        self._sync_all_views()

    def _switch_language(self, lang_code: str) -> None:
        set_language(lang_code)
        retranslate_wrapped_slides(self._wrapped_slides, lang_code)
        save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)
        self._retranslate_all()
        self._sync_all_views()

    def _retranslate_all(self) -> None:
        lang = get_language()
        self.setWindowTitle(tr("app_title"))

        self._toggle_left_btn.setToolTip(tr("toggle_left_tip"))
        self._toggle_right_btn.setToolTip(tr("toggle_right_tip"))
        self._btn_mode_grid.setText(tr("mode_grid"))
        self._btn_mode_mosaic.setText(tr("mode_mosaic"))
        self._btn_mode_summary.setText(tr("mode_summary"))
        self._btn_mode_bento.setText(tr("mode_bento"))
        self._btn_mode_wrapped.setText(tr("mode_wrapped"))
        self._zoom_in_btn.setToolTip(tr("zoom_in_tip"))
        self._zoom_out_btn.setToolTip(tr("zoom_out_tip"))
        self._zoom_fit_btn.setToolTip(tr("zoom_fit_tip"))
        self._zoom_fit_btn.setText(tr("fit_label", pct=self._last_zoom_pct))
        self._export_btn.setText(tr("export_btn"))

        self._lang_btn.setText(f"🌐 {get_language_badge(lang)}")
        self._lang_btn.setToolTip(tr("lang_tip"))
        for code, act in self._lang_actions.items():
            act.setChecked(code == lang)
        self._update_theme_btn_labels()

        if self._update_info is not None:
            self._update_btn.setText(tr("update_badge", ver=self._update_info[0]))

        self._hud_left_btn.setText(tr("hud_move_left"))
        self._hud_right_btn.setText(tr("hud_move_right"))
        self._hud_reset_btn.setText(tr("reset_btn"))
        self._hud_clear_btn.setText(tr("hud_clear_img"))

        self._hud_mosaic_lasso_btn.setText(tr("hud_mosaic_lasso"))
        self._hud_mosaic_draw_expand_btn.setText(tr("hud_mosaic_draw_expand"))
        self._hud_mosaic_shuffle_btn.setText(tr("hud_mosaic_shuffle"))
        self._hud_mosaic_expand_btn.setText(tr("mosaic_apply_expand"))
        self._hud_mosaic_del_btn.setText(tr("hud_mosaic_remove"))

        self._hud_sum_left_btn.setText(tr("hud_move_left"))
        self._hud_sum_right_btn.setText(tr("hud_move_right"))
        self._hud_sum_flip_btn.setText(tr("summary_flip_side"))
        self._hud_sum_reset_btn.setText(tr("reset_btn"))
        self._hud_sum_clear_btn.setText(tr("hud_clear_img"))

        self._hud_bento_left_btn.setText(tr("hud_move_left"))
        self._hud_bento_right_btn.setText(tr("hud_move_right"))
        self._hud_bento_shuffle_btn.setText(tr("bento_shuffle"))
        self._hud_bento_reset_btn.setText(tr("reset_btn"))
        self._hud_bento_clear_btn.setText(tr("hud_clear_img"))

        self._hud_wrap_photo_btn.setText(tr("hud_choose_img"))
        self._hud_wrap_reset_btn.setText(tr("reset_btn"))

        self._left_sidebar.retranslate_ui()
        self._right_sidebar.retranslate_ui()

    # --- Auto-Update ---
    def _on_update_available(self, latest_ver: str, url: str, notes: str) -> None:
        self._update_info = (latest_ver, url, notes)
        self._update_btn.setText(tr("update_badge", ver=latest_ver))
        self._update_btn.setVisible(True)

    def _show_update_dialog(self) -> None:
        if self._update_info is None:
            return
        latest_ver, url, notes = self._update_info
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("update_dialog_title"))
        dlg.setFixedWidth(420)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        h = QLabel(tr("update_dialog_header", ver=latest_ver))
        h.setStyleSheet("font-size: 14px; font-weight: 600; color: #f5f5f5;")
        sub = QLabel(tr("update_dialog_current", cur=__version__))
        sub.setProperty("role", "muted")
        lay.addWidget(h)
        lay.addWidget(sub)

        if notes:
            box = QTextBrowser()
            box.setPlainText(notes)
            box.setMaximumHeight(160)
            box.setStyleSheet(
                "background-color: #141414; border: 1px solid #2e2e2e; "
                "border-radius: 6px; padding: 6px; color: #d4d4d4;"
            )
            lay.addWidget(box)

        row = QHBoxLayout()
        row.addStretch()
        later = QPushButton(tr("update_later_btn"))
        later.clicked.connect(dlg.reject)
        dl = QPushButton(tr("update_open_btn"))
        dl.setProperty("role", "primary")
        dl.clicked.connect(lambda: (QDesktopServices.openUrl(QUrl(url)), dlg.accept()))
        row.addWidget(later)
        row.addWidget(dl)
        lay.addLayout(row)
        dlg.exec()

    # --- State Synchronization ---
    def _sync_all_views(self) -> None:
        mode_idx = {"grid": 0, "mosaic": 1, "summary": 2, "bento": 3, "wrapped": 4}.get(
            self._mode, 0
        )
        self._canvas_stack.setCurrentIndex(mode_idx)
        self._bottom_stack.setCurrentIndex(mode_idx)
        self._left_sidebar.set_mode(self._mode)
        self._right_sidebar.set_mode(self._mode)

        if (
            self._selected_strip_idx is not None
            and self._selected_strip_idx >= self._grid_settings.strip_count
        ):
            self._selected_strip_idx = self._grid_settings.strip_count - 1

        if (
            self._selected_summary_idx is not None
            and self._selected_summary_idx >= self._summary_settings.slot_count
        ):
            self._selected_summary_idx = self._summary_settings.slot_count - 1

        bento_n = active_bento_slot_count(self._bento_settings)
        ensure_bento_slots(self._bento_slots, bento_n)
        if self._selected_bento_idx is not None and self._selected_bento_idx >= bento_n:
            self._selected_bento_idx = bento_n - 1

        if self._selected_mosaic_idx is not None and self._selected_mosaic_idx >= len(
            self._mosaic_items
        ):
            self._selected_mosaic_idx = len(self._mosaic_items) - 1 if self._mosaic_items else None

        # Only sync the ACTIVE mode's left sidebar (avoids rebuilding 3 inactive QListWidgets!)
        if self._mode == "grid":
            self._left_sidebar.set_grid_state(
                self._grid_settings, self._strips, self._pixmaps, self._selected_strip_idx
            )
        elif self._mode == "mosaic":
            self._left_sidebar.set_mosaic_state(
                self._mosaic_settings,
                self._mosaic_items,
                self._pixmaps,
                self._selected_mosaic_idx,
                core_util=self._expansion_proposal.core_utilization
                if self._expansion_proposal
                else None,
                expanded_util=self._expansion_proposal.expanded_utilization
                if self._expansion_proposal
                else None,
                has_proposal=self._expansion_proposal is not None and len(self._mosaic_items) > 0,
                is_expanded=self._is_mosaic_expanded,
            )
        elif self._mode == "summary":
            self._left_sidebar.set_summary_state(
                self._summary_settings,
                self._summary_slots,
                self._pixmaps,
                self._selected_summary_idx,
            )
        elif self._mode == "bento":
            self._left_sidebar.set_bento_state(
                self._bento_settings,
                self._bento_slots,
                self._pixmaps,
                self._selected_bento_idx,
            )
        else:
            self._left_sidebar.wrapped_page.set_state(
                self._wrapped_settings,
                self._wrapped_slides,
                self._selected_wrapped_idx,
            )

        active_strip = (
            self._strips[self._selected_strip_idx]
            if self._selected_strip_idx is not None
            and 0 <= self._selected_strip_idx < self._grid_settings.strip_count
            else None
        )
        active_mosaic = (
            self._mosaic_items[self._selected_mosaic_idx]
            if self._selected_mosaic_idx is not None
            and 0 <= self._selected_mosaic_idx < len(self._mosaic_items)
            else None
        )
        active_summary = (
            self._summary_slots[self._selected_summary_idx]
            if self._selected_summary_idx is not None
            and 0 <= self._selected_summary_idx < self._summary_settings.slot_count
            else None
        )
        active_bento = (
            self._bento_slots[self._selected_bento_idx]
            if self._selected_bento_idx is not None
            and 0 <= self._selected_bento_idx < bento_n
            else None
        )

        if self._mode == "summary":
            self._right_sidebar.set_selected_strip(self._selected_summary_idx, active_summary)  # type: ignore[arg-type]
        elif self._mode == "bento":
            self._right_sidebar.set_selected_strip(self._selected_bento_idx, active_bento)  # type: ignore[arg-type]
        else:
            self._right_sidebar.set_selected_strip(self._selected_strip_idx, active_strip)
        active_hero_idx = self._resolve_mosaic_hero_index()
        is_sel_hero = (
            self._selected_mosaic_idx is not None
            and self._selected_mosaic_idx == active_hero_idx
        )
        self._right_sidebar.set_selected_mosaic(
            self._selected_mosaic_idx, active_mosaic, len(self._mosaic_items), is_sel_hero
        )
        act_fp, act_name = self._active_selected_photo_info()
        act_adj = self._adjustments_by_path.get(act_fp, ColorAdjustments()) if act_fp else ColorAdjustments()
        self._right_sidebar.set_adjustments_state(act_adj, act_name)
        self._right_sidebar.set_watermark_state(self._watermark, self._presets)

        if self._mode == "grid":
            self._strip_canvas.set_state(
                self._grid_settings,
                self._strips,
                self._pixmaps,
                self._selected_strip_idx,
                self._watermark,
                self._logo_pixmap,
            )
        elif self._mode == "mosaic":
            self._redraw_mosaic_canvas_only()
        elif self._mode == "summary":
            self._summary_canvas.set_state(
                self._summary_settings,
                self._summary_slots,
                self._pixmaps,
                self._selected_summary_idx,
                self._watermark,
                self._logo_pixmap,
            )
        elif self._mode == "bento":
            self._bento_canvas.set_state(
                self._bento_settings,
                self._bento_slots,
                self._pixmaps,
                self._selected_bento_idx,
                self._watermark,
                self._logo_pixmap,
            )
        else:
            self._redraw_wrapped_canvas_only()

        self._sync_bottom_hud(active_strip, active_mosaic, active_summary, active_bento)

        if self._mode == "grid":
            can_export = any(
                s.image is not None for s in self._strips[: self._grid_settings.strip_count]
            )
        elif self._mode == "mosaic":
            can_export = len(self._mosaic_items) > 0
        elif self._mode == "summary":
            can_export = any(
                s.image is not None
                for s in self._summary_slots[: self._summary_settings.slot_count]
            )
        elif self._mode == "bento":
            can_export = any(s.image is not None for s in self._bento_slots[:bento_n])
        else:
            can_export = len(self._wrapped_slides) > 0
        self._export_btn.setEnabled(can_export)

    def _sync_bottom_hud(
        self,
        active_strip: Optional[StripItem],
        active_mosaic: Optional[MosaicItem],
        active_summary: Optional[SummarySlot] = None,
        active_bento: Optional[BentoSlot] = None,
    ) -> None:
        # Grid HUD
        idx = self._selected_strip_idx
        has_sel = idx is not None and 0 <= idx < self._grid_settings.strip_count
        self._hud_strip_lbl.setText(
            tr("hud_strip", num=idx + 1) if has_sel else tr("hud_no_strip")
        )
        self._hud_add_btn.setEnabled(has_sel)
        self._hud_add_btn.setText(
            tr("hud_change_img") if active_strip and active_strip.image else tr("hud_choose_img")
        )
        self._hud_left_btn.setEnabled(has_sel and idx > 0)
        self._hud_right_btn.setEnabled(has_sel and idx < self._grid_settings.strip_count - 1)
        has_img = bool(active_strip and active_strip.image)
        self._hud_reset_btn.setEnabled(has_img)
        self._hud_clear_btn.setEnabled(has_img)

        # Mosaic HUD
        if active_mosaic is not None:
            self._hud_mosaic_lbl.setText(active_mosaic.label or active_mosaic.image.name)
            self._hud_mosaic_lasso_btn.setEnabled(True)
            self._hud_mosaic_draw_expand_btn.setEnabled(True)
            self._hud_mosaic_del_btn.setEnabled(True)
        else:
            self._hud_mosaic_lbl.setText(tr("hud_mosaic_none"))
            self._hud_mosaic_lasso_btn.setEnabled(False)
            self._hud_mosaic_draw_expand_btn.setChecked(False)
            self._hud_mosaic_draw_expand_btn.setEnabled(False)
            self._hud_mosaic_del_btn.setEnabled(False)
        self._hud_mosaic_shuffle_btn.setEnabled(len(self._mosaic_items) > 0)
        self._hud_mosaic_expand_btn.setVisible(
            self._expansion_proposal is not None
            and not self._is_mosaic_expanded
            and len(self._mosaic_items) > 0
        )

        # Summary HUD
        s_idx = self._selected_summary_idx
        has_sum = s_idx is not None and 0 <= s_idx < self._summary_settings.slot_count
        self._hud_sum_lbl.setText(
            f"#{self._summary_slots[s_idx].number_text}" if has_sum else tr("hud_no_strip")
        )
        self._hud_sum_add_btn.setEnabled(has_sum)
        self._hud_sum_add_btn.setText(
            tr("hud_change_img") if active_summary and active_summary.image else tr("hud_choose_img")
        )
        self._hud_sum_left_btn.setEnabled(has_sum and s_idx > 0)
        self._hud_sum_right_btn.setEnabled(has_sum and s_idx < self._summary_settings.slot_count - 1)
        self._hud_sum_flip_btn.setEnabled(has_sum)
        has_sum_img = bool(active_summary and active_summary.image)
        self._hud_sum_reset_btn.setEnabled(has_sum_img)
        self._hud_sum_clear_btn.setEnabled(has_sum_img)

        # Bento HUD
        b_n = active_bento_slot_count(self._bento_settings)
        b_idx = self._selected_bento_idx
        has_b = b_idx is not None and 0 <= b_idx < b_n
        self._hud_bento_lbl.setText(
            tr("hud_bento_slot", num=b_idx + 1) if has_b else tr("hud_bento_none")
        )
        self._hud_bento_add_btn.setEnabled(has_b)
        self._hud_bento_add_btn.setText(
            tr("hud_change_img") if active_bento and active_bento.image else tr("hud_choose_img")
        )
        self._hud_bento_left_btn.setEnabled(has_b and b_idx > 0)
        self._hud_bento_right_btn.setEnabled(has_b and b_idx < b_n - 1)
        self._hud_bento_shuffle_btn.setVisible(self._bento_settings.style == "bento")
        has_b_img = bool(active_bento and active_bento.image)
        self._hud_bento_reset_btn.setEnabled(has_b_img)
        self._hud_bento_clear_btn.setEnabled(has_b_img)

        # Wrapped HUD
        if self._wrapped_settings.wechat_stitch:
            entries = get_wechat_strip_entries(
                self._wrapped_slides, self._wrapped_settings.active_strip_idx
            )
            n_e = len(entries)
            local_pos = next(
                (i for i, (gi, _s) in enumerate(entries) if gi == self._selected_wrapped_idx),
                0,
            )
            s_cur = self._wrapped_settings.active_strip_idx + 1
            s_tot = max(1, self._wrapped_settings.wechat_strip_count)
            self._hud_wrap_lbl.setText(
                f"#{s_cur}/{s_tot} · {local_pos + 1 if n_e else 0}/{n_e}"
            )
            self._hud_wrap_prev_btn.setEnabled(s_cur > 1)
            self._hud_wrap_next_btn.setEnabled(s_cur < s_tot)
        else:
            n_w = len(self._wrapped_slides)
            w_idx = max(0, min(n_w - 1, self._selected_wrapped_idx)) if n_w else 0
            self._hud_wrap_lbl.setText(f"{w_idx + 1} / {n_w}")
            self._hud_wrap_prev_btn.setEnabled(w_idx > 0)
            self._hud_wrap_next_btn.setEnabled(w_idx < n_w - 1)

    def set_initial_mode(self, mode: str) -> None:
        idx = {"grid": 0, "mosaic": 1, "summary": 2, "bento": 3, "wrapped": 4}.get(mode, 0)
        self._mode_group.blockSignals(True)
        btn = self._mode_group.button(idx)
        if btn is not None:
            btn.setChecked(True)
        self._mode_group.blockSignals(False)
        self._on_mode_switched(idx)

    # --- Mode & Zoom Handlers ---
    def _on_mode_switched(self, idx: int) -> None:
        self._mode = ("grid", "mosaic", "summary", "bento", "wrapped")[idx]
        if self._mode == "wrapped" and not self._wrapped_mode_prompted and self.isVisible():
            self._wrapped_mode_prompted = True
            mdlg = WrappedModeDialog(self)
            if mdlg.exec():
                self._wrapped_settings.wechat_stitch = mdlg.wechat_mode
        self._sync_all_views()
        self._on_zoom_fit()

    def _active_canvas(self):
        if self._mode == "grid":
            return self._strip_canvas
        if self._mode == "mosaic":
            return self._mosaic_canvas
        if self._mode == "summary":
            return self._summary_canvas
        if self._mode == "bento":
            return self._bento_canvas
        return self._wrapped_canvas

    def _on_zoom_in(self) -> None:
        self._active_canvas().zoom_in()

    def _on_zoom_out(self) -> None:
        self._active_canvas().zoom_out()

    def _on_zoom_fit(self) -> None:
        self._active_canvas().set_zoom_fit()

    def _on_zoom_scale_updated(self, scale: float) -> None:
        self._last_zoom_pct = max(1, round(scale * 100))
        self._zoom_fit_btn.setText(tr("fit_label", pct=self._last_zoom_pct))

    # --- Diagonal Grid Handlers ---
    def _on_grid_settings_changed(self, settings: GridSettings) -> None:
        self._grid_settings = settings
        self._sync_all_views()

    def _on_strip_selected(self, idx: int) -> None:
        self._selected_strip_idx = idx if idx >= 0 else None
        self._sync_all_views()

    def _on_canvas_strip_transform(
        self, idx: int, ox: float, oy: float, scale: float
    ) -> None:
        if 0 <= idx < len(self._strips):
            s = self._strips[idx]
            s.offset_x = clamp(ox, -1.5, 1.5)
            s.offset_y = clamp(oy, -1.5, 1.5)
            s.scale = clamp(scale, 0.2, 5.0)
            self._right_sidebar.set_selected_strip(idx, s)
            self._strip_canvas.set_state(
                self._grid_settings,
                self._strips,
                self._pixmaps,
                self._selected_strip_idx,
                self._watermark,
                self._logo_pixmap,
            )

    def _on_sidebar_strip_transform(
        self, idx: int, ox: float, oy: float, scale: float, rotation: float
    ) -> None:
        if self._mode == "summary":
            if 0 <= idx < len(self._summary_slots):
                s = self._summary_slots[idx]
                s.offset_x = ox
                s.offset_y = oy
                s.scale = scale
                s.rotation = rotation
                self._summary_canvas.set_state(
                    self._summary_settings,
                    self._summary_slots,
                    self._pixmaps,
                    self._selected_summary_idx,
                    self._watermark,
                    self._logo_pixmap,
                )
            return
        if self._mode == "bento":
            if 0 <= idx < len(self._bento_slots):
                s = self._bento_slots[idx]
                s.offset_x = ox
                s.offset_y = oy
                s.scale = scale
                s.rotation = rotation
                self._bento_canvas.set_state(
                    self._bento_settings,
                    self._bento_slots,
                    self._pixmaps,
                    self._selected_bento_idx,
                    self._watermark,
                    self._logo_pixmap,
                )
            return
        if 0 <= idx < len(self._strips):
            s = self._strips[idx]
            s.offset_x = ox
            s.offset_y = oy
            s.scale = scale
            s.rotation = rotation
            self._strip_canvas.set_state(
                self._grid_settings,
                self._strips,
                self._pixmaps,
                self._selected_strip_idx,
                self._watermark,
                self._logo_pixmap,
            )

    def _active_selected_photo_info(self) -> tuple[str, str]:
        """Returns (file_path, display_name) for the SINGLE currently selected photo across all 5 modes."""
        if self._mode == "grid":
            if self._selected_strip_idx is not None and 0 <= self._selected_strip_idx < len(self._strips):
                im = self._strips[self._selected_strip_idx].image
                if im is not None:
                    return im.file_path, im.name
        elif self._mode == "mosaic":
            if self._selected_mosaic_idx is not None and 0 <= self._selected_mosaic_idx < len(self._mosaic_items):
                it = self._mosaic_items[self._selected_mosaic_idx]
                return it.image.file_path, it.label or it.image.name
        elif self._mode == "summary":
            if self._selected_summary_idx is not None and 0 <= self._selected_summary_idx < len(self._summary_slots):
                im = self._summary_slots[self._selected_summary_idx].image
                if im is not None:
                    return im.file_path, im.name
        elif self._mode == "bento":
            if self._selected_bento_idx is not None and 0 <= self._selected_bento_idx < len(self._bento_slots):
                im = self._bento_slots[self._selected_bento_idx].image
                if im is not None:
                    return im.file_path, im.name
        elif self._mode == "wrapped":
            if 0 <= self._selected_wrapped_idx < len(self._wrapped_slides):
                sl = self._wrapped_slides[self._selected_wrapped_idx]
                if sl.template in ("cards", "grid_2x2", "before_after") and sl.cards:
                    cidx = self._selected_wrapped_card_idx if 0 <= self._selected_wrapped_card_idx < len(sl.cards) else 0
                    if sl.cards[cidx].image is not None:
                        return sl.cards[cidx].image.file_path, sl.cards[cidx].image.name
                elif sl.template == "mega_wall" and len(sl.wall_images) == 1:
                    return sl.wall_images[0].file_path, sl.wall_images[0].name
                elif sl.image is not None:
                    return sl.image.file_path, sl.image.name
        return "", ""

    def _store_preview_pixmap(self, file_path: str, raw_pix: QPixmap) -> QPixmap:
        self._raw_pixmaps[file_path] = raw_pix
        adj = self._adjustments_by_path.get(file_path)
        if adj is None or adj.is_identity():
            self._pixmaps[file_path] = raw_pix
        else:
            adj_qimg = apply_adjustments_qimage(raw_pix.toImage(), adj)
            self._pixmaps[file_path] = QPixmap.fromImage(adj_qimg)
        return self._pixmaps[file_path]

    def _on_adjustments_changed(self, adj: ColorAdjustments) -> None:
        fp, _ = self._active_selected_photo_info()
        if not fp:
            return
        self._adjustments_by_path[fp] = adj.copy()
        self._adjust_timer.start()

    def _apply_adjustments_to_previews(self) -> None:
        # Apply Lightroom-style adjustments ONLY to the selected photo (never the whole collage!)
        fp, _ = self._active_selected_photo_info()
        if fp and fp in self._raw_pixmaps:
            adj = self._adjustments_by_path.get(fp)
            raw = self._raw_pixmaps[fp]
            if adj is None or adj.is_identity():
                self._pixmaps[fp] = raw
            else:
                self._pixmaps[fp] = QPixmap.fromImage(apply_adjustments_qimage(raw.toImage(), adj))

            self._summary_canvas._qimages.pop(fp, None)
            self._bento_canvas._qimages.pop(fp, None)
            self._wrapped_canvas._qimages.pop(fp, None)

            if self._mode == "mosaic":
                for it in self._mosaic_items:
                    if it.image.file_path == fp:
                        self._rebuild_mosaic_cutout(it)

        self._sync_all_views()

    def _load_image_into_strip(self, strip_idx: int, path: str) -> None:
        try:
            meta, pixmap = load_image_with_preview(path)
            self._store_preview_pixmap(meta.file_path, pixmap)
            item = self._strips[strip_idx]
            item.image = meta
            item.reset_transform()
            self._selected_strip_idx = strip_idx
        except Exception as exc:
            QMessageBox.warning(self, tr("err_open_title"), str(exc))

    def _pick_image_for_strip(self, strip_idx: int) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dlg_pick_strip", num=strip_idx + 1),
            "",
            tr("dlg_filter_images"),
        )
        if path:
            self._load_image_into_strip(strip_idx, path)
            self._sync_all_views()

    def _pick_batch_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            tr("dlg_pick_batch"),
            "",
            tr("dlg_filter_images"),
        )
        if not paths:
            return
        count = self._grid_settings.strip_count
        empty_indices = [i for i in range(count) if self._strips[i].image is None]
        targets = empty_indices if empty_indices else list(range(count))
        for idx, p in zip(targets, paths):
            self._load_image_into_strip(idx, p)
        self._sync_all_views()

    def _on_files_dropped_on_strip(self, start_idx: int, paths: List[str]) -> None:
        count = self._grid_settings.strip_count
        for offset, p in enumerate(paths):
            target = start_idx + offset
            if target >= count:
                break
            self._load_image_into_strip(target, p)
        self._selected_strip_idx = start_idx
        self._sync_all_views()

    def _swap_strips(self, from_idx: int, to_idx: int) -> None:
        count = self._grid_settings.strip_count
        if from_idx == to_idx or not (0 <= from_idx < count) or not (0 <= to_idx < count):
            return
        self._strips[from_idx], self._strips[to_idx] = (
            self._strips[to_idx],
            self._strips[from_idx],
        )
        self._selected_strip_idx = to_idx
        self._sync_all_views()

    def _reset_strip(self, idx: int) -> None:
        if self._mode == "summary":
            self._reset_summary_slot(idx)
            return
        if self._mode == "bento":
            self._reset_bento_slot(idx)
            return
        if 0 <= idx < len(self._strips):
            self._strips[idx].reset_transform()
            self._sync_all_views()

    def _clear_strip(self, idx: int) -> None:
        if 0 <= idx < len(self._strips):
            self._strips[idx].image = None
            self._strips[idx].reset_transform()
            self._sync_all_views()

    # --- Nebula Mosaic Handlers ---
    def _ensure_mosaic_pil(self, file_path: str) -> Image.Image:
        if file_path not in self._mosaic_src_pils:
            pil = load_original_pil(file_path)
            if max(pil.size) > 1200:
                pil.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            self._mosaic_src_pils[file_path] = pil
        return self._mosaic_src_pils[file_path]

    def _rebuild_mosaic_cutout(self, item: MosaicItem) -> None:
        src_pil = self._ensure_mosaic_pil(item.image.file_path)
        adj = self._adjustments_by_path.get(item.image.file_path)
        if adj is not None and not adj.is_identity():
            src_pil = apply_adjustments_pil(src_pil, adj)
        self._mosaic_cutouts[item.item_id] = build_masked_cutout_qimage(
            src_pil, item, max_edge=850
        )

    def _pick_mosaic_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            tr("dlg_pick_mosaic"),
            "",
            tr("dlg_filter_images"),
        )
        if paths:
            self._add_mosaic_files(paths)

    def _add_mosaic_files(self, paths: List[str], prompt_lasso: bool = True) -> None:
        added_items: List[MosaicItem] = []
        total = len(paths)
        skip_remaining = False

        for idx_in_batch, p in enumerate(paths):
            try:
                meta, pixmap = load_image_with_preview(p)
                self._store_preview_pixmap(meta.file_path, pixmap)
                item = MosaicItem(
                    item_id=f"m-{int(time.time() * 1000)}-{len(self._mosaic_items)}-{idx_in_batch}",
                    image=meta,
                    label=Path(meta.name).stem,
                )

                # Prompt user to Lasso-crop each newly imported nebula by default
                if prompt_lasso and not skip_remaining:
                    show_intro = not self._lasso_intro_shown
                    if show_intro:
                        self._lasso_intro_shown = True
                    dlg = LassoMaskDialog(
                        item,
                        self,
                        batch_index=idx_in_batch + 1,
                        batch_total=total,
                        default_freehand=True,
                        show_intro_popup=show_intro,
                    )
                    res = dlg.exec()
                    if res == QDialog.DialogCode.Rejected:
                        # User cancelled this photo -> skip adding it
                        continue
                    if res == LassoMaskDialog.RESULT_SKIP_REST:
                        skip_remaining = True

                self._rebuild_mosaic_cutout(item)
                self._mosaic_items.append(item)
                added_items.append(item)
            except Exception as exc:
                QMessageBox.warning(self, tr("err_open_title"), str(exc))

        if added_items:
            self._selected_mosaic_idx = len(self._mosaic_items) - 1
            self._run_mosaic_auto_layout(preserve_sizes=len(self._mosaic_items) > len(added_items))
            self._sync_all_views()

    def _recompute_expansion_proposal(self) -> None:
        if not self._mosaic_items:
            self._expansion_proposal = None
            return
        w, h = get_mosaic_logical_dimensions(self._mosaic_settings)
        for it in self._mosaic_items:
            self._ensure_mosaic_pil(it.image.file_path)
        self._expansion_proposal = compute_expansion_proposal(
            self._mosaic_items,
            self._mosaic_cutouts,
            w,
            h,
            spacing_pct=self._mosaic_settings.spacing,
            src_pils=self._mosaic_src_pils,
        )

    def _on_manual_expand_lasso_drawn(self, idx: int, norm_pts: list) -> None:
        if not (0 <= idx < len(self._mosaic_items)):
            return
        it = self._mosaic_items[idx]
        w, h = get_mosaic_logical_dimensions(self._mosaic_settings)
        if apply_manual_lasso_expand(it, norm_pts, float(w), float(h)):
            self._rebuild_mosaic_cutout(it)
            self._is_mosaic_expanded = True
            save_mosaic_session(self._mosaic_settings, self._mosaic_items)
            self._sync_all_views()

    def _clear_all_expansions(self) -> None:
        if not self._is_mosaic_expanded:
            return
        for it in self._mosaic_items:
            it.clear_expansion()
            self._rebuild_mosaic_cutout(it)
        self._is_mosaic_expanded = False

    def _apply_mosaic_expansion(self) -> None:
        if self._expansion_proposal is None or not self._mosaic_items:
            return
        for it in self._mosaic_items:
            prop = self._expansion_proposal.per_item.get(it.item_id)
            if prop is None:
                continue
            if it.pre_expand_pose is None:
                it.pre_expand_pose = (it.pos_x, it.pos_y, it.scale)
            it.expanded_mask_box = prop.source_box
            it.expanded_mask_png = prop.mask_png
            it.pos_x = prop.new_pos_x
            it.pos_y = prop.new_pos_y
            it.scale = prop.new_scale
            self._rebuild_mosaic_cutout(it)
        self._is_mosaic_expanded = True
        save_mosaic_session(self._mosaic_settings, self._mosaic_items)
        self._sync_all_views()

    def _revert_mosaic_expansion(self) -> None:
        self._clear_all_expansions()
        self._recompute_expansion_proposal()
        save_mosaic_session(self._mosaic_settings, self._mosaic_items)
        self._sync_all_views()

    def _resolve_mosaic_hero_index(self) -> int:
        if not self._mosaic_items:
            return 0
        hid = self._mosaic_settings.hero_item_id
        for i, it in enumerate(self._mosaic_items):
            if it.item_id == hid:
                return i
        return 0

    def _set_mosaic_hero(self, idx: int) -> None:
        if not (0 <= idx < len(self._mosaic_items)):
            return
        self._mosaic_settings.hero_item_id = self._mosaic_items[idx].item_id
        self._mosaic_settings.layout_style = "hero"
        self._selected_mosaic_idx = idx
        self._run_mosaic_auto_layout(preserve_sizes=False)
        self._sync_all_views()

    def _redraw_mosaic_canvas_only(self) -> None:
        show_red = (
            self._mosaic_settings.preview_expand
            and not self._is_mosaic_expanded
            and self._expansion_proposal is not None
        )
        self._mosaic_canvas.set_state(
            self._mosaic_settings,
            self._mosaic_items,
            self._mosaic_cutouts,
            self._selected_mosaic_idx,
            self._watermark,
            self._logo_pixmap,
            expansion_overlay=self._expansion_proposal.overlay_qimage
            if self._expansion_proposal
            else None,
            show_expansion_overlay=show_red,
            pixmaps=self._pixmaps,
        )

    def _run_debounced_mosaic_relayout(self) -> None:
        if self._mosaic_items:
            self._run_mosaic_auto_layout(preserve_sizes=False)
        self._sync_all_views()

    def _run_debounced_mosaic_cutout(self) -> None:
        idx = self._pending_cutout_idx
        self._pending_cutout_idx = None
        if idx is not None and 0 <= idx < len(self._mosaic_items):
            self._rebuild_mosaic_cutout(self._mosaic_items[idx])
            self._redraw_mosaic_canvas_only()

    def _run_mosaic_auto_layout(self, preserve_sizes: bool = False) -> None:
        if not self._mosaic_items:
            self._expansion_proposal = None
            return
        self._clear_all_expansions()
        w, h = get_mosaic_logical_dimensions(self._mosaic_settings)
        apply_auto_layout(
            self._mosaic_items,
            float(w),
            float(h),
            style=self._mosaic_settings.layout_style,
            target_utilization=self._mosaic_settings.target_utilization,
            spacing_pct=self._mosaic_settings.spacing,
            seed=self._layout_seed,
            hero_index=self._resolve_mosaic_hero_index(),
            reserve_label_space=self._mosaic_settings.show_labels,
            cutouts=self._mosaic_cutouts,
            preserve_relative_sizes=preserve_sizes,
        )
        self._recompute_expansion_proposal()
        save_mosaic_session(self._mosaic_settings, self._mosaic_items)

    def _shuffle_mosaic_layout(self) -> None:
        self._layout_seed += 1
        self._run_mosaic_auto_layout(preserve_sizes=False)
        self._sync_all_views()

    def _on_mosaic_settings_changed(self, settings: MosaicSettings) -> None:
        instant_relayout = (
            settings.layout_style != self._mosaic_settings.layout_style
            or settings.aspect_preset != self._mosaic_settings.aspect_preset
            or settings.orientation != self._mosaic_settings.orientation
            or settings.show_labels != self._mosaic_settings.show_labels
        )
        slider_relayout = (
            settings.target_utilization != self._mosaic_settings.target_utilization
            or settings.spacing != self._mosaic_settings.spacing
        )
        self._mosaic_settings = settings
        if instant_relayout and self._mosaic_items:
            self._mosaic_relayout_timer.stop()
            self._run_mosaic_auto_layout(preserve_sizes=False)
            self._sync_all_views()
        elif slider_relayout and self._mosaic_items:
            # Debounce heavy auto-layout + Voronoi packing while user drags slider!
            self._mosaic_relayout_timer.start()
        else:
            # Fast visual-only update (blur, dim, label size/opacity, carousel splits, preview toggle)
            self._mosaic_redraw_timer.start()

    def _on_mosaic_selected(self, idx: int) -> None:
        self._selected_mosaic_idx = idx if 0 <= idx < len(self._mosaic_items) else None
        self._sync_all_views()

    def _on_canvas_mosaic_transform(
        self, idx: int, px: float, py: float, scale: float, rot: float
    ) -> None:
        if 0 <= idx < len(self._mosaic_items):
            it = self._mosaic_items[idx]
            it.pos_x = px
            it.pos_y = py
            it.scale = scale
            it.rotation = rot
            is_hero = idx == self._resolve_mosaic_hero_index()
            self._right_sidebar.set_selected_mosaic(idx, it, len(self._mosaic_items), is_hero)
            self._redraw_mosaic_canvas_only()

    def _on_sidebar_mosaic_edit(self, idx: int, patch: dict) -> None:
        if not (0 <= idx < len(self._mosaic_items)):
            return
        it = self._mosaic_items[idx]
        need_mask_rebuild = (
            patch.get("feather") != it.feather or patch.get("black_cut") != it.black_cut
        )
        label_changed = patch.get("label") != it.label
        it.scale = patch["scale"]
        it.rotation = patch["rotation"]
        it.feather = patch["feather"]
        it.black_cut = patch["black_cut"]
        it.blend_mode = patch["blend_mode"]
        it.label = patch["label"]
        it.show_label = patch["show_label"]

        if need_mask_rebuild:
            self._pending_cutout_idx = idx
            self._mosaic_cutout_timer.start()
        else:
            # Debounce canvas redraw so typing Catalog Name or dragging scale/rot is 60fps instant!
            self._mosaic_redraw_timer.start()
        if label_changed:
            self._hud_mosaic_lbl.setText(it.label or it.image.name)

    def _open_lasso_dialog(self, idx: int) -> None:
        if not (0 <= idx < len(self._mosaic_items)):
            return
        it = self._mosaic_items[idx]
        if it.expanded_mask_box is not None:
            it.clear_expansion()
            self._is_mosaic_expanded = False
        dlg = LassoMaskDialog(it, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._rebuild_mosaic_cutout(it)
            self._recompute_expansion_proposal()
            self._sync_all_views()

    def _move_mosaic_layer(self, idx: int, delta: int) -> None:
        target = idx + delta
        if 0 <= idx < len(self._mosaic_items) and 0 <= target < len(self._mosaic_items):
            self._mosaic_items[idx], self._mosaic_items[target] = (
                self._mosaic_items[target],
                self._mosaic_items[idx],
            )
            self._selected_mosaic_idx = target
            self._sync_all_views()

    def _remove_mosaic_item(self, idx: int) -> None:
        if 0 <= idx < len(self._mosaic_items):
            removed = self._mosaic_items.pop(idx)
            self._mosaic_cutouts.pop(removed.item_id, None)
            if not self._mosaic_items:
                self._selected_mosaic_idx = None
                self._expansion_proposal = None
                self._is_mosaic_expanded = False
            else:
                self._selected_mosaic_idx = min(idx, len(self._mosaic_items) - 1)
                self._recompute_expansion_proposal()
            self._sync_all_views()

    # --- Year-End Summary (01..12) Handlers ---
    def _on_summary_settings_changed(self, settings: SummarySettings) -> None:
        self._summary_settings = settings
        self._sync_all_views()

    def _on_summary_slot_selected(self, idx: int) -> None:
        self._selected_summary_idx = idx if 0 <= idx < self._summary_settings.slot_count else None
        self._sync_all_views()

    def _on_canvas_summary_transform(self, idx: int, ox: float, oy: float, scale: float) -> None:
        if 0 <= idx < len(self._summary_slots):
            s = self._summary_slots[idx]
            s.offset_x = ox
            s.offset_y = oy
            s.scale = scale
            self._right_sidebar.set_selected_strip(idx, s)  # type: ignore[arg-type]
            self._summary_canvas.set_state(
                self._summary_settings,
                self._summary_slots,
                self._pixmaps,
                self._selected_summary_idx,
                self._watermark,
                self._logo_pixmap,
            )

    def _load_image_into_summary_slot(self, idx: int, path: str) -> None:
        try:
            meta, pixmap = load_image_with_preview(path)
            self._store_preview_pixmap(meta.file_path, pixmap)
            slot = self._summary_slots[idx]
            slot.image = meta
            slot.reset_transform()
            self._selected_summary_idx = idx
        except Exception as exc:
            QMessageBox.warning(self, tr("err_open_title"), str(exc))

    def _pick_image_for_summary_slot(self, idx: int) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dlg_pick_strip", num=idx + 1),
            "",
            tr("dlg_filter_images"),
        )
        if path:
            self._load_image_into_summary_slot(idx, path)
            self._sync_all_views()

    def _pick_batch_summary_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            tr("dlg_pick_batch"),
            "",
            tr("dlg_filter_images"),
        )
        if not paths:
            return
        count = self._summary_settings.slot_count
        empty_indices = [i for i in range(count) if self._summary_slots[i].image is None]
        targets = empty_indices if empty_indices else list(range(count))
        for idx, p in zip(targets, paths):
            self._load_image_into_summary_slot(idx, p)
        self._sync_all_views()

    def _on_files_dropped_on_summary(self, start_idx: int, paths: List[str]) -> None:
        count = self._summary_settings.slot_count
        for offset, p in enumerate(paths):
            target = start_idx + offset
            if target >= count:
                break
            self._load_image_into_summary_slot(target, p)
        self._selected_summary_idx = start_idx
        self._sync_all_views()

    def _flip_summary_slot(self, idx: int) -> None:
        if 0 <= idx < len(self._summary_slots):
            s = self._summary_slots[idx]
            s.number_side = "right" if s.number_side == "left" else "left"
            self._sync_all_views()

    def _swap_summary_slots(self, from_idx: int, to_idx: int) -> None:
        count = self._summary_settings.slot_count
        if from_idx == to_idx or not (0 <= from_idx < count) or not (0 <= to_idx < count):
            return
        a = self._summary_slots[from_idx]
        b = self._summary_slots[to_idx]
        # Swap images & transforms while keeping slot numbers (01, 02, ...) in order!
        a.image, b.image = b.image, a.image
        a.offset_x, b.offset_x = b.offset_x, a.offset_x
        a.offset_y, b.offset_y = b.offset_y, a.offset_y
        a.scale, b.scale = b.scale, a.scale
        a.rotation, b.rotation = b.rotation, a.rotation
        self._selected_summary_idx = to_idx
        self._sync_all_views()

    def _reset_summary_slot(self, idx: int) -> None:
        if 0 <= idx < len(self._summary_slots):
            self._summary_slots[idx].reset_transform()
            self._sync_all_views()

    def _clear_summary_slot(self, idx: int) -> None:
        if 0 <= idx < len(self._summary_slots):
            self._summary_slots[idx].image = None
            self._summary_slots[idx].reset_transform()
            self._sync_all_views()

    # --- Classic / Bento Grid Handlers ---
    def _on_bento_settings_changed(self, settings: BentoSettings) -> None:
        self._bento_settings = settings
        self._sync_all_views()

    def _shuffle_bento_layout(self) -> None:
        self._bento_settings.bento_seed += 1
        self._sync_all_views()

    def _on_bento_slot_selected(self, idx: int) -> None:
        b_n = active_bento_slot_count(self._bento_settings)
        self._selected_bento_idx = idx if 0 <= idx < b_n else None
        self._sync_all_views()

    def _on_canvas_bento_transform(self, idx: int, ox: float, oy: float, scale: float) -> None:
        if 0 <= idx < len(self._bento_slots):
            s = self._bento_slots[idx]
            s.offset_x = ox
            s.offset_y = oy
            s.scale = scale
            self._right_sidebar.set_selected_strip(idx, s)  # type: ignore[arg-type]
            self._bento_canvas.set_state(
                self._bento_settings,
                self._bento_slots,
                self._pixmaps,
                self._selected_bento_idx,
                self._watermark,
                self._logo_pixmap,
            )

    def _load_image_into_bento_slot(self, idx: int, path: str) -> None:
        try:
            meta, pixmap = load_image_with_preview(path)
            self._store_preview_pixmap(meta.file_path, pixmap)
            slot = self._bento_slots[idx]
            slot.image = meta
            slot.reset_transform()
            self._selected_bento_idx = idx
        except Exception as exc:
            QMessageBox.warning(self, tr("err_open_title"), str(exc))

    def _pick_image_for_bento_slot(self, idx: int) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dlg_pick_strip", num=idx + 1),
            "",
            tr("dlg_filter_images"),
        )
        if path:
            self._load_image_into_bento_slot(idx, path)
            self._sync_all_views()

    def _pick_batch_bento_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            tr("dlg_pick_batch"),
            "",
            tr("dlg_filter_images"),
        )
        if not paths:
            return
        count = active_bento_slot_count(self._bento_settings)
        empty_indices = [i for i in range(count) if self._bento_slots[i].image is None]
        targets = empty_indices if empty_indices else list(range(count))
        for idx, p in zip(targets, paths):
            self._load_image_into_bento_slot(idx, p)
        self._sync_all_views()

    def _on_files_dropped_on_bento(self, start_idx: int, paths: List[str]) -> None:
        count = active_bento_slot_count(self._bento_settings)
        for offset, p in enumerate(paths):
            target = start_idx + offset
            if target >= count:
                break
            self._load_image_into_bento_slot(target, p)
        self._selected_bento_idx = start_idx
        self._sync_all_views()

    def _swap_bento_slots(self, from_idx: int, to_idx: int) -> None:
        count = active_bento_slot_count(self._bento_settings)
        if from_idx == to_idx or not (0 <= from_idx < count) or not (0 <= to_idx < count):
            return
        self._bento_slots[from_idx], self._bento_slots[to_idx] = (
            self._bento_slots[to_idx],
            self._bento_slots[from_idx],
        )
        self._selected_bento_idx = to_idx
        self._sync_all_views()

    def _reset_bento_slot(self, idx: int) -> None:
        if 0 <= idx < len(self._bento_slots):
            self._bento_slots[idx].reset_transform()
            self._sync_all_views()

    def _clear_bento_slot(self, idx: int) -> None:
        if 0 <= idx < len(self._bento_slots):
            self._bento_slots[idx].image = None
            self._bento_slots[idx].reset_transform()
            self._sync_all_views()

    # --- Astro Wrapped Multi-Slide Handlers ---
    def _redraw_wrapped_canvas_only(self) -> None:
        self._wrapped_canvas.set_state(
            self._wrapped_settings,
            self._wrapped_slides,
            self._pixmaps,
            self._selected_wrapped_idx,
        )

    def _on_wrapped_deck_changed(self, settings: WrappedDeckSettings) -> None:
        old_kicker = self._wrapped_settings.global_kicker
        old_wechat = self._wrapped_settings.wechat_stitch
        self._wrapped_settings = settings
        if settings.global_kicker != old_kicker:
            for sl in self._wrapped_slides:
                if sl.kicker == old_kicker or not sl.kicker:
                    sl.kicker = settings.global_kicker
        if settings.wechat_stitch != old_wechat:
            if settings.wechat_stitch:
                entries = get_wechat_strip_entries(
                    self._wrapped_slides, self._wrapped_settings.active_strip_idx
                )
                self._selected_wrapped_idx = entries[0][0] if entries else -1
            elif self._wrapped_slides and self._selected_wrapped_idx < 0:
                self._selected_wrapped_idx = 0
            self._sync_all_views()
            return
        self._wrapped_redraw_timer.start()

    def _on_hud_wrap_prev(self) -> None:
        if self._wrapped_settings.wechat_stitch:
            self._on_wechat_strip_selected(max(0, self._wrapped_settings.active_strip_idx - 1))
        else:
            self._on_wrapped_slide_selected(max(0, self._selected_wrapped_idx - 1))

    def _on_hud_wrap_next(self) -> None:
        if self._wrapped_settings.wechat_stitch:
            self._on_wechat_strip_selected(
                min(self._wrapped_settings.wechat_strip_count - 1, self._wrapped_settings.active_strip_idx + 1)
            )
        else:
            self._on_wrapped_slide_selected(
                min(len(self._wrapped_slides) - 1, self._selected_wrapped_idx + 1)
            )

    def _on_wechat_strip_selected(self, strip_idx: int) -> None:
        n_strips = max(1, int(self._wrapped_settings.wechat_strip_count))
        self._wrapped_settings.active_strip_idx = max(0, min(n_strips - 1, strip_idx))
        entries = get_wechat_strip_entries(
            self._wrapped_slides, self._wrapped_settings.active_strip_idx
        )
        self._selected_wrapped_idx = entries[0][0] if entries else -1
        self._selected_wrapped_card_idx = -1
        self._sync_all_views()

    def _add_wechat_strip(self) -> None:
        if self._wrapped_settings.wechat_strip_count >= 10:
            return
        self._wrapped_settings.wechat_strip_count += 1
        self._wrapped_settings.active_strip_idx = self._wrapped_settings.wechat_strip_count - 1
        self._selected_wrapped_idx = -1
        self._selected_wrapped_card_idx = -1
        self._sync_all_views()

    def _delete_wechat_strip(self, strip_idx: int) -> None:
        if self._wrapped_settings.wechat_strip_count <= 1:
            return
        # Remove slides belonging to this strip, and shift higher strip indices down by 1
        self._wrapped_slides = [
            s for s in self._wrapped_slides if s.strip_index != strip_idx
        ]
        for s in self._wrapped_slides:
            if s.strip_index > strip_idx:
                s.strip_index -= 1
        self._wrapped_settings.wechat_strip_count -= 1
        self._wrapped_settings.active_strip_idx = min(
            strip_idx, self._wrapped_settings.wechat_strip_count - 1
        )
        entries = get_wechat_strip_entries(
            self._wrapped_slides, self._wrapped_settings.active_strip_idx
        )
        self._selected_wrapped_idx = entries[0][0] if entries else -1
        self._selected_wrapped_card_idx = -1
        self._sync_all_views()

    def _prompt_add_wrapped_slide(self) -> None:
        dlg = WrappedPresetPickerDialog(self)
        if dlg.exec() and dlg.selected_preset_id:
            self._add_wrapped_slide_preset(dlg.selected_preset_id)

    def _on_wrapped_card_clicked(self, card_idx: int) -> None:
        self._selected_wrapped_card_idx = card_idx
        act_fp, act_name = self._active_selected_photo_info()
        act_adj = self._adjustments_by_path.get(act_fp, ColorAdjustments()) if act_fp else ColorAdjustments()
        self._right_sidebar.set_adjustments_state(act_adj, act_name)

    def _on_wrapped_slide_selected(self, idx: int) -> None:
        if 0 <= idx < len(self._wrapped_slides):
            self._selected_wrapped_idx = idx
            self._selected_wrapped_card_idx = -1
            self._sync_all_views()

    def _add_wrapped_slide_preset(self, preset_id: str) -> None:
        new_sl = create_slide_from_preset(preset_id, self._wrapped_settings.global_kicker)
        if self._wrapped_settings.wechat_stitch:
            new_sl.strip_index = self._wrapped_settings.active_strip_idx
        self._wrapped_slides.append(new_sl)
        self._selected_wrapped_idx = len(self._wrapped_slides) - 1
        self._sync_all_views()

        if preset_id == "mega_wall":
            box = QMessageBox(self)
            box.setWindowTitle(tr("wrapped_wall_tip_title"))
            box.setText(tr("wrapped_wall_tip_msg"))
            b_slice = box.addButton(tr("mode_grid"), QMessageBox.ButtonRole.ActionRole)
            b_mosaic = box.addButton(tr("mode_mosaic"), QMessageBox.ButtonRole.ActionRole)
            b_bento = box.addButton(tr("mode_bento"), QMessageBox.ButtonRole.ActionRole)
            b_stay = box.addButton(tr("wrapped_wall_stay"), QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked == b_slice:
                self.set_initial_mode("grid")
            elif clicked == b_mosaic:
                self.set_initial_mode("mosaic")
            elif clicked == b_bento:
                self.set_initial_mode("bento")
            elif clicked == b_stay:
                cbox = QMessageBox(self)
                cbox.setWindowTitle(tr("wrapped_wall_choice_title"))
                cbox.setText(tr("wrapped_wall_choice_msg"))
                b_one = cbox.addButton(tr("wrapped_wall_1_photo"), QMessageBox.ButtonRole.AcceptRole)
                b_batch = cbox.addButton(tr("wrapped_wall_bento_batch"), QMessageBox.ButtonRole.ActionRole)
                cbox.exec()
                if cbox.clickedButton() == b_one:
                    path, _ = QFileDialog.getOpenFileName(
                        self, tr("dlg_pick_strip", num=1), "", tr("dlg_filter_images")
                    )
                    if path:
                        new_sl.wall_bento = False
                        self._on_files_dropped_on_wrapped(-1, [path])
                elif cbox.clickedButton() == b_batch:
                    new_sl.wall_bento = True
                    self._pick_wrapped_wall_photos(self._selected_wrapped_idx)

    def _duplicate_wrapped_slide(self, idx: int) -> None:
        if 0 <= idx < len(self._wrapped_slides):
            dup = copy.deepcopy(self._wrapped_slides[idx])
            dup.slide_id = f"ws-{int(time.time() * 1000)}-dup"
            self._wrapped_slides.insert(idx + 1, dup)
            self._selected_wrapped_idx = idx + 1
            self._sync_all_views()

    def _swap_wrapped_slides(self, i: int, j: int) -> None:
        n = len(self._wrapped_slides)
        if i != j and 0 <= i < n and 0 <= j < n:
            self._wrapped_slides[i], self._wrapped_slides[j] = (
                self._wrapped_slides[j],
                self._wrapped_slides[i],
            )
            self._selected_wrapped_idx = j
            self._sync_all_views()

    def _delete_wrapped_slide(self, idx: int) -> None:
        if 0 <= idx < len(self._wrapped_slides) and (
            len(self._wrapped_slides) > 1 or self._wrapped_settings.wechat_stitch
        ):
            self._wrapped_slides.pop(idx)
            if self._wrapped_settings.wechat_stitch:
                entries = get_wechat_strip_entries(
                    self._wrapped_slides, self._wrapped_settings.active_strip_idx
                )
                self._selected_wrapped_idx = entries[0][0] if entries else -1
            else:
                self._selected_wrapped_idx = (
                    min(idx, len(self._wrapped_slides) - 1) if self._wrapped_slides else -1
                )
            self._sync_all_views()

    def _on_wrapped_slide_edited(self, idx: int, slide: WrappedSlide) -> None:
        if 0 <= idx < len(self._wrapped_slides):
            self._wrapped_slides[idx] = slide
            self._wrapped_redraw_timer.start()

    def _on_canvas_wrapped_transform(self, card_idx: int, ox: float, oy: float, scale: float) -> None:
        if not (0 <= self._selected_wrapped_idx < len(self._wrapped_slides)):
            return
        sl = self._wrapped_slides[self._selected_wrapped_idx]
        if card_idx >= 0 and card_idx < len(sl.cards):
            sl.cards[card_idx].offset_x = ox
            sl.cards[card_idx].offset_y = oy
            sl.cards[card_idx].scale = scale
        else:
            sl.offset_x = ox
            sl.offset_y = oy
            sl.scale = scale
        self._redraw_wrapped_canvas_only()

    def _on_canvas_wrapped_loupe_moved(self, kind: str, nx: float, ny: float) -> None:
        if not (0 <= self._selected_wrapped_idx < len(self._wrapped_slides)):
            return
        sl = self._wrapped_slides[self._selected_wrapped_idx]
        if kind == "target":
            sl.loupe_target_x = nx
            sl.loupe_target_y = ny
        else:
            sl.loupe_pos_x = nx
            sl.loupe_pos_y = ny
        self._redraw_wrapped_canvas_only()

    def _reset_wrapped_slide_photo(self) -> None:
        if 0 <= self._selected_wrapped_idx < len(self._wrapped_slides):
            sl = self._wrapped_slides[self._selected_wrapped_idx]
            sl.reset_transform()
            for c in sl.cards:
                c.reset_transform()
            self._redraw_wrapped_canvas_only()

    def _pick_wrapped_photo(self, slide_idx: int, card_idx: int) -> None:
        if not (0 <= slide_idx < len(self._wrapped_slides)):
            return
        sl = self._wrapped_slides[slide_idx]
        if sl.template == "mega_wall":
            self._pick_wrapped_wall_photos(slide_idx)
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dlg_pick_strip", num=slide_idx + 1), "", tr("dlg_filter_images")
        )
        if not path:
            return
        self._on_files_dropped_on_wrapped(card_idx, [path])

    def _pick_wrapped_gear_png(self, slide_idx: int, card_idx: int) -> None:
        if not (0 <= slide_idx < len(self._wrapped_slides)):
            return
        sl = self._wrapped_slides[slide_idx]
        if not (0 <= card_idx < len(sl.cards)):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dlg_pick_logo"), "", tr("dlg_filter_logo")
        )
        if path:
            try:
                _m, pix = load_image_with_preview(path)
                self._raw_pixmaps[path] = pix
                self._pixmaps[path] = pix
                sl.cards[card_idx].gear_png_path = path
                self._sync_all_views()
            except Exception as exc:
                QMessageBox.warning(self, tr("err_open_title"), str(exc))

    def _pick_wrapped_wall_photos(self, slide_idx: int) -> None:
        if not (0 <= slide_idx < len(self._wrapped_slides)):
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("dlg_pick_batch"), "", tr("dlg_filter_images")
        )
        if paths:
            self._on_files_dropped_on_wrapped(-1, paths)

    def _on_files_dropped_on_wrapped(self, card_idx: int, paths: List[str]) -> None:
        if not (0 <= self._selected_wrapped_idx < len(self._wrapped_slides)) or not paths:
            return
        sl = self._wrapped_slides[self._selected_wrapped_idx]
        try:
            if sl.template == "mega_wall":
                for p in paths:
                    meta, pix = load_image_with_preview(p)
                    self._store_preview_pixmap(meta.file_path, pix)
                    sl.wall_images.append(meta)
            elif sl.template in ("cards", "grid_2x2", "before_after") and sl.cards:
                start = card_idx if 0 <= card_idx < len(sl.cards) else 0
                for off, p in enumerate(paths):
                    if start + off >= len(sl.cards):
                        break
                    meta, pix = load_image_with_preview(p)
                    self._store_preview_pixmap(meta.file_path, pix)
                    sl.cards[start + off].image = meta
                    sl.cards[start + off].reset_transform()
            else:
                meta, pix = load_image_with_preview(paths[0])
                self._store_preview_pixmap(meta.file_path, pix)
                sl.image = meta
                sl.reset_transform()
            self._sync_all_views()
        except Exception as exc:
            QMessageBox.warning(self, tr("err_open_title"), str(exc))

    # --- Watermark & Presets Handlers ---
    def _on_watermark_changed(self, cfg: WatermarkConfig) -> None:
        if not cfg.logo_path:
            self._logo_pixmap = None
        elif cfg.logo_path != self._watermark.logo_path or self._logo_pixmap is None:
            self._logo_pixmap = load_logo_pixmap(cfg.logo_path)
        self._watermark = cfg
        save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)
        self._sync_all_views()

    def _on_save_preset(self, name: str) -> None:
        copy_cfg = WatermarkConfig.from_dict(self._watermark.to_dict())
        copy_cfg.enabled = True
        self._presets.insert(
            0, WatermarkPreset(preset_id=f"wm-{int(time.time() * 1000)}", name=name, config=copy_cfg)
        )
        save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)
        self._right_sidebar.set_watermark_state(self._watermark, self._presets)

    def _on_apply_preset(self, preset_id: str) -> None:
        for p in self._presets:
            if p.preset_id == preset_id:
                applied = WatermarkConfig.from_dict(p.config.to_dict())
                applied.enabled = True
                if applied.logo_path != self._watermark.logo_path or self._logo_pixmap is None:
                    self._logo_pixmap = load_logo_pixmap(applied.logo_path)
                self._watermark = applied
                save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)
                self._sync_all_views()
                break

    def _on_delete_preset(self, preset_id: str) -> None:
        self._presets = [p for p in self._presets if p.preset_id != preset_id]
        save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)
        self._right_sidebar.set_watermark_state(self._watermark, self._presets)

    def _on_watermark_dragged(self, nx: float, ny: float) -> None:
        self._watermark.anchor = "custom"
        self._watermark.custom_x = nx
        self._watermark.custom_y = ny
        save_app_config(self._watermark, self._presets, get_language(), self._ui_theme)
        self._sync_all_views()

    # --- Export (clean: Watermark & WeChat strips are configured directly in workspace) ---
    def _open_export_dialog(self) -> None:
        dlg = ExportDialog(
            mode=self._mode,
            grid_settings=self._grid_settings,
            strips=self._strips,
            mosaic_settings=self._mosaic_settings,
            mosaic_items=self._mosaic_items,
            summary_settings=self._summary_settings,
            summary_slots=self._summary_slots,
            bento_settings=self._bento_settings,
            bento_slots=self._bento_slots,
            wrapped_settings=self._wrapped_settings,
            wrapped_slides=self._wrapped_slides,
            adjustments_by_path=self._adjustments_by_path,
            watermark=self._watermark,
            logo_pixmap=self._logo_pixmap,
            parent=self,
        )
        dlg.exec()
