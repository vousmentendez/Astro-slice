from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import SUPPORTED_LANGUAGES, get_language, set_language, tr
from ..paths import resource_path


def render_layout_icon(mode: str, w: int = 68, h: int = 46) -> QPixmap:
    """Draws a crisp 2x HiDPI monochrome black-and-white minimalist diagram for each layout."""
    dpr = 2.0
    pix = QPixmap(round(w * dpr), round(h * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    outer = QPainterPath()
    outer.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 6, 6)
    p.fillPath(outer, QColor("#0d0d0d"))
    p.setClipPath(outer)

    if mode == "grid":
        # 4 monochrome diagonal strips
        shades = ["#262626", "#404040", "#737373", "#d4d4d4"]
        step = (w + 14) / 4.0
        for i, col in enumerate(shades):
            x0 = -7 + i * step
            poly = QPolygonF([
                QPointF(x0 + 8, 0),
                QPointF(x0 + step + 8, 0),
                QPointF(x0 + step - 8, h),
                QPointF(x0 - 8, h),
            ])
            p.setBrush(QColor(col))
            p.setPen(QPen(QColor("#0a0a0a"), 1.6))
            p.drawPolygon(poly)

    elif mode == "mosaic":
        # Minimalist monochrome organic nebula silhouettes
        blobs = [
            (18, 15, 12, 9, "#404040"),
            (46, 14, 14, 10, "#a3a3a3"),
            (22, 34, 13, 8, "#737373"),
            (50, 33, 11, 9, "#525252"),
            (34, 24, 10, 8, "#e5e5e5"),
        ]
        p.setPen(Qt.PenStyle.NoPen)
        for cx, cy, rx, ry, col in blobs:
            c = QColor(col)
            c.setAlpha(205)
            p.setBrush(c)
            p.drawEllipse(QPointF(cx, cy), rx, ry)

    elif mode == "summary":
        # 01-12 B&W typographic grid
        f = QFont("Impact")
        f.setPixelSize(11)
        p.setFont(f)
        cw = (w - 14) / 3.0
        ch = (h - 14) / 2.0
        shades = ["#2e2e2e", "#525252", "#737373", "#404040", "#a3a3a3", "#262626"]
        for i in range(6):
            r, c = i // 3, i % 3
            rx = 5 + c * (cw + 2)
            ry = 5 + r * (ch + 4)
            p.fillRect(QRectF(rx + 6, ry, cw - 6, ch), QColor(shades[i]))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(rx, ry, 12, ch), Qt.AlignmentFlag.AlignCenter, f"0{i + 1}")

    elif mode == "bento":
        # Minimalist B&W Bento unequal rounded tiles
        tiles = [
            (QRectF(5, 5, 32, 36), "#d4d4d4"),
            (QRectF(40, 5, 23, 16), "#525252"),
            (QRectF(40, 24, 10, 17), "#2e2e2e"),
            (QRectF(53, 24, 10, 17), "#8a8a8a"),
        ]
        p.setPen(Qt.PenStyle.NoPen)
        for r, col in tiles:
            p.setBrush(QColor(col))
            p.drawRoundedRect(r, 4, 4)

    elif mode == "wrapped":
        # 3 minimalist B&W vertical Wrapped story cards
        cards = [
            (QRectF(5, 6, 17, 34), "#262626", True),
            (QRectF(25, 4, 18, 38), "#f5f5f5", False),
            (QRectF(46, 6, 17, 34), "#404040", True),
        ]
        for r, col, dark in cards:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col))
            p.drawRoundedRect(r, 3, 3)
            p.setBrush(QColor("#111111") if not dark else QColor("#ffffff"))
            p.drawRoundedRect(QRectF(r.x() + 3, r.bottom() - 8, r.width() - 6, 3), 1.5, 1.5)

    p.setClipping(False)
    p.setPen(QPen(QColor("#3a3a3a"), 1.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(outer)
    p.end()
    return pix


class _LayoutCard(QFrame):
    """Clickable dark studio card with custom visual layout diagram."""

    def __init__(self, mode: str, title: str, desc: str, on_click, parent=None) -> None:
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
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        ico = QLabel()
        ico.setPixmap(render_layout_icon(mode))
        ico.setStyleSheet("background: transparent; border: none;")
        self._t = QLabel(title)
        self._t.setStyleSheet(
            "font-size: 14px; font-weight: 700; color: #f5f5f5; background: transparent; border: none;"
        )
        self._d = QLabel(desc)
        self._d.setWordWrap(True)
        self._d.setStyleSheet(
            "font-size: 11px; color: #a3a3a3; background: transparent; border: none;"
        )

        lay.addWidget(ico)
        lay.addWidget(self._t)
        lay.addWidget(self._d)
        lay.addStretch()

    def set_texts(self, title: str, desc: str) -> None:
        self._t.setText(title)
        self._d.setText(desc)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click()
        super().mousePressEvent(event)


class WelcomeLayoutDialog(QDialog):
    """Startup dialog showing all 5 core layouts with visual icons + 3-language notice."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setModal(True)
        self.setFixedWidth(750)
        self.chosen_mode: str = "grid"
        self.language_changed: bool = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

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
        self._title_lbl = QLabel()
        self._title_lbl.setStyleSheet("font-size: 18px; font-weight: 700; color: #ffffff;")
        self._sub_lbl = QLabel()
        self._sub_lbl.setStyleSheet("font-size: 12px; color: #9a9a9a;")
        t_col.addWidget(self._title_lbl)
        t_col.addWidget(self._sub_lbl)
        hdr.addLayout(t_col)
        hdr.addStretch()
        root.addLayout(hdr)

        # 3-Language Reminder & Instant Switcher Banner
        lang_bar = QFrame()
        lang_bar.setObjectName("WelcomeLangBar")
        lang_bar.setStyleSheet(
            "QFrame#WelcomeLangBar { background-color: #181a1f; border: 1px solid #2e3440; "
            "border-radius: 8px; }"
        )
        lb_lay = QHBoxLayout(lang_bar)
        lb_lay.setContentsMargins(12, 7, 12, 7)
        lb_lay.setSpacing(8)
        self._lang_notice_lbl = QLabel()
        self._lang_notice_lbl.setStyleSheet(
            "font-size: 12px; color: #cbd5e1; background: transparent; border: none;"
        )
        lb_lay.addWidget(self._lang_notice_lbl)
        lb_lay.addStretch()

        self._lang_group = QButtonGroup(self)
        self._lang_group.setExclusive(True)
        self._lang_btns: Dict[str, QPushButton] = {}
        cur_lang = get_language()
        for idx, (code, display_name, _badge) in enumerate(SUPPORTED_LANGUAGES):
            btn = QPushButton(display_name)
            btn.setCheckable(True)
            btn.setChecked(code == cur_lang)
            btn.setStyleSheet("padding: 3px 10px; font-size: 11px;")
            btn.clicked.connect(lambda checked=False, c=code: self._switch_lang(c))
            self._lang_group.addButton(btn, idx)
            self._lang_btns[code] = btn
            lb_lay.addWidget(btn)
        root.addWidget(lang_bar)

        # 5 Core Layout Cards
        grid = QGridLayout()
        grid.setSpacing(10)

        self._slice_card = _LayoutCard("grid", "", "", lambda: self._pick("grid"))
        self._mosaic_card = _LayoutCard("mosaic", "", "", lambda: self._pick("mosaic"))
        self._summary_card = _LayoutCard("summary", "", "", lambda: self._pick("summary"))
        self._bento_card = _LayoutCard("bento", "", "", lambda: self._pick("bento"))
        self._wrapped_card = _LayoutCard("wrapped", "", "", lambda: self._pick("wrapped"))

        for c in (
            self._slice_card,
            self._mosaic_card,
            self._summary_card,
            self._bento_card,
            self._wrapped_card,
        ):
            c.setMinimumHeight(142)

        grid.addWidget(self._slice_card, 0, 0, 1, 2)
        grid.addWidget(self._mosaic_card, 0, 2, 1, 2)
        grid.addWidget(self._summary_card, 0, 4, 1, 2)
        grid.addWidget(self._bento_card, 1, 0, 1, 3)
        grid.addWidget(self._wrapped_card, 1, 3, 1, 3)
        root.addLayout(grid)

        self._retranslate()

    def _switch_lang(self, code: str) -> None:
        set_language(code)
        self.language_changed = True
        self._retranslate()

    def _retranslate(self) -> None:
        self.setWindowTitle(tr("welcome_title"))
        self._title_lbl.setText(tr("welcome_title"))
        self._sub_lbl.setText(tr("welcome_subtitle"))
        self._lang_notice_lbl.setText(tr("welcome_lang_notice"))
        self._slice_card.set_texts(tr("welcome_slice_title"), tr("welcome_slice_desc"))
        self._mosaic_card.set_texts(tr("welcome_mosaic_title"), tr("welcome_mosaic_desc"))
        self._summary_card.set_texts(tr("welcome_summary_title"), tr("welcome_summary_desc"))
        self._bento_card.set_texts(tr("welcome_bento_title"), tr("welcome_bento_desc"))
        self._wrapped_card.set_texts(tr("welcome_wrapped_title"), tr("welcome_wrapped_desc"))

    def _pick(self, mode: str) -> None:
        self.chosen_mode = mode
        self.accept()
