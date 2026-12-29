from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr


def _render_mode_diagram(is_wechat: bool, w: int = 220, h: int = 120) -> QPixmap:
    """2x HiDPI monochrome B&W minimalist diagram for Single Slides vs WeChat Vertical Strip."""
    dpr = 2.0
    pix = QPixmap(round(w * dpr), round(h * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    outer = QPainterPath()
    outer.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 8, 8)
    p.fillPath(outer, QColor("#0e0e0e"))
    p.setPen(QPen(QColor("#2f2f2f"), 1.0))
    p.drawPath(outer)

    f = QFont("Segoe UI")
    f.setPixelSize(9)
    f.setBold(True)
    p.setFont(f)

    if not is_wechat:
        # 3 separate individual vertical slides side by side
        cw, ch = 50.0, 68.0
        gap = 12.0
        x0 = (w - (cw * 3 + gap * 2)) / 2.0
        for i in range(3):
            rx = x0 + i * (cw + gap)
            r = QRectF(rx, 20.0, cw, ch)
            p.setBrush(QColor("#262626" if i != 1 else "#e5e5e5"))
            p.setPen(QPen(QColor("#737373" if i != 1 else "#ffffff"), 1.1))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor("#d4d4d4" if i != 1 else "#111111"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, f"_{i + 1}")
        p.setPen(QColor("#8a8a8a"))
        p.drawText(QRectF(0, 94, w, 18), Qt.AlignmentFlag.AlignCenter, "4:5  ·  _1, _2, _3")
    else:
        # 3 tall stitched vertical strips (each segmented into stacked slides!)
        sw, sh = 38.0, 84.0
        gap = 18.0
        x0 = (w - (sw * 3 + gap * 2)) / 2.0
        segs = 4
        seg_h = sh / float(segs)
        for i in range(3):
            sx = x0 + i * (sw + gap)
            r = QRectF(sx, 14.0, sw, sh)
            p.setBrush(QColor("#242424" if i != 0 else "#333333"))
            p.setPen(QPen(QColor("#ffffff" if i == 0 else "#737373"), 1.2))
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QPen(QColor("#a3a3a3"), 0.8, Qt.PenStyle.DashLine))
            for k in range(1, segs):
                yy = 14.0 + k * seg_h
                p.drawLine(int(sx + 3), int(yy), int(sx + sw - 3), int(yy))
        p.setPen(QColor("#d4d4d4"))
        p.drawText(QRectF(0, 100, w, 16), Qt.AlignmentFlag.AlignCenter, "N slides → K long strips")

    p.end()
    return pix


class _ModeChoiceCard(QFrame):
    def __init__(self, is_wechat: bool, title: str, desc: str, on_pick, parent=None) -> None:
        super().__init__(parent)
        self._on_pick = on_pick
        self.setObjectName("WrappedModeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "QFrame#WrappedModeCard { background-color: #181818; border: 1px solid #323232; border-radius: 12px; }"
            "QFrame#WrappedModeCard:hover { background-color: #242424; border-color: #a3a3a3; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        ico = QLabel()
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(_render_mode_diagram(is_wechat))
        ico.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(ico)

        t = QLabel(title)
        t.setStyleSheet("font-size: 14px; font-weight: 700; color: #f5f5f5; background: transparent; border: none;")
        d = QLabel(desc)
        d.setWordWrap(True)
        d.setStyleSheet("font-size: 11px; color: #a3a3a3; background: transparent; border: none;")
        lay.addWidget(t)
        lay.addWidget(d)
        lay.addStretch()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_pick()
        super().mousePressEvent(event)


class WrappedModeDialog(QDialog):
    """Startup choice dialog when entering Astro Wrapped: Single Slides vs WeChat Vertical Strip."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("wrapped_mode_dlg_title"))
        self.setModal(True)
        self.setFixedWidth(580)
        self.wechat_mode: bool = False

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        t = QLabel(tr("wrapped_mode_dlg_title"))
        t.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff;")
        sub = QLabel(tr("wrapped_mode_dlg_sub"))
        sub.setStyleSheet("font-size: 12px; color: #9a9a9a;")
        root.addWidget(t)
        root.addWidget(sub)

        row = QHBoxLayout()
        row.setSpacing(14)
        c1 = _ModeChoiceCard(
            False,
            tr("wrapped_mode_single_title"),
            tr("wrapped_mode_single_desc"),
            lambda: self._pick(False),
        )
        c2 = _ModeChoiceCard(
            True,
            tr("wrapped_mode_wechat_title"),
            tr("wrapped_mode_wechat_desc"),
            lambda: self._pick(True),
        )
        row.addWidget(c1, 1)
        row.addWidget(c2, 1)
        root.addLayout(row)

    def _pick(self, wechat: bool) -> None:
        self.wechat_mode = wechat
        self.accept()
