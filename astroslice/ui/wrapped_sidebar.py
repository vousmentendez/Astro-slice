from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFontComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..wrapped_models import (
    WrappedCardItem,
    WrappedDeckSettings,
    WrappedSlide,
    get_wechat_strip_entries,
)
from .canvas_size_widget import CanvasSizeWidget
from .widgets import ColorButton, SliderRow, make_divider
from .wrapped_preset_dialog import WrappedPresetPickerDialog


class WrappedSidebarPage(QWidget):
    """
    Complete Left Sidebar control page for the Astro Wrapped multi-slide studio:
    - Canvas Size (defaults to IG 4:5 portrait)
    - Global Kicker ("2026 Wrapped")
    - Deck Slide List (+ Add Slide from 14 Presets, Duplicate, Reorder, Delete)
    - Active Slide Editor: Theme (Dark/Light/Blur), Scrim (Gradient/Blur/None),
      Frame Zoom-Out Inset, Corner Radius, Typography, Magnifier Loupe controls,
      Cards + Gear PNG editor, and Mega Collage Wall batch photo uploader.
    """

    deck_settings_changed = Signal(object)  # WrappedDeckSettings
    strip_selected = Signal(int)  # WeChat strip_index (0, 1, 2, ...)
    strip_added = Signal()
    strip_deleted = Signal(int)  # WeChat strip_index
    slide_selected = Signal(int)
    slide_added_from_preset = Signal(str)  # preset_id
    slide_duplicated = Signal(int)
    slides_swapped = Signal(int, int)
    slide_deleted = Signal(int)
    slide_edited = Signal(int, object)  # idx, WrappedSlide
    slide_photo_upload_requested = Signal(int, int)  # slide_idx, card_idx (-1 = main)
    card_gear_upload_requested = Signal(int, int)  # slide_idx, card_idx
    wall_photos_upload_requested = Signal(int)  # slide_idx

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._deck_settings = WrappedDeckSettings()
        self._slides: List[WrappedSlide] = []
        self._selected_idx: int = 0
        self._syncing = False
        self._last_list_sig: Optional[tuple] = None
        self._last_strip_sig: Optional[tuple] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 18, 14)
        lay.setSpacing(10)

        self._sec_lbl = QLabel()
        self._sec_lbl.setProperty("role", "section")
        lay.addWidget(self._sec_lbl)

        # Single Slide vs Live WeChat Vertical Strip Mode Switcher
        vm_row = QHBoxLayout()
        vm_row.setSpacing(5)
        self._btn_view_single = QPushButton()
        self._btn_view_single.setCheckable(True)
        self._btn_view_wechat = QPushButton()
        self._btn_view_wechat.setCheckable(True)
        self._view_mode_group = QButtonGroup(self)
        self._view_mode_group.setExclusive(True)
        self._view_mode_group.addButton(self._btn_view_single, 0)
        self._view_mode_group.addButton(self._btn_view_wechat, 1)
        self._view_mode_group.idClicked.connect(self._on_view_mode_clicked)
        vm_row.addWidget(self._btn_view_single)
        vm_row.addWidget(self._btn_view_wechat)
        lay.addLayout(vm_row)

        # Flexible Multi-Strip WeChat Selector (Image 1, Image 2, Image 3, ... + Add Image)
        self._wc_strips_box = QWidget()
        wsb_lay = QVBoxLayout(self._wc_strips_box)
        wsb_lay.setContentsMargins(0, 2, 0, 2)
        wsb_lay.setSpacing(6)

        ws_hdr = QHBoxLayout()
        self._wc_strips_lbl = QLabel()
        self._wc_strips_lbl.setProperty("role", "section")
        self._wc_add_strip_btn = QPushButton()
        self._wc_add_strip_btn.setStyleSheet("font-size: 11px; padding: 3px 8px;")
        self._wc_add_strip_btn.clicked.connect(lambda: self.strip_added.emit())
        self._wc_del_strip_btn = QPushButton("✕")
        self._wc_del_strip_btn.setProperty("role", "icon-danger")
        self._wc_del_strip_btn.setFixedSize(24, 24)
        self._wc_del_strip_btn.clicked.connect(
            lambda: self.strip_deleted.emit(self._deck_settings.active_strip_idx)
        )
        ws_hdr.addWidget(self._wc_strips_lbl)
        ws_hdr.addStretch()
        ws_hdr.addWidget(self._wc_add_strip_btn)
        ws_hdr.addWidget(self._wc_del_strip_btn)
        wsb_lay.addLayout(ws_hdr)

        self._wc_strip_grid = QGridLayout()
        self._wc_strip_grid.setSpacing(5)
        wsb_lay.addLayout(self._wc_strip_grid)

        self._wc_strips_box.setVisible(self._deck_settings.wechat_stitch)
        lay.addWidget(self._wc_strips_box)

        self._size_widget = CanvasSizeWidget(
            self._deck_settings.aspect_preset,
            self._deck_settings.orientation,
            self._deck_settings.custom_width,
            self._deck_settings.custom_height,
        )
        self._size_widget.changed.connect(self._on_size_changed)
        lay.addWidget(self._size_widget)

        # Global Kicker ("2026 Wrapped")
        self._kicker_lbl = QLabel()
        self._kicker_lbl.setStyleSheet("color: #a3a3a3; font-size: 11px;")
        lay.addWidget(self._kicker_lbl)
        self._global_kicker_input = QLineEdit(self._deck_settings.global_kicker)
        self._global_kicker_input.textChanged.connect(self._on_global_kicker_changed)
        lay.addWidget(self._global_kicker_input)

        lay.addWidget(make_divider())

        # Deck Slides List Header + Visual Preset Gallery Popup
        sl_hdr = QHBoxLayout()
        self._slides_title = QLabel()
        self._slides_title.setProperty("role", "section")
        self._add_preset_btn = QPushButton()
        self._add_preset_btn.setProperty("role", "primary")
        self._add_preset_btn.clicked.connect(self._open_preset_picker)
        sl_hdr.addWidget(self._slides_title)
        sl_hdr.addStretch()
        sl_hdr.addWidget(self._add_preset_btn)
        lay.addLayout(sl_hdr)

        self._slide_list = QListWidget()
        self._slide_list.setStyleSheet("QListWidget::item { padding: 2px 3px; }")
        self._slide_list.setMinimumHeight(156)
        self._slide_list.setMaximumHeight(210)
        lay.addWidget(self._slide_list)

        lay.addWidget(make_divider())

        # Active Slide Theme (Dark / Light / Blur)
        self._theme_lbl = QLabel()
        self._theme_lbl.setStyleSheet("color: #a3a3a3;")
        lay.addWidget(self._theme_lbl)
        t_row = QHBoxLayout()
        t_row.setSpacing(5)
        self._btn_dark = QPushButton()
        self._btn_light = QPushButton()
        self._btn_blur = QPushButton()
        self._theme_group = QButtonGroup(self)
        self._theme_group.setExclusive(True)
        for idx, b in enumerate((self._btn_dark, self._btn_light, self._btn_blur)):
            b.setCheckable(True)
            self._theme_group.addButton(b, idx)
            t_row.addWidget(b)
        self._theme_group.idClicked.connect(self._on_theme_clicked)
        lay.addLayout(t_row)

        self._blur_box = QWidget()
        bb_lay = QVBoxLayout(self._blur_box)
        bb_lay.setContentsMargins(0, 0, 0, 0)
        bb_lay.setSpacing(6)
        self._bg_blur_slider = SliderRow(tr("bg_blur_amount"), 5, 100, 38, step=1, unit="%", default_val=38)
        self._bg_dim_slider = SliderRow(tr("bg_dim_amount"), 0, 85, 45, step=1, unit="%", default_val=45)
        self._bg_blur_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        self._bg_dim_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        bb_lay.addWidget(self._bg_blur_slider)
        bb_lay.addWidget(self._bg_dim_slider)
        self._blur_box.setVisible(False)
        lay.addWidget(self._blur_box)

        # Zoom-out Frame & Photo Zoom controls (customizable zoom level + frame W/H/Y!)
        self._photo_zoom_slider = SliderRow(tr("wrapped_photo_zoom"), 0.2, 5.0, 1.0, step=0.05, unit="×", default_val=1.0)
        self._photo_zoom_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._photo_zoom_slider)

        self._photo_rot_slider = SliderRow(tr("rotate_label"), -180, 180, 0, step=1, unit="°", default_val=0)
        self._photo_rot_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._photo_rot_slider)

        # Before / After Split Direction toggle
        self._split_box = QWidget()
        sp_lay = QHBoxLayout(self._split_box)
        sp_lay.setContentsMargins(0, 0, 0, 0)
        sp_lay.setSpacing(5)
        self._btn_split_lr = QPushButton()
        self._btn_split_tb = QPushButton()
        self._split_group = QButtonGroup(self)
        self._split_group.setExclusive(True)
        for idx, b in enumerate((self._btn_split_lr, self._btn_split_tb)):
            b.setCheckable(True)
            self._split_group.addButton(b, idx)
            sp_lay.addWidget(b)
        self._split_group.idClicked.connect(lambda _: self._emit_slide_edit())
        self._split_box.setVisible(False)
        lay.addWidget(self._split_box)

        self._frame_w_slider = SliderRow(tr("wrapped_frame_w"), 40, 100, 100, step=1, unit="%", default_val=100)
        self._frame_w_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._frame_w_slider)

        self._frame_h_slider = SliderRow(tr("wrapped_frame_h"), 30, 100, 100, step=1, unit="%", default_val=100)
        self._frame_h_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._frame_h_slider)

        self._frame_y_slider = SliderRow(tr("wrapped_frame_y"), -30, 30, 0, step=1, unit="%", default_val=0)
        self._frame_y_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._frame_y_slider)

        self._radius_slider = SliderRow(tr("wrapped_radius"), 0, 50, 24, step=1, unit="px", default_val=24)
        self._radius_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._radius_slider)

        # Text Backdrop Scrim (Black Gradient / Blur Strip / None)
        self._scrim_box = QWidget()
        sc_lay = QVBoxLayout(self._scrim_box)
        sc_lay.setContentsMargins(0, 0, 0, 0)
        sc_lay.setSpacing(6)
        self._scrim_lbl = QLabel()
        self._scrim_lbl.setStyleSheet("color: #a3a3a3;")
        sc_lay.addWidget(self._scrim_lbl)
        sr = QHBoxLayout()
        sr.setSpacing(4)
        self._btn_sc_grad = QPushButton()
        self._btn_sc_blur = QPushButton()
        self._btn_sc_none = QPushButton()
        self._scrim_group = QButtonGroup(self)
        self._scrim_group.setExclusive(True)
        for idx, b in enumerate((self._btn_sc_grad, self._btn_sc_blur, self._btn_sc_none)):
            b.setCheckable(True)
            b.setStyleSheet("padding: 4px 2px; font-size: 11px;")
            self._scrim_group.addButton(b, idx)
            sr.addWidget(b)
        self._scrim_group.idClicked.connect(self._on_scrim_clicked)
        sc_lay.addLayout(sr)
        self._scrim_op_slider = SliderRow(tr("wrapped_scrim_opacity"), 0, 100, 72, step=1, unit="%", default_val=72)
        self._scrim_h_slider = SliderRow(tr("wrapped_scrim_height"), 15, 70, 38, step=1, unit="%", default_val=38)
        self._scrim_op_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        self._scrim_h_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        sc_lay.addWidget(self._scrim_op_slider)
        sc_lay.addWidget(self._scrim_h_slider)
        lay.addWidget(self._scrim_box)

        lay.addWidget(make_divider())

        # Typography Editor
        self._show_kicker_chk = QCheckBox()
        self._show_kicker_chk.toggled.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._show_kicker_chk)

        self._label_input = QLineEdit()
        self._label_input.textChanged.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._label_input)

        self._headline_input = QLineEdit()
        self._headline_input.textChanged.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._headline_input)

        self._subtitle_input = QLineEdit()
        self._subtitle_input.textChanged.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._subtitle_input)

        self._font_combo = QFontComboBox()
        self._font_combo.currentFontChanged.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._font_combo)

        self._hl_size_slider = SliderRow(tr("wrapped_headline_size"), 36, 140, 84, step=2, unit="px", default_val=84)
        self._hl_size_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lay.addWidget(self._hl_size_slider)

        # Custom Text Color + Auto reset
        tc_row = QHBoxLayout()
        self._tc_lbl = QLabel()
        self._tc_lbl.setStyleSheet("color: #a3a3a3;")
        self._tc_auto_btn = QPushButton()
        self._tc_auto_btn.setProperty("role", "ghost")
        self._tc_auto_btn.clicked.connect(self._reset_text_color)
        self._tc_btn = ColorButton("#ffffff")
        self._tc_btn.color_changed.connect(self._on_text_color_picked)
        tc_row.addWidget(self._tc_lbl)
        tc_row.addStretch()
        tc_row.addWidget(self._tc_auto_btn)
        tc_row.addWidget(self._tc_btn)
        lay.addLayout(tc_row)

        pos_row = QHBoxLayout()
        pos_row.setSpacing(4)
        self._btn_pos_bot = QPushButton()
        self._btn_pos_top = QPushButton()
        self._pos_group = QButtonGroup(self)
        self._pos_group.setExclusive(True)
        for idx, b in enumerate((self._btn_pos_bot, self._btn_pos_top)):
            b.setCheckable(True)
            self._pos_group.addButton(b, idx)
            pos_row.addWidget(b)
        self._pos_group.idClicked.connect(lambda _: self._emit_slide_edit())
        lay.addLayout(pos_row)

        align_row = QHBoxLayout()
        align_row.setSpacing(4)
        self._btn_al_l = QPushButton("◧")
        self._btn_al_c = QPushButton("☰")
        self._btn_al_r = QPushButton("◨")
        self._align_group = QButtonGroup(self)
        self._align_group.setExclusive(True)
        for idx, b in enumerate((self._btn_al_l, self._btn_al_c, self._btn_al_r)):
            b.setCheckable(True)
            self._align_group.addButton(b, idx)
            align_row.addWidget(b)
        self._align_group.idClicked.connect(lambda _: self._emit_slide_edit())
        lay.addLayout(align_row)

        # Magnifier Loupe Controls (only shown for template == 'magnifier')
        self._loupe_box = QWidget()
        lp_lay = QVBoxLayout(self._loupe_box)
        lp_lay.setContentsMargins(0, 4, 0, 0)
        lp_lay.setSpacing(6)
        self._loupe_sec_lbl = QLabel()
        self._loupe_sec_lbl.setProperty("role", "section")
        lp_lay.addWidget(self._loupe_sec_lbl)
        self._loupe_label_input = QLineEdit()
        self._loupe_label_input.textChanged.connect(lambda _: self._emit_slide_edit())
        lp_lay.addWidget(self._loupe_label_input)
        self._loupe_zoom_slider = SliderRow(tr("wrapped_loupe_zoom"), 2, 20, 8, step=0.5, unit="×", default_val=8)
        self._loupe_rad_slider = SliderRow(tr("wrapped_loupe_size"), 10, 26, 17, step=1, unit="%", default_val=17)
        self._loupe_zoom_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        self._loupe_rad_slider.value_changed.connect(lambda _: self._emit_slide_edit())
        lp_lay.addWidget(self._loupe_zoom_slider)
        lp_lay.addWidget(self._loupe_rad_slider)
        self._loupe_hint_lbl = QLabel()
        self._loupe_hint_lbl.setProperty("role", "muted")
        self._loupe_hint_lbl.setWordWrap(True)
        lp_lay.addWidget(self._loupe_hint_lbl)
        self._loupe_box.setVisible(False)
        lay.addWidget(self._loupe_box)

        # Cards / Gear PNG / Before-After Controls
        self._cards_box = QWidget()
        self._cards_lay = QVBoxLayout(self._cards_box)
        self._cards_lay.setContentsMargins(0, 4, 0, 0)
        self._cards_lay.setSpacing(6)
        c_hdr = QHBoxLayout()
        self._cards_sec_lbl = QLabel()
        self._cards_sec_lbl.setProperty("role", "section")
        self._add_card_btn = QPushButton()
        self._add_card_btn.setStyleSheet("font-size: 11px; padding: 3px 8px;")
        self._add_card_btn.clicked.connect(self._add_card_item)
        c_hdr.addWidget(self._cards_sec_lbl)
        c_hdr.addStretch()
        c_hdr.addWidget(self._add_card_btn)
        self._cards_lay.addLayout(c_hdr)
        self._cards_rows_host = QVBoxLayout()
        self._cards_rows_host.setSpacing(6)
        self._cards_lay.addLayout(self._cards_rows_host)
        self._cards_box.setVisible(False)
        lay.addWidget(self._cards_box)

        # Mega Wall Batch Upload + Shuffle + Clear Buttons
        self._wall_box = QWidget()
        wb_lay = QVBoxLayout(self._wall_box)
        wb_lay.setContentsMargins(0, 0, 0, 0)
        wb_lay.setSpacing(5)
        wb_top = QHBoxLayout()
        wb_top.setSpacing(5)
        self._wall_add_btn = QPushButton()
        self._wall_add_btn.setProperty("role", "primary")
        self._wall_add_btn.clicked.connect(
            lambda: self.wall_photos_upload_requested.emit(self._selected_idx)
        )
        self._wall_clear_btn = QPushButton()
        self._wall_clear_btn.setProperty("role", "danger")
        self._wall_clear_btn.clicked.connect(self._clear_wall_photos)
        wb_top.addWidget(self._wall_add_btn, 1)
        wb_top.addWidget(self._wall_clear_btn)
        wb_lay.addLayout(wb_top)

        self._wall_shuffle_btn = QPushButton()
        self._wall_shuffle_btn.clicked.connect(self._shuffle_wall_bento)
        wb_lay.addWidget(self._wall_shuffle_btn)
        self._wall_box.setVisible(False)
        lay.addWidget(self._wall_box)

        # Single Main Photo Pick Button (for full_stat, framed, magnifier)
        self._main_photo_btn = QPushButton()
        self._main_photo_btn.clicked.connect(
            lambda: self.slide_photo_upload_requested.emit(self._selected_idx, -1)
        )
        lay.addWidget(self._main_photo_btn)

        lay.addStretch()
        self.retranslate_ui()

    def _open_preset_picker(self) -> None:
        dlg = WrappedPresetPickerDialog(self)
        if dlg.exec() and dlg.selected_preset_id:
            self.slide_added_from_preset.emit(dlg.selected_preset_id)

    def retranslate_ui(self) -> None:
        self._sec_lbl.setText(tr("wrapped_section"))
        self._btn_view_single.setText(tr("wrapped_view_single"))
        self._btn_view_wechat.setText(tr("wrapped_view_wechat"))
        self._wc_add_strip_btn.setText(tr("wrapped_add_strip"))
        self._wc_del_strip_btn.setToolTip(tr("wrapped_del_strip_tip"))
        self._last_strip_sig = None
        self._size_widget.retranslate_ui()
        self._kicker_lbl.setText(tr("wrapped_global_kicker"))
        self._add_preset_btn.setText(tr("wrapped_add_preset"))

        self._theme_lbl.setText(tr("wrapped_theme_label"))
        self._btn_dark.setText(tr("wrapped_theme_dark"))
        self._btn_light.setText(tr("wrapped_theme_light"))
        self._btn_blur.setText(tr("wrapped_theme_blur"))
        self._bg_blur_slider.set_label(tr("bg_blur_amount"))
        self._bg_dim_slider.set_label(tr("bg_dim_amount"))

        self._photo_zoom_slider.set_label(tr("wrapped_photo_zoom"), "×")
        self._photo_rot_slider.set_label(tr("rotate_label"))
        self._btn_split_lr.setText(tr("wrapped_split_lr"))
        self._btn_split_tb.setText(tr("wrapped_split_tb"))
        self._frame_w_slider.set_label(tr("wrapped_frame_w"))
        self._frame_h_slider.set_label(tr("wrapped_frame_h"))
        self._frame_y_slider.set_label(tr("wrapped_frame_y"))
        self._radius_slider.set_label(tr("wrapped_radius"))

        self._scrim_lbl.setText(tr("wrapped_scrim_label"))
        self._btn_sc_grad.setText(tr("wrapped_scrim_grad"))
        self._btn_sc_blur.setText(tr("wrapped_scrim_blur"))
        self._btn_sc_none.setText(tr("wrapped_scrim_none"))
        self._scrim_op_slider.set_label(tr("wrapped_scrim_opacity"))
        self._scrim_h_slider.set_label(tr("wrapped_scrim_height"))

        self._show_kicker_chk.setText(tr("wrapped_kicker_chk"))
        self._label_input.setPlaceholderText(tr("wrapped_label_ph"))
        self._headline_input.setPlaceholderText(tr("wrapped_headline_ph"))
        self._subtitle_input.setPlaceholderText(tr("wrapped_subtitle_ph"))
        self._hl_size_slider.set_label(tr("wrapped_headline_size"))
        self._tc_lbl.setText(tr("wrapped_text_color"))
        self._tc_auto_btn.setText(tr("wrapped_text_auto"))
        self._btn_pos_bot.setText(tr("wrapped_text_pos_bot"))
        self._btn_pos_top.setText(tr("wrapped_text_pos_top"))

        self._loupe_sec_lbl.setText(tr("wrapped_loupe_section"))
        self._loupe_label_input.setPlaceholderText(tr("wrapped_loupe_label_ph"))
        self._loupe_zoom_slider.set_label(tr("wrapped_loupe_zoom"), "×")
        self._loupe_rad_slider.set_label(tr("wrapped_loupe_size"))
        self._loupe_hint_lbl.setText(tr("wrapped_loupe_hint"))

        self._cards_sec_lbl.setText(tr("wrapped_cards_section"))
        self._add_card_btn.setText(tr("wrapped_card_add"))
        self._wall_add_btn.setText(tr("wrapped_wall_add"))
        self._wall_clear_btn.setText(tr("wrapped_wall_clear"))
        self._wall_shuffle_btn.setText(tr("wrapped_wall_shuffle"))
        self._main_photo_btn.setText(tr("hud_choose_img"))

    def set_state(
        self,
        deck_settings: WrappedDeckSettings,
        slides: List[WrappedSlide],
        selected_idx: int,
    ) -> None:
        self._syncing = True
        self._deck_settings = WrappedDeckSettings(
            aspect_preset=deck_settings.aspect_preset,
            orientation=deck_settings.orientation,
            custom_width=deck_settings.custom_width,
            custom_height=deck_settings.custom_height,
            global_kicker=deck_settings.global_kicker,
            wechat_stitch=deck_settings.wechat_stitch,
            wechat_strip_count=max(1, int(deck_settings.wechat_strip_count)),
            active_strip_idx=max(
                0, min(max(1, int(deck_settings.wechat_strip_count)) - 1, int(deck_settings.active_strip_idx))
            ),
            wechat_per_strip=deck_settings.wechat_per_strip,
            wechat_gap=deck_settings.wechat_gap,
        )
        self._slides = slides
        self._selected_idx = max(0, min(len(slides) - 1, selected_idx)) if slides else -1

        self._view_mode_group.blockSignals(True)
        self._btn_view_wechat.setChecked(deck_settings.wechat_stitch)
        self._btn_view_single.setChecked(not deck_settings.wechat_stitch)
        self._view_mode_group.blockSignals(False)
        self._wc_strips_box.setVisible(deck_settings.wechat_stitch)

        if deck_settings.wechat_stitch:
            n_strips = self._deck_settings.wechat_strip_count
            act_s = self._deck_settings.active_strip_idx
            counts = tuple(
                sum(1 for s in slides if s.strip_index == k) for k in range(n_strips)
            )
            self._wc_strips_lbl.setText(tr("wrapped_strips_title", n=n_strips))
            self._wc_del_strip_btn.setEnabled(n_strips > 1)
            self._wc_add_strip_btn.setEnabled(n_strips < 10)
            strip_sig = (n_strips, act_s, counts)
            if strip_sig != self._last_strip_sig:
                self._last_strip_sig = strip_sig
                while self._wc_strip_grid.count():
                    it = self._wc_strip_grid.takeAt(0)
                    if it.widget():
                        it.widget().deleteLater()
                for k in range(n_strips):
                    b = QPushButton(tr("wrapped_strip_pill", num=k + 1, count=counts[k]))
                    b.setCheckable(True)
                    b.setChecked(k == act_s)
                    b.setStyleSheet("font-size: 11px; padding: 4px 6px;")
                    b.clicked.connect(lambda checked=False, sk=k: self.strip_selected.emit(sk))
                    self._wc_strip_grid.addWidget(b, k // 2, k % 2)

        self._size_widget.set_state(
            deck_settings.aspect_preset,
            deck_settings.orientation,
            deck_settings.custom_width,
            deck_settings.custom_height,
        )
        if self._global_kicker_input.text() != deck_settings.global_kicker:
            self._global_kicker_input.setText(deck_settings.global_kicker)

        # Visible slides for SLIDES list: active strip only in WeChat mode, all slides in Single mode
        if deck_settings.wechat_stitch:
            visible_entries = get_wechat_strip_entries(slides, self._deck_settings.active_strip_idx)
        else:
            visible_entries = list(enumerate(slides))

        self._slides_title.setText(tr("wrapped_slides_title", n=len(visible_entries)))

        list_sig = (
            deck_settings.wechat_stitch,
            self._deck_settings.active_strip_idx,
            tuple((gi, s.slide_id, s.headline or s.label_above or s.template) for gi, s in visible_entries),
            self._selected_idx,
        )
        if list_sig != self._last_list_sig:
            self._last_list_sig = list_sig
            self._slide_list.clear()
            n_vis = len(visible_entries)
            for local_i, (global_i, sl) in enumerate(visible_entries):
                li = QListWidgetItem()
                row = QWidget()
                row.setFixedHeight(32)
                rl = QHBoxLayout(row)
                rl.setContentsMargins(4, 2, 4, 2)
                rl.setSpacing(4)

                title = sl.headline.strip() or sl.label_above.strip() or sl.template
                sel_btn = QPushButton(f"{local_i + 1:02d} · {title[:18]}")
                sel_btn.setProperty("role", "ghost")
                sel_btn.setStyleSheet("text-align: left; padding: 2px 4px; font-size: 11px;")
                sel_btn.clicked.connect(
                    lambda checked=False, idx=global_i: self.slide_selected.emit(idx)
                )
                rl.addWidget(sel_btn, 1)

                up_b = QPushButton("↑")
                up_b.setProperty("role", "icon")
                up_b.setFixedSize(22, 22)
                up_b.setEnabled(local_i > 0)
                if local_i > 0:
                    prev_g = visible_entries[local_i - 1][0]
                    up_b.clicked.connect(
                        lambda checked=False, a=global_i, b=prev_g: self.slides_swapped.emit(a, b)
                    )
                rl.addWidget(up_b)

                dn_b = QPushButton("↓")
                dn_b.setProperty("role", "icon")
                dn_b.setFixedSize(22, 22)
                dn_b.setEnabled(local_i < n_vis - 1)
                if local_i < n_vis - 1:
                    next_g = visible_entries[local_i + 1][0]
                    dn_b.clicked.connect(
                        lambda checked=False, a=global_i, b=next_g: self.slides_swapped.emit(a, b)
                    )
                rl.addWidget(dn_b)

                dup_b = QPushButton("⧉")
                dup_b.setProperty("role", "icon")
                dup_b.setFixedSize(22, 22)
                dup_b.setToolTip(tr("wrapped_dup_btn"))
                dup_b.clicked.connect(
                    lambda checked=False, idx=global_i: self.slide_duplicated.emit(idx)
                )
                rl.addWidget(dup_b)

                can_del = len(slides) > 1 or deck_settings.wechat_stitch
                if can_del:
                    del_b = QPushButton("✕")
                    del_b.setProperty("role", "icon-danger")
                    del_b.setFixedSize(22, 22)
                    del_b.clicked.connect(
                        lambda checked=False, idx=global_i: self.slide_deleted.emit(idx)
                    )
                    rl.addWidget(del_b)

                li.setSizeHint(QSize(0, 36))
                self._slide_list.addItem(li)
                self._slide_list.setItemWidget(li, row)
                if global_i == self._selected_idx:
                    li.setSelected(True)

        if 0 <= self._selected_idx < len(slides):
            sl = slides[self._selected_idx]
            t_idx = {"dark": 0, "light": 1, "blur": 2}.get(sl.theme, 0)
            self._theme_group.blockSignals(True)
            self._theme_group.button(t_idx).setChecked(True)
            self._theme_group.blockSignals(False)
            self._blur_box.setVisible(sl.theme == "blur")
            self._bg_blur_slider.set_value(sl.bg_blur, emit=False)
            self._bg_dim_slider.set_value(sl.bg_dim, emit=False)

            show_frame_box = sl.template in ("full_stat", "framed")
            show_zoom = sl.template in ("full_stat", "framed", "magnifier", "mega_wall")
            self._photo_zoom_slider.setVisible(show_zoom)
            self._photo_zoom_slider.set_value(sl.scale, emit=False)
            self._photo_rot_slider.setVisible(show_zoom)
            self._photo_rot_slider.set_value(sl.rotation, emit=False)
            self._split_box.setVisible(sl.template == "before_after")
            self._split_group.blockSignals(True)
            self._split_group.button(1 if sl.split_dir == "vertical" else 0).setChecked(True)
            self._split_group.blockSignals(False)
            self._frame_w_slider.setVisible(show_frame_box)
            self._frame_w_slider.set_value(sl.frame_w_pct, emit=False)
            self._frame_h_slider.setVisible(show_frame_box)
            self._frame_h_slider.set_value(sl.frame_h_pct, emit=False)
            self._frame_y_slider.setVisible(show_frame_box)
            self._frame_y_slider.set_value(sl.frame_y_offset, emit=False)
            self._radius_slider.setVisible(
                sl.template in ("full_stat", "framed", "cards", "grid_2x2", "before_after")
            )
            self._radius_slider.set_value(sl.corner_radius, emit=False)

            show_scrim = sl.template in ("full_stat", "magnifier")
            self._scrim_box.setVisible(show_scrim)
            sc_idx = {"gradient": 0, "blur": 1, "none": 2}.get(sl.scrim_mode, 0)
            self._scrim_group.blockSignals(True)
            self._scrim_group.button(sc_idx).setChecked(True)
            self._scrim_group.blockSignals(False)
            self._scrim_op_slider.set_value(sl.scrim_opacity, emit=False)
            self._scrim_h_slider.set_value(sl.scrim_height, emit=False)

            self._show_kicker_chk.setChecked(sl.show_kicker)
            if self._label_input.text() != sl.label_above:
                self._label_input.setText(sl.label_above)
            if self._headline_input.text() != sl.headline:
                self._headline_input.setText(sl.headline)
            if self._subtitle_input.text() != sl.subtitle:
                self._subtitle_input.setText(sl.subtitle)
            self._font_combo.setCurrentFont(QFont(sl.font_family))
            self._hl_size_slider.set_value(sl.headline_size, emit=False)
            disp_col = sl.text_color or ("#111111" if sl.theme == "light" else "#ffffff")
            self._tc_btn.set_color(disp_col, emit=False)

            p_idx = 1 if sl.text_pos == "top" else 0
            self._pos_group.blockSignals(True)
            self._pos_group.button(p_idx).setChecked(True)
            self._pos_group.blockSignals(False)

            a_idx = {"left": 0, "center": 1, "right": 2}.get(sl.text_align, 0)
            self._align_group.blockSignals(True)
            self._align_group.button(a_idx).setChecked(True)
            self._align_group.blockSignals(False)

            is_loupe = sl.template == "magnifier"
            self._loupe_box.setVisible(is_loupe)
            if is_loupe:
                if self._loupe_label_input.text() != sl.loupe_label:
                    self._loupe_label_input.setText(sl.loupe_label)
                self._loupe_zoom_slider.set_value(sl.loupe_zoom, emit=False)
                self._loupe_rad_slider.set_value(round(sl.loupe_radius * 100), emit=False)

            is_cards = sl.template in ("cards", "grid_2x2", "before_after")
            self._cards_box.setVisible(is_cards)
            if is_cards:
                max_c = 5 if sl.template == "cards" else (6 if sl.template == "grid_2x2" else 2)
                self._add_card_btn.setVisible(sl.template in ("cards", "grid_2x2") and len(sl.cards) < max_c)
                self._rebuild_cards_editor(sl)

            self._wall_box.setVisible(sl.template == "mega_wall")
            self._wall_clear_btn.setEnabled(len(sl.wall_images) > 0)
            self._wall_shuffle_btn.setVisible(len(sl.wall_images) >= 2)
            self._main_photo_btn.setVisible(sl.template in ("full_stat", "framed", "magnifier"))

        self._syncing = False

    def _rebuild_cards_editor(self, sl: WrappedSlide) -> None:
        while self._cards_rows_host.count():
            item = self._cards_rows_host.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for cidx, card in enumerate(sl.cards):
            box = QWidget()
            box.setStyleSheet(
                "background-color: rgba(128, 128, 128, 0.08); "
                "border: 1px solid rgba(128, 128, 128, 0.25); border-radius: 6px;"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(6, 6, 6, 6)
            bl.setSpacing(4)

            top_r = QHBoxLayout()
            t_in = QLineEdit(card.title)
            t_in.setPlaceholderText("Title")
            t_in.textChanged.connect(lambda txt, i=cidx: self._edit_card_field(i, "title", txt))
            top_r.addWidget(t_in, 1)

            if sl.template == "cards":
                st_in = QLineEdit(card.stat_right)
                st_in.setPlaceholderText("Stat")
                st_in.setFixedWidth(74)
                st_in.textChanged.connect(lambda txt, i=cidx: self._edit_card_field(i, "stat_right", txt))
                top_r.addWidget(st_in)

            if sl.template in ("cards", "grid_2x2") and len(sl.cards) > 1:
                rm_b = QPushButton("✕")
                rm_b.setProperty("role", "icon-danger")
                rm_b.setFixedSize(22, 22)
                rm_b.clicked.connect(lambda checked=False, i=cidx: self._remove_card_item(i))
                top_r.addWidget(rm_b)
            bl.addLayout(top_r)

            if sl.template != "before_after":
                sub_in = QLineEdit(card.subtitle)
                sub_in.setPlaceholderText("Subtitle")
                sub_in.textChanged.connect(lambda txt, i=cidx: self._edit_card_field(i, "subtitle", txt))
                bl.addWidget(sub_in)

            btn_r = QHBoxLayout()
            ph_b = QPushButton(tr("wrapped_card_photo"))
            ph_b.setStyleSheet("font-size: 11px; padding: 3px 6px;")
            ph_b.clicked.connect(
                lambda checked=False, i=cidx: self.slide_photo_upload_requested.emit(self._selected_idx, i)
            )
            btn_r.addWidget(ph_b)

            if sl.template == "cards":
                gr_b = QPushButton(tr("wrapped_card_gear"))
                gr_b.setStyleSheet("font-size: 11px; padding: 3px 6px;")
                gr_b.clicked.connect(
                    lambda checked=False, i=cidx: self.card_gear_upload_requested.emit(self._selected_idx, i)
                )
                side_b = QPushButton(tr("wrapped_card_gear_side"))
                side_b.setStyleSheet("font-size: 11px; padding: 3px 6px;")
                side_b.clicked.connect(
                    lambda checked=False, i=cidx: self._toggle_card_gear_side(i)
                )
                btn_r.addWidget(gr_b)
                btn_r.addWidget(side_b)
            bl.addLayout(btn_r)
            self._cards_rows_host.addWidget(box)

    def _has_active_slide(self) -> bool:
        return 0 <= self._selected_idx < len(self._slides)

    def _add_card_item(self) -> None:
        if not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        max_c = 5 if sl.template == "cards" else 6
        if len(sl.cards) >= max_c:
            return
        n = len(sl.cards) + 1
        sl.cards.append(WrappedCardItem(card_id=f"{sl.slide_id}-c{n}", title=f"Category {n}", subtitle="00 works"))
        self.set_state(self._deck_settings, self._slides, self._selected_idx)
        self.slide_edited.emit(self._selected_idx, sl)

    def _remove_card_item(self, card_idx: int) -> None:
        if not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        if len(sl.cards) > 1 and 0 <= card_idx < len(sl.cards):
            sl.cards.pop(card_idx)
            self.set_state(self._deck_settings, self._slides, self._selected_idx)
            self.slide_edited.emit(self._selected_idx, sl)

    def _clear_wall_photos(self) -> None:
        if not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        sl.wall_images.clear()
        sl.reset_transform()
        self._wall_clear_btn.setEnabled(False)
        self._wall_shuffle_btn.setVisible(False)
        self.slide_edited.emit(self._selected_idx, sl)

    def _shuffle_wall_bento(self) -> None:
        if not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        sl.wall_bento = True
        sl.wall_seed += 1
        self.slide_edited.emit(self._selected_idx, sl)

    def _on_view_mode_clicked(self, idx: int) -> None:
        if self._syncing:
            return
        self._deck_settings.wechat_stitch = idx == 1
        self._wc_strips_box.setVisible(self._deck_settings.wechat_stitch)
        self.deck_settings_changed.emit(self._deck_settings)

    def _on_text_color_picked(self, hex_col: str) -> None:
        if self._syncing or not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        sl.text_color = hex_col
        self.slide_edited.emit(self._selected_idx, sl)

    def _reset_text_color(self) -> None:
        if not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        sl.text_color = ""
        self._tc_btn.set_color("#111111" if sl.theme == "light" else "#ffffff", emit=False)
        self.slide_edited.emit(self._selected_idx, sl)

    def _edit_card_field(self, card_idx: int, field: str, val: str) -> None:
        if self._syncing or not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        if 0 <= card_idx < len(sl.cards):
            setattr(sl.cards[card_idx], field, val)
            self.slide_edited.emit(self._selected_idx, sl)

    def _toggle_card_gear_side(self, card_idx: int) -> None:
        if not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        if 0 <= card_idx < len(sl.cards):
            c = sl.cards[card_idx]
            c.gear_side = "right" if c.gear_side == "left" else "left"
            self.slide_edited.emit(self._selected_idx, sl)

    def _on_size_changed(self, preset_id: str, orientation: str, cw: int, ch: int) -> None:
        self._deck_settings.aspect_preset = preset_id
        self._deck_settings.orientation = orientation
        self._deck_settings.custom_width = cw
        self._deck_settings.custom_height = ch
        self.deck_settings_changed.emit(self._deck_settings)

    def _on_global_kicker_changed(self, txt: str) -> None:
        if self._syncing:
            return
        self._deck_settings.global_kicker = txt
        self.deck_settings_changed.emit(self._deck_settings)

    def _on_theme_clicked(self, idx: int) -> None:
        self._blur_box.setVisible(idx == 2)
        if not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        # Never shrink 'framed' / 'cards' / 'grid_2x2' / 'before_after' / 'mega_wall' —
        # they already have margins showing the blurred background!
        # Only on full-bleed 'full_stat' at 100%x100%, gently inset so the blur frame is visible.
        if (
            idx == 2
            and sl.template == "full_stat"
            and self._frame_w_slider.value() >= 99
            and self._frame_h_slider.value() >= 99
        ):
            self._frame_w_slider.set_value(88, emit=False)
            self._frame_h_slider.set_value(70, emit=False)
            self._frame_y_slider.set_value(-4, emit=False)
        if not sl.text_color:
            self._tc_btn.set_color("#111111" if idx == 1 else "#ffffff", emit=False)
        self._emit_slide_edit()

    def _on_scrim_clicked(self, idx: int) -> None:
        self._emit_slide_edit()

    def _emit_slide_edit(self) -> None:
        if self._syncing or not self._has_active_slide():
            return
        sl = self._slides[self._selected_idx]
        sl.theme = ("dark", "light", "blur")[max(0, self._theme_group.checkedId())]
        sl.bg_color = "#ffffff" if sl.theme == "light" else "#000000"
        sl.bg_blur = round(self._bg_blur_slider.value())
        sl.bg_dim = round(self._bg_dim_slider.value())
        sl.scale = round(self._photo_zoom_slider.value(), 2)
        sl.rotation = round(self._photo_rot_slider.value())
        sl.split_dir = "vertical" if self._split_group.checkedId() == 1 else "horizontal"
        sl.frame_w_pct = round(self._frame_w_slider.value())
        sl.frame_h_pct = round(self._frame_h_slider.value())
        sl.frame_y_offset = round(self._frame_y_slider.value())
        sl.corner_radius = round(self._radius_slider.value())
        sl.scrim_mode = ("gradient", "blur", "none")[max(0, self._scrim_group.checkedId())]
        sl.scrim_opacity = round(self._scrim_op_slider.value())
        sl.scrim_height = round(self._scrim_h_slider.value())
        sl.show_kicker = self._show_kicker_chk.isChecked()
        sl.label_above = self._label_input.text()
        sl.headline = self._headline_input.text()
        sl.subtitle = self._subtitle_input.text()
        sl.font_family = self._font_combo.currentFont().family()
        sl.headline_size = round(self._hl_size_slider.value())
        sl.text_pos = "top" if self._pos_group.checkedId() == 1 else "bottom"
        sl.text_align = ("left", "center", "right")[max(0, self._align_group.checkedId())]
        if sl.template == "magnifier":
            sl.loupe_label = self._loupe_label_input.text()
            sl.loupe_zoom = round(self._loupe_zoom_slider.value(), 1)
            sl.loupe_radius = round(self._loupe_rad_slider.value()) / 100.0
        self.slide_edited.emit(self._selected_idx, sl)
