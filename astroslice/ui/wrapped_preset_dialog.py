from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..i18n import get_language, tr
from ..wrapped_models import WRAPPED_PRESET_LIST


def _render_preset_thumbnail(spec: dict, w: int = 152, h: int = 190) -> QPixmap:
    """Draws a razor-sharp 2x HiDPI monochrome black-and-white preview of a Wrapped slide preset."""
    dpr = 2.0
    pix = QPixmap(round(w * dpr), round(h * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    tpl = spec.get("template", "full_stat")
    theme = spec.get("theme", "dark")
    is_light = theme == "light"
    lang = get_language()
    i18n_map = spec.get("i18n", {})
    s_lbl, s_hl, s_sub, _ = i18n_map.get(lang, i18n_map.get("en", ("", "", "", "")))

    outer = QPainterPath()
    outer.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 10, 10)
    p.setClipPath(outer)

    p.fillRect(0, 0, w, h, QColor("#f2f2f2") if is_light else QColor("#0d0d0d"))

    def _draw_mono_box(rect: QRectF, rad: float = 0.0, shade: str = "#262626") -> None:
        cp = QPainterPath()
        if rad > 0:
            cp.addRoundedRect(rect, rad, rad)
        else:
            cp.addRect(rect)
        p.save()
        p.setClipPath(cp)
        g = QLinearGradient(rect.topLeft(), rect.bottomRight())
        g.setColorAt(0.0, QColor("#141414"))
        g.setColorAt(0.5, QColor(shade))
        g.setColorAt(1.0, QColor("#1c1c1c"))
        p.fillRect(rect, g)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 160))
        for sx, sy in ((0.2, 0.25), (0.75, 0.2), (0.6, 0.7), (0.3, 0.65), (0.82, 0.55)):
            p.drawEllipse(QPointF(rect.x() + rect.width() * sx, rect.y() + rect.height() * sy), 1.0, 1.0)
        p.restore()

    fg_col = QColor("#111111") if is_light else QColor("#ffffff")
    muted_col = QColor("#666666") if is_light else QColor(255, 255, 255, 165)

    if spec.get("show_kicker", True):
        kf = QFont("Segoe UI")
        kf.setPixelSize(7)
        p.setFont(kf)
        p.setPen(muted_col)
        p.drawText(QRectF(10, 8, w - 20, 12), Qt.AlignmentFlag.AlignLeft, "2026 Wrapped")

    if tpl == "full_stat":
        _draw_mono_box(QRectF(0, 0, w, h), 0, "#333333")
        is_top = spec.get("text_pos") == "top"
        sg = QLinearGradient(0, 0 if is_top else h, 0, h * 0.55 if is_top else h * 0.45)
        sg.setColorAt(0.0, QColor(0, 0, 0, 220))
        sg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, w, h, sg)

        y_txt = 24 if is_top else h - 52
        hf = QFont("Segoe UI")
        hf.setPixelSize(13)
        hf.setBold(True)
        sf = QFont("Segoe UI")
        sf.setPixelSize(7)
        if s_lbl:
            p.setFont(sf)
            p.setPen(QColor(255, 255, 255, 185))
            p.drawText(QRectF(10, y_txt - 10, w - 20, 11), Qt.AlignmentFlag.AlignLeft, s_lbl[:24])
        p.setFont(hf)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(10, y_txt, w - 20, 20), Qt.AlignmentFlag.AlignLeft, (s_hl or "2026")[:16])
        if s_sub:
            p.setFont(sf)
            p.setPen(QColor(255, 255, 255, 165))
            p.drawText(QRectF(10, y_txt + 20, w - 20, 12), Qt.AlignmentFlag.AlignLeft, s_sub[:26])

    elif tpl == "framed":
        hf = QFont("Segoe UI")
        hf.setPixelSize(11)
        hf.setBold(True)
        p.setFont(hf)
        p.setPen(fg_col)
        p.drawText(QRectF(10, 22, w - 20, 16), Qt.AlignmentFlag.AlignLeft, (s_lbl or "Highlight")[:18])
        _draw_mono_box(QRectF(12, 44, w - 24, 82), 7, "#3a3a3a")
        bf = QFont("Segoe UI")
        bf.setPixelSize(14)
        bf.setBold(True)
        p.setFont(bf)
        p.setPen(fg_col)
        p.drawText(QRectF(10, 134, w - 20, 22), Qt.AlignmentFlag.AlignLeft, (s_hl or "00 hours")[:16])
        sf = QFont("Segoe UI")
        sf.setPixelSize(7)
        p.setFont(sf)
        p.setPen(muted_col)
        p.drawText(QRectF(10, 156, w - 20, 14), Qt.AlignmentFlag.AlignLeft, s_sub[:24])

    elif tpl == "before_after":
        hf = QFont("Segoe UI")
        hf.setPixelSize(10)
        hf.setBold(True)
        p.setFont(hf)
        p.setPen(fg_col)
        p.drawText(QRectF(10, 22, w - 20, 15), Qt.AlignmentFlag.AlignLeft, (s_lbl or "Before / After")[:20])
        hw = (w - 26) / 2.0
        _draw_mono_box(QRectF(10, 42, hw, 92), 6, "#1f1f1f")
        _draw_mono_box(QRectF(16 + hw, 42, hw, 92), 6, "#525252")
        bf = QFont("Segoe UI")
        bf.setPixelSize(7)
        bf.setBold(True)
        p.setFont(bf)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(10, 118, hw, 12), Qt.AlignmentFlag.AlignCenter, "BEFORE")
        p.drawText(QRectF(16 + hw, 118, hw, 12), Qt.AlignmentFlag.AlignCenter, "AFTER")
        hf2 = QFont("Segoe UI")
        hf2.setPixelSize(11)
        hf2.setBold(True)
        p.setFont(hf2)
        p.setPen(fg_col)
        p.drawText(QRectF(10, 144, w - 20, 18), Qt.AlignmentFlag.AlignLeft, (s_hl or "Before / After")[:18])

    elif tpl == "magnifier":
        _draw_mono_box(QRectF(0, 0, w, h), 0, "#242424")
        tpt = QPointF(w * 0.76, h * 0.16)
        lpt = QPointF(w * 0.36, h * 0.34)
        lrad = 26.0
        p.setPen(QPen(QColor("#ffffff"), 1.3))
        p.drawLine(tpt, lpt)
        p.setBrush(QColor("#141414"))
        p.drawEllipse(lpt, lrad, lrad)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(lpt, 5, 5)
        p.drawEllipse(tpt, 4, 4)
        hf = QFont("Segoe UI")
        hf.setPixelSize(11)
        hf.setBold(True)
        p.setFont(hf)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(10, h - 38, w - 20, 18), Qt.AlignmentFlag.AlignLeft, (s_hl or "0.0 B ly")[:18])

    elif tpl == "cards":
        hf = QFont("Segoe UI")
        hf.setPixelSize(10)
        hf.setBold(True)
        p.setFont(hf)
        p.setPen(fg_col)
        p.drawText(QRectF(10, 22, w - 20, 14), Qt.AlignmentFlag.AlignLeft, (s_lbl or "Top")[:20])
        c_list = spec.get("cards_i18n", {}).get("en", [])
        n_c = min(3, max(2, len(c_list)))
        cy = 40.0
        ch = (h - 52.0 - (n_c - 1) * 6.0) / n_c
        shades = ["#2c2c2c", "#3c3c3c", "#242424"]
        for i in range(n_c):
            cr = QRectF(10, cy + i * (ch + 6), w - 20, ch)
            _draw_mono_box(cr, 6, shades[i % 3])
            if spec["id"] == "gear_cameras":
                p.setBrush(QColor("#d4d4d4"))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(QRectF(cr.x() + 5, cr.y() + 6, 16, ch - 12), 4, 4)

    elif tpl == "grid_2x2":
        hf = QFont("Segoe UI")
        hf.setPixelSize(10)
        hf.setBold(True)
        p.setFont(hf)
        p.setPen(fg_col)
        p.drawText(QRectF(10, 22, w - 20, 14), Qt.AlignmentFlag.AlignLeft, (s_lbl or "Categories")[:20])
        cw = (w - 26) / 2.0
        ch = (h - 54) / 2.0
        shades = ["#2a2a2a", "#3a3a3a", "#323232", "#222222"]
        for i in range(4):
            r, c = i // 2, i % 2
            _draw_mono_box(QRectF(10 + c * (cw + 6), 40 + r * (ch + 6), cw, ch), 6, shades[i])

    elif tpl == "mega_wall":
        hf = QFont("Segoe UI")
        hf.setPixelSize(10)
        hf.setBold(True)
        p.setFont(hf)
        p.setPen(fg_col)
        p.drawText(QRectF(10, 22, w - 20, 14), Qt.AlignmentFlag.AlignLeft, "00 photos")
        shades = ["#262626", "#3d3d3d", "#525252", "#303030", "#454545", "#1f1f1f"]
        cols, rows = 4, 4
        cw = (w - 20 - (cols - 1) * 3) / cols
        ch = (h - 50 - (rows - 1) * 3) / rows
        for idx in range(cols * rows):
            r, c = idx // cols, idx % cols
            _draw_mono_box(QRectF(10 + c * (cw + 3), 40 + r * (ch + 3), cw, ch), 3, shades[idx % len(shades)])

    p.setClipping(False)
    p.setPen(QPen(QColor("#383838"), 1.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(outer)
    p.end()
    return pix


class _PresetCard(QFrame):
    def __init__(self, spec: dict, title: str, on_pick, parent=None) -> None:
        super().__init__(parent)
        self._on_pick = on_pick
        self.setObjectName("PresetCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "QFrame#PresetCard { background-color: #181818; border: 1px solid #2e2e2e; border-radius: 10px; }"
            "QFrame#PresetCard:hover { background-color: #242424; border-color: #8c8c8c; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        thumb = QLabel()
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setPixmap(_render_preset_thumbnail(spec))
        thumb.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(thumb)

        lbl = QLabel(title)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 11px; font-weight: 600; color: #e5e5e5; background: transparent; border: none;")
        lay.addWidget(lbl)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_pick()
        super().mousePressEvent(event)


class WrappedPresetPickerDialog(QDialog):
    """Monochrome minimalist visual gallery dialog for choosing a new Wrapped slide template."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("wrapped_add_preset"))
        self.setModal(True)
        self.resize(740, 580)
        self.selected_preset_id: Optional[str] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        hdr = QLabel(tr("wrapped_add_preset"))
        hdr.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
        root.addWidget(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll, 1)

        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(4, 4, 10, 4)
        grid.setSpacing(10)

        lang = get_language()
        key = f"name_{lang}" if lang in ("en", "zh", "vi") else "name_en"

        for idx, spec in enumerate(WRAPPED_PRESET_LIST):
            pid = spec["id"]
            label = spec.get(key) or spec["name_en"]
            card = _PresetCard(spec, label, lambda p=pid: self._pick(p))
            grid.addWidget(card, idx // 4, idx % 4)

        scroll.setWidget(host)

    def _pick(self, preset_id: str) -> None:
        self.selected_preset_id = preset_id
        self.accept()
