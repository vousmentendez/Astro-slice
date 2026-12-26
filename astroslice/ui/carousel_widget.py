from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr


class CarouselSplitWidget(QWidget):
    """
    Reusable Instagram Carousel Split widget shared across all 4 layouts:
    - Split count: Off (1) | 2 | 3 | 4 | 5 | 6
    - Quick ratio presets when split > 1: Match IG 4:5 x N | Match IG 1:1 x N
    """

    splits_changed = Signal(int)
    ig_ratio_requested = Signal(int, int)  # (slide_w_ratio, slide_h_ratio)

    def __init__(self, splits: int = 1, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._splits = max(1, min(10, int(splits)))
        self._syncing = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self._sec_lbl = QLabel()
        self._sec_lbl.setProperty("role", "section")
        lay.addWidget(self._sec_lbl)

        split_row = QHBoxLayout()
        split_row.setSpacing(4)
        self._split_btns: Dict[int, QPushButton] = {}
        self._split_group = QButtonGroup(self)
        self._split_group.setExclusive(True)
        for n in (1, 2, 3, 4, 5, 6):
            b = QPushButton("Off" if n == 1 else f"{n}")
            b.setCheckable(True)
            b.setChecked(n == self._splits)
            b.setStyleSheet("padding: 4px 2px; font-size: 11px;")
            self._split_group.addButton(b, n)
            self._split_btns[n] = b
            split_row.addWidget(b)
        self._split_group.idClicked.connect(self._on_split_clicked)
        lay.addLayout(split_row)

        self._match_row = QWidget()
        im_lay = QHBoxLayout(self._match_row)
        im_lay.setContentsMargins(0, 0, 0, 0)
        im_lay.setSpacing(6)
        self._btn_ig_45 = QPushButton()
        self._btn_ig_45.setStyleSheet("font-size: 11px; padding: 4px 6px;")
        self._btn_ig_45.clicked.connect(lambda: self.ig_ratio_requested.emit(4, 5))
        self._btn_ig_11 = QPushButton()
        self._btn_ig_11.setStyleSheet("font-size: 11px; padding: 4px 6px;")
        self._btn_ig_11.clicked.connect(lambda: self.ig_ratio_requested.emit(1, 1))
        im_lay.addWidget(self._btn_ig_45)
        im_lay.addWidget(self._btn_ig_11)
        self._match_row.setVisible(self._splits > 1)
        lay.addWidget(self._match_row)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._sec_lbl.setText(tr("carousel_section"))
        self._split_btns[1].setText(tr("carousel_off"))
        self._btn_ig_45.setText(tr("carousel_match_45"))
        self._btn_ig_11.setText(tr("carousel_match_11"))

    def set_splits(self, splits: int) -> None:
        self._syncing = True
        self._splits = max(1, min(10, int(splits)))
        self._split_group.blockSignals(True)
        btn = self._split_btns.get(self._splits)
        if btn is not None:
            btn.setChecked(True)
        self._split_group.blockSignals(False)
        self._match_row.setVisible(self._splits > 1)
        self._syncing = False

    def _on_split_clicked(self, n: int) -> None:
        if self._syncing:
            return
        self._splits = n
        self._match_row.setVisible(n > 1)
        self.splits_changed.emit(n)
