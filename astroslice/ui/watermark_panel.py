from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFontComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..models import WatermarkConfig, WatermarkPreset
from .widgets import ColorButton, SliderRow, make_divider

ANCHOR_POSITIONS = [
    ("top-left", 0, 0),
    ("top-center", 0, 1),
    ("top-right", 0, 2),
    ("middle-left", 1, 0),
    ("center", 1, 1),
    ("middle-right", 1, 2),
    ("bottom-left", 2, 0),
    ("bottom-center", 2, 1),
    ("bottom-right", 2, 2),
]


class WatermarkPanel(QWidget):
    config_changed = Signal(object)  # WatermarkConfig
    preset_saved = Signal(str)  # preset name
    preset_applied = Signal(str)  # preset_id
    preset_deleted = Signal(str)  # preset_id

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._config = WatermarkConfig()
        self._presets: List[WatermarkPreset] = []
        self._syncing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Header + Enable checkbox
        hdr = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self._t_lbl = QLabel()
        self._t_lbl.setProperty("role", "section")
        self._sub_lbl = QLabel()
        self._sub_lbl.setProperty("role", "muted")
        title_col.addWidget(self._t_lbl)
        title_col.addWidget(self._sub_lbl)
        hdr.addLayout(title_col)
        hdr.addStretch()

        self._enable_chk = QCheckBox()
        self._enable_chk.toggled.connect(self._emit_change)
        hdr.addWidget(self._enable_chk)
        root.addLayout(hdr)

        # Controls container
        self._body = QWidget()
        body_lay = QVBoxLayout(self._body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(10)

        # Type selector: Text vs Image PNG
        type_row = QHBoxLayout()
        type_row.setSpacing(6)
        self._btn_text = QPushButton()
        self._btn_text.setCheckable(True)
        self._btn_img = QPushButton()
        self._btn_img.setCheckable(True)
        self._type_group = QButtonGroup(self)
        self._type_group.setExclusive(True)
        self._type_group.addButton(self._btn_text, 0)
        self._type_group.addButton(self._btn_img, 1)
        self._type_group.idClicked.connect(self._on_type_clicked)
        type_row.addWidget(self._btn_text)
        type_row.addWidget(self._btn_img)
        body_lay.addLayout(type_row)

        # Stacked sub-panels for Text vs Image
        self._type_stack = QStackedWidget()

        # Page 0: Text options
        text_page = QWidget()
        tp_lay = QVBoxLayout(text_page)
        tp_lay.setContentsMargins(0, 0, 0, 0)
        tp_lay.setSpacing(8)

        self._text_input = QLineEdit()
        self._text_input.textChanged.connect(self._emit_change)
        tp_lay.addWidget(self._text_input)

        self._font_combo = QFontComboBox()
        self._font_combo.currentFontChanged.connect(lambda _: self._emit_change())
        tp_lay.addWidget(self._font_combo)

        self._font_size_slider = SliderRow(
            tr("wm_font_size"), 12, 120, 36, step=1, unit="px", default_val=36
        )
        self._font_size_slider.value_changed.connect(lambda _: self._emit_change())
        tp_lay.addWidget(self._font_size_slider)

        style_row = QHBoxLayout()
        style_row.setSpacing(8)
        self._c_lbl = QLabel()
        self._c_lbl.setStyleSheet("color: #a3a3a3;")
        self._color_btn = ColorButton("#ffffff")
        self._color_btn.color_changed.connect(lambda _: self._emit_change())
        self._bold_chk = QCheckBox()
        self._bold_chk.toggled.connect(self._emit_change)
        self._shadow_chk = QCheckBox()
        self._shadow_chk.toggled.connect(self._emit_change)
        style_row.addWidget(self._c_lbl)
        style_row.addWidget(self._color_btn)
        style_row.addStretch()
        style_row.addWidget(self._bold_chk)
        style_row.addWidget(self._shadow_chk)
        tp_lay.addLayout(style_row)

        self._type_stack.addWidget(text_page)

        # Page 1: Image PNG logo options
        img_page = QWidget()
        ip_lay = QVBoxLayout(img_page)
        ip_lay.setContentsMargins(0, 0, 0, 0)
        ip_lay.setSpacing(8)

        self._logo_path_lbl = QLabel()
        self._logo_path_lbl.setProperty("role", "muted")
        self._logo_path_lbl.setWordWrap(True)
        ip_lay.addWidget(self._logo_path_lbl)

        logo_btn_row = QHBoxLayout()
        logo_btn_row.setSpacing(6)
        self._pick_logo_btn = QPushButton()
        self._pick_logo_btn.clicked.connect(self._choose_logo)
        self._clear_logo_btn = QPushButton()
        self._clear_logo_btn.setProperty("role", "danger")
        self._clear_logo_btn.clicked.connect(self._clear_logo)
        logo_btn_row.addWidget(self._pick_logo_btn, 1)
        logo_btn_row.addWidget(self._clear_logo_btn)
        ip_lay.addLayout(logo_btn_row)

        self._type_stack.addWidget(img_page)
        body_lay.addWidget(self._type_stack)

        body_lay.addWidget(make_divider())

        # Shared sliders: Opacity, Scale, Padding
        self._opacity_slider = SliderRow(tr("wm_opacity"), 0, 100, 80, step=1, unit="%", default_val=80)
        self._opacity_slider.value_changed.connect(lambda _: self._emit_change())
        body_lay.addWidget(self._opacity_slider)

        self._scale_slider = SliderRow(tr("wm_scale"), 5, 100, 22, step=1, unit="%", default_val=22)
        self._scale_slider.value_changed.connect(lambda _: self._emit_change())
        body_lay.addWidget(self._scale_slider)

        self._padding_slider = SliderRow(tr("wm_padding"), 0, 15, 4.0, step=0.5, unit="%", default_val=4.0)
        self._padding_slider.value_changed.connect(lambda _: self._emit_change())
        body_lay.addWidget(self._padding_slider)

        body_lay.addWidget(make_divider())

        # 9 Anchor Positions Grid
        anchor_hdr = QHBoxLayout()
        self._anchor_lbl = QLabel()
        self._anchor_lbl.setStyleSheet("color: #a3a3a3;")
        self._custom_pos_badge = QLabel()
        self._custom_pos_badge.setStyleSheet(
            "background-color: #2c2c2c; color: #e5e5e5; border-radius: 4px; "
            "padding: 1px 6px; font-size: 10px;"
        )
        self._custom_pos_badge.setVisible(False)
        anchor_hdr.addWidget(self._anchor_lbl)
        anchor_hdr.addStretch()
        anchor_hdr.addWidget(self._custom_pos_badge)
        body_lay.addLayout(anchor_hdr)

        grid_box = QWidget()
        grid_box.setObjectName("AnchorGrid")
        grid = QGridLayout(grid_box)
        grid.setContentsMargins(6, 6, 6, 6)
        grid.setSpacing(5)
        self._anchor_buttons: Dict[str, QPushButton] = {}
        for anchor_id, r, c in ANCHOR_POSITIONS:
            btn = QPushButton("●")
            btn.setProperty("role", "icon")
            btn.setCheckable(True)
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda checked=False, aid=anchor_id: self._select_anchor(aid))
            self._anchor_buttons[anchor_id] = btn
            grid.addWidget(btn, r, c)
        body_lay.addWidget(grid_box)

        self._drag_hint = QLabel()
        self._drag_hint.setProperty("role", "muted")
        self._drag_hint.setWordWrap(True)
        body_lay.addWidget(self._drag_hint)

        root.addWidget(self._body)
        root.addWidget(make_divider())

        # Presets Section
        p_hdr = QHBoxLayout()
        self._p_title = QLabel()
        self._p_title.setProperty("role", "section")
        self._preset_count_lbl = QLabel()
        self._preset_count_lbl.setProperty("role", "mono")
        p_hdr.addWidget(self._p_title)
        p_hdr.addStretch()
        p_hdr.addWidget(self._preset_count_lbl)
        root.addLayout(p_hdr)

        save_row = QHBoxLayout()
        save_row.setSpacing(6)
        self._preset_name_input = QLineEdit()
        self._preset_name_input.returnPressed.connect(self._on_save_preset)
        self._save_preset_btn = QPushButton()
        self._save_preset_btn.clicked.connect(self._on_save_preset)
        save_row.addWidget(self._preset_name_input, 1)
        save_row.addWidget(self._save_preset_btn)
        root.addLayout(save_row)

        self._preset_list = QListWidget()
        self._preset_list.setMaximumHeight(140)
        self._preset_list.setMinimumHeight(60)
        root.addWidget(self._preset_list)

        self.retranslate_ui()
        self.set_state(self._config, self._presets)

    def retranslate_ui(self) -> None:
        self._t_lbl.setText(tr("wm_section"))
        self._sub_lbl.setText(tr("wm_autosave"))
        self._enable_chk.setText(tr("wm_enable"))
        self._btn_text.setText(tr("wm_type_text"))
        self._btn_img.setText(tr("wm_type_logo"))
        self._text_input.setPlaceholderText(tr("wm_text_placeholder"))
        self._font_size_slider.set_label(tr("wm_font_size"))
        self._c_lbl.setText(tr("wm_color"))
        self._bold_chk.setText(tr("wm_bold"))
        self._shadow_chk.setText(tr("wm_shadow"))
        self._pick_logo_btn.setText(tr("wm_choose_logo"))
        self._clear_logo_btn.setText(tr("wm_clear_logo"))
        self._opacity_slider.set_label(tr("wm_opacity"))
        self._scale_slider.set_label(tr("wm_scale"))
        self._padding_slider.set_label(tr("wm_padding"))
        self._anchor_lbl.setText(tr("wm_anchors"))
        self._custom_pos_badge.setText(tr("wm_custom_badge"))
        for anchor_id, btn in self._anchor_buttons.items():
            btn.setToolTip(tr(f"anchor_{anchor_id}"))
        self._drag_hint.setText(tr("wm_drag_tip"))
        self._p_title.setText(tr("wm_presets_section"))
        self._preset_name_input.setPlaceholderText(tr("wm_preset_placeholder"))
        self._save_preset_btn.setText(tr("wm_preset_save"))

        if self._config.logo_path:
            self._logo_path_lbl.setText(
                tr("wm_logo_selected", name=Path(self._config.logo_path).name)
            )
        else:
            self._logo_path_lbl.setText(tr("wm_no_logo"))
        self._rebuild_preset_list()

    def set_state(self, config: WatermarkConfig, presets: List[WatermarkPreset]) -> None:
        self._syncing = True
        self._config = WatermarkConfig.from_dict(config.to_dict())
        self._presets = presets

        self._enable_chk.setChecked(config.enabled)
        self._body.setEnabled(config.enabled)

        is_img = config.wm_type == "image"
        self._btn_img.setChecked(is_img)
        self._btn_text.setChecked(not is_img)
        self._type_stack.setCurrentIndex(1 if is_img else 0)

        if self._text_input.text() != config.text:
            self._text_input.setText(config.text)
        self._font_combo.setCurrentFont(QFont(config.font_family))
        self._font_size_slider.set_value(config.font_size, emit=False)
        self._color_btn.set_color(config.text_color, emit=False)
        self._bold_chk.setChecked(config.font_bold)
        self._shadow_chk.setChecked(config.text_shadow)

        if config.logo_path:
            self._logo_path_lbl.setText(tr("wm_logo_selected", name=Path(config.logo_path).name))
            self._logo_path_lbl.setToolTip(config.logo_path)
        else:
            self._logo_path_lbl.setText(tr("wm_no_logo"))
            self._logo_path_lbl.setToolTip("")

        self._opacity_slider.set_value(config.opacity, emit=False)
        self._scale_slider.set_value(config.scale, emit=False)
        self._padding_slider.set_value(config.padding, emit=False)
        self._padding_slider.setEnabled(config.anchor != "custom")

        self._custom_pos_badge.setVisible(config.anchor == "custom")
        for aid, btn in self._anchor_buttons.items():
            btn.setChecked(config.anchor == aid)

        self._rebuild_preset_list()
        self._syncing = False

    def _rebuild_preset_list(self) -> None:
        self._preset_list.clear()
        self._preset_count_lbl.setText(tr("wm_presets_count", n=len(self._presets)))

        for preset in self._presets:
            item = QListWidgetItem()
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(4, 2, 4, 2)
            lay.setSpacing(6)

            apply_btn = QPushButton(preset.name)
            apply_btn.setProperty("role", "ghost")
            apply_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
            apply_btn.setToolTip(tr("wm_preset_apply_tip"))
            apply_btn.clicked.connect(
                lambda checked=False, pid=preset.preset_id: self.preset_applied.emit(pid)
            )

            del_btn = QPushButton("✕")
            del_btn.setProperty("role", "icon-danger")
            del_btn.setFixedSize(24, 22)
            del_btn.setToolTip(tr("wm_preset_delete_tip"))
            del_btn.clicked.connect(
                lambda checked=False, pid=preset.preset_id: self.preset_deleted.emit(pid)
            )

            lay.addWidget(apply_btn, 1)
            lay.addWidget(del_btn)
            item.setSizeHint(row.sizeHint())
            self._preset_list.addItem(item)
            self._preset_list.setItemWidget(item, row)

    def _on_type_clicked(self, idx: int) -> None:
        self._type_stack.setCurrentIndex(idx)
        self._emit_change()

    def _select_anchor(self, anchor_id: str) -> None:
        self._config.anchor = anchor_id
        for aid, btn in self._anchor_buttons.items():
            btn.setChecked(aid == anchor_id)
        self._custom_pos_badge.setVisible(False)
        self._padding_slider.setEnabled(True)
        self._emit_change()

    def _choose_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dlg_pick_logo"),
            "",
            tr("dlg_filter_logo"),
        )
        if path:
            self._syncing = True
            self._config.logo_path = path
            self._config.wm_type = "image"
            self._config.enabled = True
            self._btn_img.setChecked(True)
            self._type_stack.setCurrentIndex(1)
            self._enable_chk.setChecked(True)
            self._logo_path_lbl.setText(tr("wm_logo_selected", name=Path(path).name))
            self._syncing = False
            self._emit_change()

    def _clear_logo(self) -> None:
        self._config.logo_path = ""
        self._logo_path_lbl.setText(tr("wm_no_logo"))
        self._emit_change()

    def _on_save_preset(self) -> None:
        name = self._preset_name_input.text().strip()
        if not name:
            return
        self._preset_name_input.clear()
        self.preset_saved.emit(name)

    def _emit_change(self) -> None:
        if self._syncing:
            return
        enabled = self._enable_chk.isChecked()
        self._body.setEnabled(enabled)
        cfg = WatermarkConfig(
            enabled=enabled,
            wm_type="image" if self._btn_img.isChecked() else "text",
            text=self._text_input.text(),
            font_family=self._font_combo.currentFont().family(),
            font_bold=self._bold_chk.isChecked(),
            font_size=round(self._font_size_slider.value()),
            text_color=self._color_btn.color(),
            text_shadow=self._shadow_chk.isChecked(),
            logo_path=self._config.logo_path,
            opacity=round(self._opacity_slider.value()),
            scale=round(self._scale_slider.value()),
            padding=round(self._padding_slider.value(), 1),
            anchor=self._config.anchor,
            custom_x=self._config.custom_x,
            custom_y=self._config.custom_y,
        )
        self._config = cfg
        self.config_changed.emit(cfg)
