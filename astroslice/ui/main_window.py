from __future__ import annotations

import time
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QPixmap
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
from ..geometry import clamp, compute_centered_crop_for_aspect
from ..i18n import SUPPORTED_LANGUAGES, get_language, get_language_badge, set_language, tr
from ..image_utils import load_image_with_preview, load_logo_pixmap
from ..models import (
    CropRect,
    GridSettings,
    LoadedImage,
    StripItem,
    WatermarkConfig,
    WatermarkPreset,
)
from ..paths import resource_path
from ..storage import load_app_config, save_app_config
from ..updater import UpdateCheckerThread
from .crop_canvas import CropCanvasView
from .export_dialog import ExportDialog
from .left_sidebar import LeftSidebar
from .right_sidebar import RightSidebar
from .strip_canvas import StripCanvasView

MAX_STRIPS = 15


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.resize(1380, 860)
        self.setMinimumSize(1024, 680)

        # Load config & language (defaults to English 'en')
        self._watermark, self._presets, saved_lang = load_app_config()
        set_language(saved_lang)
        self._logo_pixmap: Optional[QPixmap] = load_logo_pixmap(self._watermark.logo_path)

        # App Icon
        icon_ico = resource_path("assets/icon.ico")
        icon_png = resource_path("assets/icon.png")
        if icon_ico.exists():
            self.setWindowIcon(QIcon(str(icon_ico)))
        elif icon_png.exists():
            self.setWindowIcon(QIcon(str(icon_png)))

        # Core Application State
        self._mode: str = "grid"
        self._grid_settings = GridSettings()
        self._strips: List[StripItem] = [
            StripItem(strip_id=f"strip-{i + 1}") for i in range(MAX_STRIPS)
        ]
        self._pixmaps: Dict[str, QPixmap] = {}
        self._selected_strip_idx: Optional[int] = 0

        self._single_image: Optional[LoadedImage] = None
        self._single_pixmap: Optional[QPixmap] = None
        self._crop_aspect: str = "free"
        self._crop_rect = CropRect()
        self._single_preview_mode: bool = False
        self._last_zoom_pct: int = 100

        # Update info
        self._update_info: Optional[tuple[str, str, str]] = None

        self._build_ui()
        self._connect_signals()
        self._retranslate_all()
        self._sync_all_views()

        # Start non-blocking GitHub Releases update check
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
        self._toggle_left_btn.setProperty("role", "ghost")
        self._toggle_left_btn.setCheckable(True)
        self._toggle_left_btn.setChecked(True)
        self._toggle_left_btn.setFixedSize(32, 30)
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
        brand_name.setStyleSheet("font-size: 14px; font-weight: 600; color: #f0f0f0;")
        tb.addWidget(logo_lbl)
        tb.addWidget(brand_name)

        # Subtle Update Badge (hidden until newer GitHub release is found)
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

        # Center Mode Switcher
        mode_wrap = QFrame()
        mode_wrap.setStyleSheet(
            "background-color: #121212; border: 1px solid #2b2b2b; border-radius: 8px;"
        )
        mw_lay = QHBoxLayout(mode_wrap)
        mw_lay.setContentsMargins(3, 3, 3, 3)
        mw_lay.setSpacing(3)

        self._btn_mode_grid = QPushButton()
        self._btn_mode_grid.setCheckable(True)
        self._btn_mode_grid.setChecked(True)
        self._btn_mode_single = QPushButton()
        self._btn_mode_single.setCheckable(True)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self._btn_mode_grid, 0)
        self._mode_group.addButton(self._btn_mode_single, 1)

        mw_lay.addWidget(self._btn_mode_grid)
        mw_lay.addWidget(self._btn_mode_single)
        tb.addWidget(mode_wrap)

        tb.addStretch()

        # Zoom Controls
        zoom_wrap = QFrame()
        zoom_wrap.setStyleSheet(
            "background-color: #121212; border: 1px solid #2b2b2b; border-radius: 8px;"
        )
        zw_lay = QHBoxLayout(zoom_wrap)
        zw_lay.setContentsMargins(3, 2, 3, 2)
        zw_lay.setSpacing(2)

        self._zoom_out_btn = QPushButton("−")
        self._zoom_out_btn.setProperty("role", "ghost")
        self._zoom_out_btn.setFixedSize(26, 26)

        self._zoom_fit_btn = QPushButton("Fit")
        self._zoom_fit_btn.setProperty("role", "ghost")
        self._zoom_fit_btn.setMinimumWidth(72)

        self._zoom_in_btn = QPushButton("+")
        self._zoom_in_btn.setProperty("role", "ghost")
        self._zoom_in_btn.setFixedSize(26, 26)

        zw_lay.addWidget(self._zoom_out_btn)
        zw_lay.addWidget(self._zoom_fit_btn)
        zw_lay.addWidget(self._zoom_in_btn)
        tb.addWidget(zoom_wrap)

        # Prominent Language Switcher Button (🌐 EN ▾)
        self._lang_btn = QPushButton()
        self._lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lang_btn.setStyleSheet(
            "QPushButton { background-color: #202020; color: #ececec; "
            "border: 1px solid #3a3a3a; border-radius: 6px; "
            "padding: 5px 10px; font-weight: 600; font-size: 12px; }"
            "QPushButton:hover { background-color: #2c2c2c; border-color: #606060; }"
        )
        self._lang_menu = QMenu(self)
        self._lang_menu.setStyleSheet(
            "QMenu { background-color: #1e1e1e; color: #e5e5e5; "
            "border: 1px solid #3a3a3a; padding: 4px; }"
            "QMenu::item { padding: 6px 18px; border-radius: 4px; }"
            "QMenu::item:selected { background-color: #333333; color: #ffffff; }"
        )
        self._lang_actions: Dict[str, QAction] = {}
        for code, display_name, _badge in SUPPORTED_LANGUAGES:
            act = QAction(display_name, self)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, c=code: self._switch_language(c))
            self._lang_menu.addAction(act)
            self._lang_actions[code] = act
        self._lang_btn.setMenu(self._lang_menu)
        tb.addWidget(self._lang_btn)

        # Export Primary Button
        self._export_btn = QPushButton()
        self._export_btn.setProperty("role", "primary")
        tb.addWidget(self._export_btn)

        self._toggle_right_btn = QPushButton("◨")
        self._toggle_right_btn.setProperty("role", "ghost")
        self._toggle_right_btn.setCheckable(True)
        self._toggle_right_btn.setChecked(True)
        self._toggle_right_btn.setFixedSize(32, 30)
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
        self._crop_canvas = CropCanvasView()
        self._canvas_stack.addWidget(self._strip_canvas)
        self._canvas_stack.addWidget(self._crop_canvas)
        center_col.addWidget(self._canvas_stack, 1)

        # Bottom Context Bar
        self._bottom_bar = QFrame()
        self._bottom_bar.setStyleSheet(
            "background-color: #161616; border-top: 1px solid #282828;"
        )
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

        # Bottom page 1: Single Crop / Preview Switch
        single_hud = QWidget()
        sh_lay = QHBoxLayout(single_hud)
        sh_lay.setContentsMargins(0, 0, 0, 0)
        sh_lay.setSpacing(8)
        sh_lay.addStretch()

        self._btn_crop_edit = QPushButton()
        self._btn_crop_edit.setCheckable(True)
        self._btn_crop_edit.setChecked(True)
        self._btn_crop_preview = QPushButton()
        self._btn_crop_preview.setCheckable(True)

        self._single_view_group = QButtonGroup(self)
        self._single_view_group.setExclusive(True)
        self._single_view_group.addButton(self._btn_crop_edit, 0)
        self._single_view_group.addButton(self._btn_crop_preview, 1)

        self._hud_crop_dims = QLabel("")
        self._hud_crop_dims.setProperty("role", "mono")

        sh_lay.addWidget(self._btn_crop_edit)
        sh_lay.addWidget(self._btn_crop_preview)
        sh_lay.addWidget(self._hud_crop_dims)
        sh_lay.addStretch()
        self._bottom_stack.addWidget(single_hud)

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

        self._strip_canvas.strip_selected.connect(self._on_strip_selected)
        self._strip_canvas.strip_transform_changed.connect(self._on_canvas_strip_transform)
        self._strip_canvas.files_dropped_on_strip.connect(self._on_files_dropped_on_strip)
        self._strip_canvas.watermark_moved.connect(self._on_watermark_dragged)
        self._strip_canvas.zoom_scale_changed.connect(self._on_zoom_scale_updated)

        self._crop_canvas.file_dropped.connect(self._load_single_image_path)
        self._crop_canvas.empty_clicked.connect(self._pick_single_image)
        self._crop_canvas.crop_changed.connect(self._on_crop_changed)
        self._crop_canvas.watermark_moved.connect(self._on_watermark_dragged)
        self._crop_canvas.zoom_scale_changed.connect(self._on_zoom_scale_updated)

        self._left_sidebar.grid_settings_changed.connect(self._on_grid_settings_changed)
        self._left_sidebar.strip_selected.connect(self._on_strip_selected)
        self._left_sidebar.strip_upload_requested.connect(self._pick_image_for_strip)
        self._left_sidebar.batch_upload_requested.connect(self._pick_batch_images)
        self._left_sidebar.strips_swapped.connect(self._swap_strips)
        self._left_sidebar.strip_cleared.connect(self._clear_strip)
        self._left_sidebar.single_upload_requested.connect(self._pick_single_image)
        self._left_sidebar.crop_aspect_changed.connect(self._on_crop_aspect_changed)
        self._left_sidebar.crop_reset_requested.connect(self._on_crop_reset)

        self._right_sidebar.strip_transform_edited.connect(self._on_sidebar_strip_transform)
        self._right_sidebar.strip_reset_requested.connect(self._reset_strip)
        wm = self._right_sidebar.watermark_panel
        wm.config_changed.connect(self._on_watermark_changed)
        wm.preset_saved.connect(self._on_save_preset)
        wm.preset_applied.connect(self._on_apply_preset)
        wm.preset_deleted.connect(self._on_delete_preset)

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
        self._single_view_group.idClicked.connect(self._on_single_view_toggled)

    # --- Localization ---
    def _switch_language(self, lang_code: str) -> None:
        set_language(lang_code)
        save_app_config(self._watermark, self._presets, get_language())
        self._retranslate_all()
        self._sync_all_views()

    def _retranslate_all(self) -> None:
        lang = get_language()
        self.setWindowTitle(tr("app_title"))

        self._toggle_left_btn.setToolTip(tr("toggle_left_tip"))
        self._toggle_right_btn.setToolTip(tr("toggle_right_tip"))
        self._btn_mode_grid.setText(tr("mode_grid"))
        self._btn_mode_single.setText(tr("mode_single"))
        self._zoom_in_btn.setToolTip(tr("zoom_in_tip"))
        self._zoom_out_btn.setToolTip(tr("zoom_out_tip"))
        self._zoom_fit_btn.setToolTip(tr("zoom_fit_tip"))
        self._zoom_fit_btn.setText(tr("fit_label", pct=self._last_zoom_pct))
        self._export_btn.setText(tr("export_btn"))

        self._lang_btn.setText(f"🌐 {get_language_badge(lang)}")
        self._lang_btn.setToolTip(tr("lang_tip"))
        for code, act in self._lang_actions.items():
            act.setChecked(code == lang)

        if self._update_info is not None:
            self._update_btn.setText(tr("update_badge", ver=self._update_info[0]))

        self._hud_left_btn.setText(tr("hud_move_left"))
        self._hud_right_btn.setText(tr("hud_move_right"))
        self._hud_reset_btn.setText(tr("reset_btn"))
        self._hud_clear_btn.setText(tr("hud_clear_img"))
        self._btn_crop_edit.setText(tr("hud_crop_edit"))
        self._btn_crop_preview.setText(tr("hud_crop_preview"))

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
        is_grid = self._mode == "grid"
        self._canvas_stack.setCurrentIndex(0 if is_grid else 1)
        self._bottom_stack.setCurrentIndex(0 if is_grid else 1)
        self._left_sidebar.set_mode(self._mode)
        self._right_sidebar.set_mode(self._mode)

        if (
            self._selected_strip_idx is not None
            and self._selected_strip_idx >= self._grid_settings.strip_count
        ):
            self._selected_strip_idx = self._grid_settings.strip_count - 1

        self._left_sidebar.set_grid_state(
            self._grid_settings, self._strips, self._pixmaps, self._selected_strip_idx
        )
        self._left_sidebar.set_single_state(
            self._single_image, self._crop_rect, self._crop_aspect
        )

        active_strip = (
            self._strips[self._selected_strip_idx]
            if self._selected_strip_idx is not None
            and 0 <= self._selected_strip_idx < self._grid_settings.strip_count
            else None
        )
        self._right_sidebar.set_selected_strip(self._selected_strip_idx, active_strip)
        self._right_sidebar.set_watermark_state(self._watermark, self._presets)

        if is_grid:
            self._strip_canvas.set_state(
                self._grid_settings,
                self._strips,
                self._pixmaps,
                self._selected_strip_idx,
                self._watermark,
                self._logo_pixmap,
            )
        else:
            self._crop_canvas.set_state(
                self._single_image,
                self._single_pixmap,
                self._crop_rect,
                self._crop_aspect,
                self._single_preview_mode,
                self._watermark,
                self._logo_pixmap,
            )

        self._sync_bottom_hud(active_strip)

        can_export = (
            any(s.image is not None for s in self._strips[: self._grid_settings.strip_count])
            if is_grid
            else self._single_image is not None
        )
        self._export_btn.setEnabled(can_export)

    def _sync_bottom_hud(self, active_strip: Optional[StripItem]) -> None:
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

        if self._single_image is not None:
            cw = round(self._crop_rect.width * self._single_image.natural_width)
            ch = round(self._crop_rect.height * self._single_image.natural_height)
            self._hud_crop_dims.setText(f"  {cw} × {ch} px")
            self._btn_crop_edit.setEnabled(True)
            self._btn_crop_preview.setEnabled(True)
        else:
            self._hud_crop_dims.setText("")
            self._btn_crop_edit.setEnabled(False)
            self._btn_crop_preview.setEnabled(False)

    # --- Handlers ---
    def _on_mode_switched(self, idx: int) -> None:
        self._mode = "grid" if idx == 0 else "single"
        self._sync_all_views()
        self._on_zoom_fit()

    def _on_zoom_in(self) -> None:
        if self._mode == "grid":
            self._strip_canvas.zoom_in()
        else:
            self._crop_canvas.zoom_in()

    def _on_zoom_out(self) -> None:
        if self._mode == "grid":
            self._strip_canvas.zoom_out()
        else:
            self._crop_canvas.zoom_out()

    def _on_zoom_fit(self) -> None:
        if self._mode == "grid":
            self._strip_canvas.set_zoom_fit()
        else:
            self._crop_canvas.set_zoom_fit()

    def _on_zoom_scale_updated(self, scale: float) -> None:
        self._last_zoom_pct = max(1, round(scale * 100))
        self._zoom_fit_btn.setText(tr("fit_label", pct=self._last_zoom_pct))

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

    def _load_image_into_strip(self, strip_idx: int, path: str) -> None:
        try:
            meta, pixmap = load_image_with_preview(path)
            self._pixmaps[meta.file_path] = pixmap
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
        if 0 <= idx < len(self._strips):
            self._strips[idx].reset_transform()
            self._sync_all_views()

    def _clear_strip(self, idx: int) -> None:
        if 0 <= idx < len(self._strips):
            self._strips[idx].image = None
            self._strips[idx].reset_transform()
            self._sync_all_views()

    # --- Single Image & Crop Handlers ---
    def _pick_single_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dlg_pick_single"),
            "",
            tr("dlg_filter_images"),
        )
        if path:
            self._load_single_image_path(path)

    def _load_single_image_path(self, path: str) -> None:
        try:
            meta, pixmap = load_image_with_preview(path)
            self._single_image = meta
            self._single_pixmap = pixmap
            self._crop_rect = compute_centered_crop_for_aspect(
                meta.natural_width, meta.natural_height, self._crop_aspect
            )
            self._single_preview_mode = False
            self._btn_crop_edit.setChecked(True)
            self._sync_all_views()
            self._crop_canvas.set_zoom_fit()
        except Exception as exc:
            QMessageBox.warning(self, tr("err_open_title"), str(exc))

    def _on_crop_aspect_changed(self, preset: str) -> None:
        self._crop_aspect = preset
        if self._single_image is not None:
            self._crop_rect = compute_centered_crop_for_aspect(
                self._single_image.natural_width,
                self._single_image.natural_height,
                preset,
            )
        self._single_preview_mode = False
        self._btn_crop_edit.setChecked(True)
        self._sync_all_views()

    def _on_crop_reset(self) -> None:
        self._crop_aspect = "free"
        self._crop_rect = CropRect(0.0, 0.0, 1.0, 1.0)
        self._sync_all_views()

    def _on_crop_changed(self, x: float, y: float, w: float, h: float) -> None:
        self._crop_rect = CropRect(x, y, w, h)
        self._left_sidebar.set_single_state(
            self._single_image, self._crop_rect, self._crop_aspect
        )
        self._sync_bottom_hud(None)
        self._crop_canvas.set_state(
            self._single_image,
            self._single_pixmap,
            self._crop_rect,
            self._crop_aspect,
            self._single_preview_mode,
            self._watermark,
            self._logo_pixmap,
        )

    def _on_single_view_toggled(self, idx: int) -> None:
        self._single_preview_mode = idx == 1
        self._sync_all_views()
        self._crop_canvas.set_zoom_fit()

    # --- Watermark & Presets Handlers ---
    def _on_watermark_changed(self, cfg: WatermarkConfig) -> None:
        if not cfg.logo_path:
            self._logo_pixmap = None
        elif cfg.logo_path != self._watermark.logo_path or self._logo_pixmap is None:
            self._logo_pixmap = load_logo_pixmap(cfg.logo_path)
        self._watermark = cfg
        save_app_config(self._watermark, self._presets, get_language())
        self._sync_all_views()

    def _on_watermark_dragged(self, nx: float, ny: float) -> None:
        self._watermark.anchor = "custom"
        self._watermark.custom_x = nx
        self._watermark.custom_y = ny
        save_app_config(self._watermark, self._presets, get_language())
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
        else:
            self._crop_canvas.set_state(
                self._single_image,
                self._single_pixmap,
                self._crop_rect,
                self._crop_aspect,
                self._single_preview_mode,
                self._watermark,
                self._logo_pixmap,
            )

    def _on_save_preset(self, name: str) -> None:
        copy_cfg = WatermarkConfig.from_dict(self._watermark.to_dict())
        copy_cfg.enabled = True
        preset = WatermarkPreset(
            preset_id=f"wm-{int(time.time() * 1000)}",
            name=name,
            config=copy_cfg,
        )
        self._presets.insert(0, preset)
        save_app_config(self._watermark, self._presets, get_language())
        self._right_sidebar.set_watermark_state(self._watermark, self._presets)

    def _on_apply_preset(self, preset_id: str) -> None:
        for p in self._presets:
            if p.preset_id == preset_id:
                applied = WatermarkConfig.from_dict(p.config.to_dict())
                applied.enabled = True
                if applied.logo_path != self._watermark.logo_path:
                    self._logo_pixmap = load_logo_pixmap(applied.logo_path)
                self._watermark = applied
                save_app_config(self._watermark, self._presets, get_language())
                self._sync_all_views()
                break

    def _on_delete_preset(self, preset_id: str) -> None:
        self._presets = [p for p in self._presets if p.preset_id != preset_id]
        save_app_config(self._watermark, self._presets, get_language())
        self._right_sidebar.set_watermark_state(self._watermark, self._presets)

    # --- Export ---
    def _open_export_dialog(self) -> None:
        dlg = ExportDialog(
            mode=self._mode,
            grid_settings=self._grid_settings,
            strips=self._strips,
            single_image=self._single_image,
            crop=self._crop_rect,
            watermark=self._watermark,
            logo_pixmap=self._logo_pixmap,
            parent=self,
        )
        dlg.exec()
