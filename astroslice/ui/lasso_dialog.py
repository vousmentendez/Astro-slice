from __future__ import annotations

import math
from typing import List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..geometry import clamp
from ..i18n import tr
from ..image_utils import load_original_pil, pil_to_qimage
from ..models import MosaicItem
from ..mosaic_renderer import build_masked_cutout_qimage
from .widgets import SliderRow, make_divider


class _MaskEditorView(QGraphicsView):
    """Interactive canvas for drawing freehand Lasso or Oval/Ellipse masks."""

    def __init__(self, src_pil: Image.Image, item: MosaicItem, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setBackgroundBrush(QBrush(QColor("#0a0a0c")))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setCursor(Qt.CursorShape.CrossCursor)

        # Create smooth working copy for fast dialog preview (max 1400px)
        self._work_pil = src_pil.copy()
        if max(self._work_pil.size) > 1400:
            self._work_pil.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
        self._base_pixmap = QPixmap.fromImage(pil_to_qimage(self._work_pil))
        self._pw = float(self._base_pixmap.width())
        self._ph = float(self._base_pixmap.height())

        # Working mask state (normalized 0..1)
        self.mask_type: str = item.mask_type
        self.lasso_points: List[Tuple[float, float]] = list(item.lasso_points)
        self.ellipse_rect: Tuple[float, float, float, float] = item.ellipse_rect
        self.feather: float = item.feather
        self.black_cut: int = item.black_cut
        self.preview_feather: bool = False

        self._drawing = False
        self._start_pt = QPointF()
        self._live_pts: List[QPointF] = []
        self._item_ref = item

        self.rebuild()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        r = self._scene.sceneRect()
        if r.width() > 0 and r.height() > 0:
            self.fitInView(r.adjusted(-16, -16, 16, 16), Qt.AspectRatioMode.KeepAspectRatio)

    def rebuild(self) -> None:
        self._scene.clear()

        if self.preview_feather and not self._drawing:
            # Show actual feathered cutout over pure space black
            temp_item = MosaicItem(
                item_id=self._item_ref.item_id,
                image=self._item_ref.image,
                mask_type=self.mask_type,
                lasso_points=self.lasso_points,
                ellipse_rect=self.ellipse_rect,
                feather=self.feather,
                black_cut=self.black_cut,
                blend_mode="normal",
            )
            cut_qimg = build_masked_cutout_qimage(self._work_pil, temp_item, max_edge=1200)
            pix = QPixmap.fromImage(cut_qimg)
            self._scene.setSceneRect(QRectF(0, 0, pix.width(), pix.height()))
            bg = self._scene.addRect(
                QRectF(0, 0, pix.width(), pix.height()),
                QPen(QColor("#262626"), 1.0),
                QBrush(QColor("#030305")),
            )
            bg.setZValue(0)
            p_item = QGraphicsPixmapItem(pix)
            p_item.setZValue(10)
            self._scene.addItem(p_item)
            self._fit()
            return

        self._scene.setSceneRect(QRectF(0, 0, self._pw, self._ph))
        base = QGraphicsPixmapItem(self._base_pixmap)
        base.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(base)

        # Build selection shape path (when Freehand Lasso has no points yet, keep photo clean — NO default oval!)
        sel_path = QPainterPath()
        has_shape = False
        if self._drawing and self.mask_type == "lasso" and len(self._live_pts) >= 2:
            sel_path.addPolygon(QPolygonF(self._live_pts))
            has_shape = True
        elif self.mask_type == "lasso" and len(self.lasso_points) >= 3:
            pts = [QPointF(px * self._pw, py * self._ph) for px, py in self.lasso_points]
            sel_path.addPolygon(QPolygonF(pts))
            sel_path.closeSubpath()
            has_shape = True
        elif self.mask_type == "ellipse":
            ex, ey, ew, eh = self.ellipse_rect
            sel_path.addEllipse(QRectF(ex * self._pw, ey * self._ph, ew * self._pw, eh * self._ph))
            has_shape = True

        if has_shape:
            # Darken outside selection
            if not (self._drawing and self.mask_type == "lasso"):
                outer = QPainterPath()
                outer.addRect(QRectF(0, 0, self._pw, self._ph))
                mask_item = QGraphicsPathItem(outer.subtracted(sel_path))
                mask_item.setBrush(QBrush(QColor(0, 0, 0, 155)))
                mask_item.setPen(QPen(Qt.PenStyle.NoPen))
                mask_item.setZValue(10)
                self._scene.addItem(mask_item)

            # Crisp white dashed contour
            contour = QGraphicsPathItem(sel_path)
            pen = QPen(QColor("#ffffff"), max(2.0, max(self._pw, self._ph) * 0.0028))
            pen.setStyle(Qt.PenStyle.DashLine)
            contour.setPen(pen)
            contour.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            contour.setZValue(20)
            self._scene.addItem(contour)

        self._fit()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self.preview_feather:
                return
            pt = self.mapToScene(event.position().toPoint())
            pt = QPointF(clamp(pt.x(), 0.0, self._pw), clamp(pt.y(), 0.0, self._ph))
            self._drawing = True
            self._start_pt = pt
            self._live_pts = [pt]
            if self.mask_type == "ellipse":
                self.ellipse_rect = (pt.x() / self._pw, pt.y() / self._ph, 0.01, 0.01)
            self.rebuild()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drawing:
            pt = self.mapToScene(event.position().toPoint())
            pt = QPointF(clamp(pt.x(), 0.0, self._pw), clamp(pt.y(), 0.0, self._ph))
            if self.mask_type == "lasso":
                last = self._live_pts[-1]
                if math.hypot(pt.x() - last.x(), pt.y() - last.y()) >= max(4.0, self._pw * 0.006):
                    self._live_pts.append(pt)
                    self.rebuild()
            else:
                x0 = min(self._start_pt.x(), pt.x())
                y0 = min(self._start_pt.y(), pt.y())
                x1 = max(self._start_pt.x(), pt.x())
                y1 = max(self._start_pt.y(), pt.y())
                self.ellipse_rect = (
                    x0 / self._pw,
                    y0 / self._ph,
                    max(0.03, (x1 - x0) / self._pw),
                    max(0.03, (y1 - y0) / self._ph),
                )
                self.rebuild()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drawing and event.button() == Qt.MouseButton.LeftButton:
            self._drawing = False
            if self.mask_type == "lasso" and len(self._live_pts) >= 4:
                self.lasso_points = [
                    (clamp(p.x() / self._pw, 0.0, 1.0), clamp(p.y() / self._ph, 0.0, 1.0))
                    for p in self._live_pts
                ]
            self._live_pts = []
            self.rebuild()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class LassoMaskDialog(QDialog):
    """Popup editor to lasso/oval-crop a nebula, tune feather & black cut, and edit its label."""

    RESULT_SKIP_REST = 2

    def __init__(
        self,
        item: MosaicItem,
        parent: Optional[QWidget] = None,
        batch_index: int = 0,
        batch_total: int = 0,
        default_freehand: bool = False,
        show_intro_popup: bool = False,
    ) -> None:
        super().__init__(parent)
        if batch_total > 1:
            self.setWindowTitle(
                tr("lasso_dlg_batch_title", cur=batch_index, total=batch_total, name=item.image.name)
            )
        else:
            self.setWindowTitle(tr("lasso_dlg_title", name=item.image.name))
        self.resize(980, 660)
        self.setMinimumSize(760, 520)

        self._item = item
        src_pil = load_original_pil(item.image.file_path)

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # Left: Interactive Mask Canvas
        self._view = _MaskEditorView(src_pil, item, self)
        if default_freehand and not item.lasso_points:
            self._view.mask_type = "lasso"
            self._view.rebuild()
        root.addWidget(self._view, 1)

        # Right: Controls Column
        panel = QFrame()
        panel.setObjectName("LassoPanel")
        panel.setFixedWidth(255)
        panel.setStyleSheet(
            "QFrame#LassoPanel { background-color: #1a1a1a; border: 1px solid #2b2b2b; border-radius: 10px; }"
        )
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(14, 14, 14, 14)
        pl.setSpacing(11)

        sec = QLabel(tr("lasso_tool_section"))
        sec.setProperty("role", "section")
        pl.addWidget(sec)

        tool_row = QHBoxLayout()
        tool_row.setSpacing(6)
        self._btn_lasso = QPushButton(tr("lasso_freehand"))
        self._btn_lasso.setCheckable(True)
        self._btn_oval = QPushButton(tr("lasso_oval"))
        self._btn_oval.setCheckable(True)
        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        self._tool_group.addButton(self._btn_lasso, 0)
        self._tool_group.addButton(self._btn_oval, 1)
        if self._view.mask_type == "lasso":
            self._btn_lasso.setChecked(True)
        else:
            self._btn_oval.setChecked(True)
        self._tool_group.idClicked.connect(self._on_tool_changed)
        tool_row.addWidget(self._btn_lasso)
        tool_row.addWidget(self._btn_oval)
        pl.addLayout(tool_row)

        tip = QLabel(tr("lasso_draw_hint"))
        tip.setProperty("role", "muted")
        tip.setWordWrap(True)
        pl.addWidget(tip)

        self._preview_chk = QCheckBox(tr("lasso_preview_feather"))
        self._preview_chk.toggled.connect(self._on_preview_toggled)
        pl.addWidget(self._preview_chk)

        pl.addWidget(make_divider())

        self._feather_slider = SliderRow(
            tr("mosaic_feather"), 0, 100, item.feather, step=1, unit="%", default_val=22
        )
        self._feather_slider.value_changed.connect(self._on_feather_changed)
        pl.addWidget(self._feather_slider)

        self._black_slider = SliderRow(
            tr("mosaic_black_cut"), 0, 80, item.black_cut, step=1, unit="", default_val=10
        )
        self._black_slider.value_changed.connect(self._on_black_changed)
        pl.addWidget(self._black_slider)

        # Blend Mode
        bm_lbl = QLabel(tr("mosaic_blend_mode"))
        bm_lbl.setStyleSheet("color: #a3a3a3;")
        pl.addWidget(bm_lbl)

        bm_row = QHBoxLayout()
        bm_row.setSpacing(5)
        self._bm_btns = {}
        self._bm_group = QButtonGroup(self)
        self._bm_group.setExclusive(True)
        for idx, (bid, blabel) in enumerate(
            [("screen", "Screen"), ("lighten", "Lighten"), ("normal", "Normal")]
        ):
            b = QPushButton(blabel)
            b.setCheckable(True)
            b.setChecked(item.blend_mode == bid)
            self._bm_group.addButton(b, idx)
            self._bm_btns[bid] = b
            bm_row.addWidget(b)
        pl.addLayout(bm_row)

        pl.addWidget(make_divider())

        # Catalog Label
        lbl_title = QLabel(tr("mosaic_item_label"))
        lbl_title.setStyleSheet("color: #a3a3a3;")
        pl.addWidget(lbl_title)
        self._label_input = QLineEdit(item.label)
        self._label_input.setPlaceholderText("NGC2237, M45, RED MOON...")
        pl.addWidget(self._label_input)

        self._show_label_chk = QCheckBox(tr("mosaic_show_item_label"))
        self._show_label_chk.setChecked(item.show_label)
        pl.addWidget(self._show_label_chk)

        reset_btn = QPushButton(tr("lasso_reset_mask"))
        reset_btn.clicked.connect(self._reset_mask)
        pl.addWidget(reset_btn)

        pl.addStretch()

        if batch_total > 1 and batch_index < batch_total:
            skip_rest_btn = QPushButton(tr("lasso_skip_rest"))
            skip_rest_btn.clicked.connect(self._skip_rest)
            pl.addWidget(skip_rest_btn)

        # Footer Cancel / Apply
        foot = QHBoxLayout()
        cancel_btn = QPushButton(tr("export_cancel"))
        cancel_btn.clicked.connect(self.reject)
        ok_label = (
            tr("lasso_apply_next")
            if (batch_total > 1 and batch_index < batch_total)
            else tr("lasso_apply")
        )
        ok_btn = QPushButton(ok_label)
        ok_btn.setProperty("role", "primary")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._apply_and_accept)
        foot.addWidget(cancel_btn)
        foot.addWidget(ok_btn, 1)
        pl.addLayout(foot)

        root.addWidget(panel)

        self._show_intro_popup = show_intro_popup

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        if self._show_intro_popup:
            self._show_intro_popup = False
            from PySide6.QtCore import QTimer
            QTimer.singleShot(40, self._display_intro_popup)

    def _display_intro_popup(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("lasso_intro_title"))
        dlg.setModal(True)
        dlg.setFixedWidth(360)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        t = QLabel(tr("lasso_intro_title"))
        t.setStyleSheet("font-size: 14px; font-weight: 700; color: #f5f5f5;")
        msg = QLabel(tr("lasso_intro_msg"))
        msg.setWordWrap(True)
        msg.setStyleSheet("color: #cccccc; font-size: 12px; line-height: 1.4;")

        ok_btn = QPushButton(tr("lasso_intro_ok"))
        ok_btn.setProperty("role", "primary")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(dlg.accept)

        lay.addWidget(t)
        lay.addWidget(msg)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(ok_btn)
        lay.addLayout(row)
        dlg.exec()

    def _on_tool_changed(self, idx: int) -> None:
        self._view.mask_type = "lasso" if idx == 0 else "ellipse"
        self._preview_chk.setChecked(False)
        self._view.preview_feather = False
        self._view.rebuild()

    def _on_preview_toggled(self, checked: bool) -> None:
        self._view.preview_feather = checked
        self._view.rebuild()

    def _on_feather_changed(self, val: float) -> None:
        self._view.feather = val
        if self._view.preview_feather:
            self._view.rebuild()

    def _on_black_changed(self, val: float) -> None:
        self._view.black_cut = round(val)
        if self._view.preview_feather:
            self._view.rebuild()

    def _reset_mask(self) -> None:
        self._view.mask_type = "ellipse"
        self._view.ellipse_rect = (0.04, 0.04, 0.92, 0.92)
        self._view.lasso_points = []
        self._btn_oval.setChecked(True)
        self._preview_chk.setChecked(False)
        self._view.preview_feather = False
        self._view.rebuild()

    def _skip_rest(self) -> None:
        self._apply_state_to_item()
        self.done(self.RESULT_SKIP_REST)

    def _apply_state_to_item(self) -> None:
        # If user chose Freehand Lasso but didn't draw a polygon yet, fall back to Oval cleanly
        if self._view.mask_type == "lasso" and len(self._view.lasso_points) < 3:
            self._item.mask_type = "ellipse"
            self._item.lasso_points = []
        else:
            self._item.mask_type = self._view.mask_type
            self._item.lasso_points = list(self._view.lasso_points)
        self._item.ellipse_rect = self._view.ellipse_rect
        self._item.feather = round(self._feather_slider.value(), 1)
        self._item.black_cut = round(self._black_slider.value())
        for bid, btn in self._bm_btns.items():
            if btn.isChecked():
                self._item.blend_mode = bid
                break
        self._item.label = self._label_input.text().strip()
        self._item.show_label = self._show_label_chk.isChecked()

    def _apply_and_accept(self) -> None:
        self._apply_state_to_item()
        self.accept()
