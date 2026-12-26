from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..presets import ALL_PRESETS, SOCIAL_PRESETS, STANDARD_PRESETS


class CanvasSizeWidget(QWidget):
    """
    Reusable Orientation (Landscape / Portrait) + Standard Ratios + Social Media Presets widget.
    Uses strict exclusive QButtonGroups so only ONE orientation and ONE preset can ever be active.
    """

    # Emits (preset_id, orientation, custom_w, custom_h)
    changed = Signal(str, str, int, int)

    def __init__(
        self,
        preset_id: str = "16:9",
        orientation: str = "landscape",
        custom_w: int = 1920,
        custom_h: int = 1080,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._preset_id = preset_id
        self._orientation = orientation
        self._syncing = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        # Step 1: Orientation toggle (strict exclusive QButtonGroup)
        self._ori_lbl = QLabel()
        self._ori_lbl.setStyleSheet("color: #a3a3a3;")
        lay.addWidget(self._ori_lbl)

        ori_row = QHBoxLayout()
        ori_row.setSpacing(6)
        self._btn_land = QPushButton()
        self._btn_land.setCheckable(True)
        self._btn_port = QPushButton()
        self._btn_port.setCheckable(True)
        self._ori_group = QButtonGroup(self)
        self._ori_group.setExclusive(True)
        self._ori_group.addButton(self._btn_land, 0)
        self._ori_group.addButton(self._btn_port, 1)
        self._ori_group.idClicked.connect(self._on_orientation_clicked)
        ori_row.addWidget(self._btn_land)
        ori_row.addWidget(self._btn_port)
        lay.addLayout(ori_row)

        # Step 2: Category switch (Standard Ratios vs Social Media)
        cat_row = QHBoxLayout()
        cat_row.setSpacing(6)
        self._btn_cat_ratio = QPushButton()
        self._btn_cat_ratio.setCheckable(True)
        self._btn_cat_ratio.setChecked(True)
        self._btn_cat_social = QPushButton()
        self._btn_cat_social.setCheckable(True)
        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        self._cat_group.addButton(self._btn_cat_ratio, 0)
        self._cat_group.addButton(self._btn_cat_social, 1)
        self._cat_group.idClicked.connect(lambda idx: self._cat_stack.setCurrentIndex(idx))
        cat_row.addWidget(self._btn_cat_ratio)
        cat_row.addWidget(self._btn_cat_social)
        lay.addLayout(cat_row)

        self._cat_stack = QStackedWidget()
        self._preset_btns: Dict[str, QPushButton] = {}
        self._id_to_preset: Dict[int, str] = {}
        self._preset_group = QButtonGroup(self)
        self._preset_group.setExclusive(True)
        self._preset_group.idClicked.connect(self._on_preset_group_clicked)

        next_btn_id = 0

        # Page 0: Standard Ratios
        ratio_page = QWidget()
        rg = QGridLayout(ratio_page)
        rg.setContentsMargins(0, 0, 0, 0)
        rg.setSpacing(5)
        for idx, p in enumerate(STANDARD_PRESETS):
            btn = QPushButton(p.label)
            btn.setCheckable(True)
            self._preset_group.addButton(btn, next_btn_id)
            self._id_to_preset[next_btn_id] = p.preset_id
            self._preset_btns[p.preset_id] = btn
            next_btn_id += 1
            rg.addWidget(btn, idx // 4, idx % 4)
        self._cat_stack.addWidget(ratio_page)

        # Page 1: Social Media & Wallpapers
        social_page = QWidget()
        sg = QGridLayout(social_page)
        sg.setContentsMargins(0, 0, 0, 0)
        sg.setSpacing(5)
        for idx, p in enumerate(SOCIAL_PRESETS):
            btn = QPushButton(p.label)
            btn.setCheckable(True)
            btn.setStyleSheet("font-size: 11px; padding: 5px 4px;")
            self._preset_group.addButton(btn, next_btn_id)
            self._id_to_preset[next_btn_id] = p.preset_id
            self._preset_btns[p.preset_id] = btn
            next_btn_id += 1
            sg.addWidget(btn, idx // 2, idx % 2)
        self._cat_stack.addWidget(social_page)

        lay.addWidget(self._cat_stack)

        # Custom W x H spinboxes
        self._custom_box = QWidget()
        cb_lay = QHBoxLayout(self._custom_box)
        cb_lay.setContentsMargins(0, 0, 0, 0)
        cb_lay.setSpacing(6)
        self._w_spin = QSpinBox()
        self._w_spin.setRange(100, 16000)
        self._w_spin.setPrefix("W: ")
        self._w_spin.setValue(custom_w)
        self._w_spin.valueChanged.connect(lambda _: self._emit())
        self._h_spin = QSpinBox()
        self._h_spin.setRange(100, 16000)
        self._h_spin.setPrefix("H: ")
        self._h_spin.setValue(custom_h)
        self._h_spin.valueChanged.connect(lambda _: self._emit())
        cb_lay.addWidget(self._w_spin)
        cb_lay.addWidget(self._h_spin)
        lay.addWidget(self._custom_box)

        self.retranslate_ui()
        self.set_state(preset_id, orientation, custom_w, custom_h)

    def retranslate_ui(self) -> None:
        self._ori_lbl.setText(tr("orientation_label"))
        self._btn_land.setText(tr("orientation_landscape"))
        self._btn_port.setText(tr("orientation_portrait"))
        self._btn_cat_ratio.setText(tr("preset_tab_ratio"))
        self._btn_cat_social.setText(tr("preset_tab_social"))
        if "custom" in self._preset_btns:
            self._preset_btns["custom"].setText(tr("aspect_free"))

    def set_state(
        self,
        preset_id: str,
        orientation: str,
        custom_w: int,
        custom_h: int,
    ) -> None:
        self._syncing = True
        self._preset_id = preset_id
        self._orientation = orientation

        # Update exclusive orientation group cleanly
        self._ori_group.blockSignals(True)
        if orientation == "portrait":
            self._btn_port.setChecked(True)
        else:
            self._btn_land.setChecked(True)
        self._ori_group.blockSignals(False)

        # Update exclusive preset group cleanly
        self._preset_group.blockSignals(True)
        target_btn = self._preset_btns.get(preset_id)
        if target_btn is not None:
            target_btn.setChecked(True)
        self._preset_group.blockSignals(False)

        # Ensure category tab matches active preset
        preset_obj = ALL_PRESETS.get(preset_id)
        if preset_obj is not None:
            is_social = preset_obj.category == "social"
            self._cat_group.blockSignals(True)
            self._btn_cat_social.setChecked(is_social)
            self._btn_cat_ratio.setChecked(not is_social)
            self._cat_stack.setCurrentIndex(1 if is_social else 0)
            self._cat_group.blockSignals(False)

        self._custom_box.setVisible(preset_id == "custom")
        self._w_spin.blockSignals(True)
        self._h_spin.blockSignals(True)
        self._w_spin.setValue(custom_w)
        self._h_spin.setValue(custom_h)
        self._w_spin.blockSignals(False)
        self._h_spin.blockSignals(False)
        self._syncing = False

    def _on_orientation_clicked(self, idx: int) -> None:
        self._orientation = "landscape" if idx == 0 else "portrait"
        self._emit()

    def _on_preset_group_clicked(self, btn_id: int) -> None:
        preset_id = self._id_to_preset.get(btn_id, "16:9")
        self._preset_id = preset_id
        self._custom_box.setVisible(preset_id == "custom")

        # Auto-align orientation for inherently portrait/landscape presets
        if preset_id in ("ig_feed", "ig_story", "tiktok", "phone_wall", "poster_2x3"):
            self._orientation = "portrait"
            self._ori_group.blockSignals(True)
            self._btn_port.setChecked(True)
            self._ori_group.blockSignals(False)
        elif preset_id in ("fb_cover", "fb_post", "yt_thumb", "yt_banner"):
            self._orientation = "landscape"
            self._ori_group.blockSignals(True)
            self._btn_land.setChecked(True)
            self._ori_group.blockSignals(False)

        self._emit()

    def _emit(self) -> None:
        if self._syncing:
            return
        self.changed.emit(
            self._preset_id,
            self._orientation,
            self._w_spin.value(),
            self._h_spin.value(),
        )
