from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..paths import resource_path


class _LayoutCard(QFrame):
    """Clickable dark studio card for choosing the starting layout."""

    def __init__(self, icon_text: str, title: str, desc: str, on_click, parent=None) -> None:
        super().__init__(parent)
        self._on_click = on_click
        self.setObjectName("WelcomeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "QFrame#WelcomeCard { background-color: #1a1a1a; border: 1px solid #323232; "
            "border-radius: 12px; }"
            "QFrame#WelcomeCard:hover { background-color: #242424; border-color: #909090; }"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(8)

        ico = QLabel(icon_text)
        ico.setStyleSheet("font-size: 26px; background: transparent; border: none;")
        t = QLabel(title)
        t.setStyleSheet(
            "font-size: 15px; font-weight: 700; color: #f5f5f5; background: transparent; border: none;"
        )
        d = QLabel(desc)
        d.setWordWrap(True)
        d.setStyleSheet(
            "font-size: 12px; color: #a3a3a3; background: transparent; border: none;"
        )

        lay.addWidget(ico)
        lay.addWidget(t)
        lay.addWidget(d)
        lay.addStretch()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click()
        super().mousePressEvent(event)


class WelcomeLayoutDialog(QDialog):
    """Minimalist startup dialog letting the user pick Slice (Diagonal Grid) or Nebula Mosaic."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("welcome_title"))
        self.setModal(True)
        self.setFixedWidth(680)
        self.chosen_mode: str = "grid"

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 20)
        root.setSpacing(16)

        # Header: Minimal white/black AS Logo + Title
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        logo = QLabel()
        logo.setFixedSize(44, 44)
        icon_png = resource_path("assets/icon.png")
        if icon_png.exists():
            logo.setPixmap(
                QPixmap(str(icon_png)).scaled(
                    42, 42, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
        hdr.addWidget(logo)

        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        t = QLabel(tr("welcome_title"))
        t.setStyleSheet("font-size: 18px; font-weight: 700; color: #ffffff;")
        sub = QLabel(tr("welcome_subtitle"))
        sub.setStyleSheet("font-size: 12px; color: #9a9a9a;")
        t_col.addWidget(t)
        t_col.addWidget(sub)
        hdr.addLayout(t_col)
        hdr.addStretch()
        root.addLayout(hdr)

        # 2x2 Grid of the 4 core layouts
        cards = QGridLayout()
        cards.setSpacing(12)

        slice_card = _LayoutCard(
            "⧄",
            tr("welcome_slice_title"),
            tr("welcome_slice_desc"),
            lambda: self._pick("grid"),
        )
        slice_card.setMinimumHeight(138)

        mosaic_card = _LayoutCard(
            "✦",
            tr("welcome_mosaic_title"),
            tr("welcome_mosaic_desc"),
            lambda: self._pick("mosaic"),
        )
        mosaic_card.setMinimumHeight(138)

        summary_card = _LayoutCard(
            "12",
            tr("welcome_summary_title"),
            tr("welcome_summary_desc"),
            lambda: self._pick("summary"),
        )
        summary_card.setMinimumHeight(138)

        bento_card = _LayoutCard(
            "▦",
            tr("welcome_bento_title"),
            tr("welcome_bento_desc"),
            lambda: self._pick("bento"),
        )
        bento_card.setMinimumHeight(138)

        cards.addWidget(slice_card, 0, 0)
        cards.addWidget(mosaic_card, 0, 1)
        cards.addWidget(summary_card, 1, 0)
        cards.addWidget(bento_card, 1, 1)
        root.addLayout(cards)

    def _pick(self, mode: str) -> None:
        self.chosen_mode = mode
        self.accept()
