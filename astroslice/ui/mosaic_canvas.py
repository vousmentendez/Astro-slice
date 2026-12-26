from __future__ import annotations

import math
from typing import Dict, List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
)

from ..background import paint_canvas_background
from ..exporter import compute_watermark_rect, render_watermark_layer
from ..geometry import clamp, get_mosaic_logical_dimensions
from ..i18n import tr
from ..image_utils import is_supported_image
from ..models import MosaicItem, MosaicSettings, WatermarkConfig
from ..mosaic_renderer import composition_mode_for_blend, draw_mosaic_label
from ..presets import get_safe_area_for_preset


class MosaicCanvasView(QGraphicsView):
    """
    Interactive QGraphicsView for Seamless Nebula Mosaic.
    - Composites feathered cutouts with real Screen / Lighten / Normal blend modes at 60fps
    - Drag & drop multiple JPG/JPEG/PNG files directly from Windows Explorer
    - Click to select, drag to move, wheel to resize, Shift+wheel to rotate, double-click for Lasso
    - Drag watermark freely on canvas
    """

    files_dropped = Signal(list)  # List[str]
    empty_clicked = Signal()
    item_selected = Signal(int)  # -1 = none
    item_double_clicked = Signal(int)
    item_transformed = Signal(int, float, float, float, float)  # idx, pos_x, pos_y, scale, rot
    expand_lasso_drawn = Signal(int, list)  # idx, List[Tuple[float, float]] normalized canvas pts
    watermark_moved = Signal(float, float)
    zoom_scale_changed = Signal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setBackgroundBrush(QBrush(QColor("#121212")))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        self._settings = MosaicSettings()
        self._items: List[MosaicItem] = []
        self._cutouts: Dict[str, QImage] = {}  # item_id -> premultiplied ARGB32 cutout QImage
        self._pixmaps: Dict[str, QPixmap] = {}
        self._selected_index: Optional[int] = None
        self._last_canvas_dims: tuple[int, int] = (0, 0)

        self._watermark = WatermarkConfig()
        self._logo_pixmap: Optional[QPixmap] = None
        self._wm_rect: Optional[QRectF] = None

        self._expansion_overlay: Optional[QImage] = None
        self._show_expansion_overlay: bool = False
        self._lasso_fill_mode: bool = False
        self._live_lasso_pts: List[QPointF] = []
        self._live_lasso_item: Optional[QGraphicsPathItem] = None

        self._zoom_mode: str = "fit"
        self._manual_scale: float = 1.0

        self._drag_kind: Optional[str] = None  # 'item' | 'watermark'
        self._drag_idx: int = -1
        self._drag_start = QPointF()
        self._drag_orig_pos = QPointF()
        self._hovering_wm: bool = False

    def set_lasso_fill_mode(self, enabled: bool) -> None:
        self._lasso_fill_mode = enabled
        self._live_lasso_pts = []
        self._live_lasso_item = None
        self.setCursor(
            Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor
        )

    def set_state(
        self,
        settings: MosaicSettings,
        items: List[MosaicItem],
        cutouts: Dict[str, QImage],
        selected_index: Optional[int],
        watermark: WatermarkConfig,
        logo_pixmap: Optional[QPixmap],
        expansion_overlay: Optional[QImage] = None,
        show_expansion_overlay: bool = False,
        pixmaps: Optional[Dict[str, QPixmap]] = None,
    ) -> None:
        self._settings = settings
        self._items = items
        self._cutouts = cutouts
        if pixmaps is not None:
            self._pixmaps = pixmaps
        self._selected_index = selected_index
        self._watermark = watermark
        self._logo_pixmap = logo_pixmap
        self._expansion_overlay = expansion_overlay
        self._show_expansion_overlay = show_expansion_overlay
        self.rebuild_scene()

    def set_zoom_fit(self) -> None:
        self._zoom_mode = "fit"
        self._apply_zoom()

    def zoom_in(self) -> None:
        current = self.transform().m11()
        self._zoom_mode = "manual"
        self._manual_scale = clamp(current * 1.2, 0.05, 5.0)
        self._apply_zoom()

    def zoom_out(self) -> None:
        current = self.transform().m11()
        self._zoom_mode = "manual"
        self._manual_scale = clamp(current / 1.2, 0.05, 5.0)
        self._apply_zoom()

    def _apply_zoom(self) -> None:
        w, h = get_mosaic_logical_dimensions(self._settings)
        if w <= 0 or h <= 0:
            return
        if self._zoom_mode == "fit":
            margin = max(24.0, min(w, h) * 0.03)
            self.fitInView(
                QRectF(-margin, -margin, w + margin * 2, h + margin * 2),
                Qt.AspectRatioMode.KeepAspectRatio,
            )
        else:
            self.resetTransform()
            self.scale(self._manual_scale, self._manual_scale)
        self.zoom_scale_changed.emit(self.transform().m11())

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._zoom_mode == "fit":
            self._apply_zoom()

    def _item_rect_on_canvas(self, item: MosaicItem, w: float, h: float) -> QRectF:
        cut = self._cutouts.get(item.item_id)
        if cut is not None and not cut.isNull() and cut.width() > 0:
            aspect = cut.width() / float(cut.height())
        else:
            aspect = item.cutout_aspect()
        draw_w = max(12.0, item.scale * w)
        draw_h = draw_w / max(0.1, aspect)
        cx = item.pos_x * w
        cy = item.pos_y * h
        return QRectF(cx - draw_w / 2.0, cy - draw_h / 2.0, draw_w, draw_h)

    def _hit_test_item(self, pt: QPointF, w: float, h: float) -> int:
        # Check from top-most layer down
        for i in range(len(self._items) - 1, -1, -1):
            it = self._items[i]
            rect = self._item_rect_on_canvas(it, w, h)
            # Elliptical hit test inside bounding box feels natural for nebulae
            cx, cy = rect.center().x(), rect.center().y()
            rx = max(16.0, rect.width() * 0.48)
            ry = max(16.0, rect.height() * 0.48)
            dx = pt.x() - cx
            dy = pt.y() - cy
            if it.rotation != 0.0:
                rad = math.radians(-it.rotation)
                cos_r, sin_r = math.cos(rad), math.sin(rad)
                dx, dy = dx * cos_r - dy * sin_r, dx * sin_r + dy * cos_r
            if (dx * dx) / (rx * rx) + (dy * dy) / (ry * ry) <= 1.0:
                return i
        return -1

    def rebuild_scene(self) -> None:
        w, h = get_mosaic_logical_dimensions(self._settings)
        self._scene.clear()
        self._live_lasso_item = None
        self._scene.setSceneRect(QRectF(0, 0, w, h))
        self._wm_rect = None

        # Composite all feathered cutouts with real blend modes onto one QImage
        comp = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        comp.fill(QColor(self._settings.background_color or "#030305"))

        painter = QPainter(comp)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        bg_paths = [it.image.file_path for it in self._items if it.image is not None]
        paint_canvas_background(
            painter=painter,
            width=float(w),
            height=float(h),
            bg_mode=self._settings.bg_mode,
            bg_color=self._settings.background_color or "#030305",
            bg_blur=self._settings.bg_blur,
            bg_dim=self._settings.bg_dim,
            image_paths=bg_paths,
            pixmaps_cache=self._pixmaps,
        )

        # Composite nebulae on a transparent foreground layer first so Blurred Photo backdrop
        # ONLY fills the empty spaces/feathered edges and NEVER washes out the nebulae!
        fg_layer = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        fg_layer.fill(Qt.GlobalColor.transparent)
        fg_painter = QPainter(fg_layer)
        fg_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fg_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        labels_to_draw = []
        for it in self._items:
            cut = self._cutouts.get(it.item_id)
            if cut is None or cut.isNull():
                continue
            rect = self._item_rect_on_canvas(it, float(w), float(h))
            cx, cy = rect.center().x(), rect.center().y()

            fg_painter.save()
            fg_painter.setCompositionMode(composition_mode_for_blend(it.blend_mode))
            fg_painter.translate(cx, cy)
            if it.rotation != 0.0:
                fg_painter.rotate(it.rotation)
            fg_painter.drawImage(
                QRectF(-rect.width() / 2.0, -rect.height() / 2.0, rect.width(), rect.height()),
                cut,
            )
            fg_painter.restore()

            if self._settings.show_labels and it.show_label and it.label.strip():
                labels_to_draw.append((it.label.strip(), cx, cy + rect.height() * 0.44))

        fg_painter.end()

        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.drawImage(0, 0, fg_layer)

        for text, lx, ly in labels_to_draw:
            draw_mosaic_label(painter, text, lx, ly, float(w), self._settings)

        painter.end()

        # Add composite canvas pixmap to scene
        comp_item = QGraphicsPixmapItem(QPixmap.fromImage(comp))
        comp_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(comp_item)

        # Optional translucent RED proposed expansion highlight overlay
        if (
            self._show_expansion_overlay
            and self._expansion_overlay is not None
            and not self._expansion_overlay.isNull()
        ):
            scaled_ov = self._expansion_overlay.scaled(
                w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            ov_item = QGraphicsPixmapItem(QPixmap.fromImage(scaled_ov))
            ov_item.setZValue(22)
            self._scene.addItem(ov_item)

        # Subtle frame border
        frame = QGraphicsRectItem(QRectF(0, 0, w, h))
        frame.setPen(QPen(QColor("#2c2c2c"), max(1.0, w * 0.001)))
        frame.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        frame.setZValue(5)
        self._scene.addItem(frame)

        # Empty state prompt
        if not self._items:
            title = QGraphicsSimpleTextItem(tr("mosaic_drop_title"))
            tf = QFont("Segoe UI")
            tf.setPixelSize(max(18, round(min(w, h) * 0.032)))
            tf.setBold(True)
            title.setFont(tf)
            title.setBrush(QBrush(QColor("#d4d4d4")))
            tb = title.boundingRect()
            title.setPos((w - tb.width()) / 2.0, h / 2.0 - tb.height() * 1.1)
            title.setZValue(10)
            self._scene.addItem(title)

            sub = QGraphicsSimpleTextItem(tr("mosaic_drop_sub"))
            sf = QFont("Segoe UI")
            sf.setPixelSize(max(13, round(min(w, h) * 0.020)))
            sub.setFont(sf)
            sub.setBrush(QBrush(QColor("#737373")))
            sb = sub.boundingRect()
            sub.setPos((w - sb.width()) / 2.0, h / 2.0 + tb.height() * 0.25)
            sub.setZValue(10)
            self._scene.addItem(sub)

        # Optional Safe Area guide (e.g., YouTube Channel Banner)
        safe = get_safe_area_for_preset(self._settings.aspect_preset)
        if safe is not None:
            sx, sy, sw, sh = safe
            safe_rect = QGraphicsRectItem(QRectF(sx * w, sy * h, sw * w, sh * h))
            spen = QPen(QColor(255, 255, 255, 95), max(1.5, w * 0.0012), Qt.PenStyle.DashLine)
            safe_rect.setPen(spen)
            safe_rect.setZValue(15)
            self._scene.addItem(safe_rect)

        # Optional Instagram Carousel Split guides (preview-only)
        splits = max(1, min(10, int(self._settings.carousel_splits)))
        if splits > 1:
            split_pen = QPen(
                QColor(110, 215, 255, 185),
                max(2.0, max(w, h) * 0.0018),
                Qt.PenStyle.DashLine,
            )
            slide_w = w / float(splits)
            badge_font = QFont("Segoe UI")
            badge_font.setPixelSize(max(13, round(min(w, h) * 0.022)))
            badge_font.setBold(True)
            for k in range(splits):
                if k > 0:
                    sx = k * slide_w
                    sline = QGraphicsLineItem(sx, 0.0, sx, float(h))
                    sline.setPen(split_pen)
                    sline.setZValue(26)
                    self._scene.addItem(sline)
                lbl = QGraphicsSimpleTextItem(f"{k + 1}/{splits}")
                lbl.setFont(badge_font)
                lbl.setBrush(QBrush(QColor(110, 215, 255, 215)))
                lb = lbl.boundingRect()
                lbl.setPos(k * slide_w + (slide_w - lb.width()) / 2.0, max(10.0, h * 0.014))
                lbl.setZValue(27)
                self._scene.addItem(lbl)

        # Selection indicator on active nebula
        if (
            self._selected_index is not None
            and 0 <= self._selected_index < len(self._items)
        ):
            sel_it = self._items[self._selected_index]
            sel_r = self._item_rect_on_canvas(sel_it, float(w), float(h))
            sel_box = QGraphicsRectItem(
                QRectF(-sel_r.width() / 2.0, -sel_r.height() / 2.0, sel_r.width(), sel_r.height())
            )
            sel_box.setPos(sel_r.center())
            sel_box.setRotation(sel_it.rotation)
            pen = QPen(QColor(255, 255, 255, 165), max(1.8, max(w, h) * 0.0016), Qt.PenStyle.DashLine)
            sel_box.setPen(pen)
            sel_box.setZValue(30)
            self._scene.addItem(sel_box)

        # Watermark layer
        if self._watermark.enabled:
            logo_qimg = (
                self._logo_pixmap.toImage()
                if self._logo_pixmap is not None and not self._logo_pixmap.isNull()
                else None
            )
            logo_size = (logo_qimg.width(), logo_qimg.height()) if logo_qimg is not None else None
            self._wm_rect = compute_watermark_rect(w, h, self._watermark, logo_size)
            rendered = render_watermark_layer(w, h, self._watermark, logo_qimg)
            if rendered is not None:
                wm_qimg, draw_rect = rendered
                wm_item = QGraphicsPixmapItem(QPixmap.fromImage(wm_qimg))
                wm_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                wm_item.setPos(draw_rect.topLeft())
                wm_item.setZValue(100)
                self._scene.addItem(wm_item)

                if (self._hovering_wm or self._drag_kind == "watermark") and self._wm_rect:
                    pad = max(5.0, w * 0.004)
                    box = QGraphicsRectItem(self._wm_rect.adjusted(-pad, -pad, pad, pad))
                    dash = QPen(QColor(255, 255, 255, 190), max(1.5, w * 0.0014), Qt.PenStyle.DashLine)
                    box.setPen(dash)
                    box.setZValue(101)
                    self._scene.addItem(box)

        if (w, h) != self._last_canvas_dims:
            self._last_canvas_dims = (w, h)
            self._apply_zoom()

    def _is_point_in_watermark(self, pt: QPointF) -> bool:
        if not self._watermark.enabled or self._wm_rect is None:
            return False
        w, _ = get_mosaic_logical_dimensions(self._settings)
        pad = max(10.0, w * 0.008)
        return self._wm_rect.adjusted(-pad, -pad, pad, pad).contains(pt)

    # --- Mouse Interactions ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if not self._items:
                self.empty_clicked.emit()
                event.accept()
                return

            pt = self.mapToScene(event.position().toPoint())
            w, h = get_mosaic_logical_dimensions(self._settings)

            # Direct freehand Lasso Fill mode on selected nebula
            if (
                self._lasso_fill_mode
                and self._selected_index is not None
                and 0 <= self._selected_index < len(self._items)
            ):
                clamped = QPointF(clamp(pt.x(), 0.0, float(w)), clamp(pt.y(), 0.0, float(h)))
                self._drag_kind = "lasso_fill"
                self._drag_idx = self._selected_index
                self._live_lasso_pts = [clamped]
                self._update_live_lasso_path(w, h)
                event.accept()
                return

            if self._is_point_in_watermark(pt) and self._wm_rect is not None:
                self._drag_kind = "watermark"
                self._drag_start = pt
                self._drag_orig_pos = self._wm_rect.center()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return

            idx = self._hit_test_item(pt, float(w), float(h))
            if idx >= 0:
                self.item_selected.emit(idx)
                it = self._items[idx]
                self._drag_kind = "item"
                self._drag_idx = idx
                self._drag_start = pt
                self._drag_orig_pos = QPointF(it.pos_x * w, it.pos_y * h)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
            else:
                self.item_selected.emit(-1)

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._items:
            pt = self.mapToScene(event.position().toPoint())
            w, h = get_mosaic_logical_dimensions(self._settings)
            idx = self._hit_test_item(pt, float(w), float(h))
            if idx >= 0:
                self.item_double_clicked.emit(idx)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pt = self.mapToScene(event.position().toPoint())
        w, h = get_mosaic_logical_dimensions(self._settings)

        if self._drag_kind == "lasso_fill":
            clamped = QPointF(clamp(pt.x(), 0.0, float(w)), clamp(pt.y(), 0.0, float(h)))
            if not self._live_lasso_pts or math.hypot(
                clamped.x() - self._live_lasso_pts[-1].x(),
                clamped.y() - self._live_lasso_pts[-1].y(),
            ) >= max(4.0, w * 0.005):
                self._live_lasso_pts.append(clamped)
                self._update_live_lasso_path(w, h)
            event.accept()
            return

        if self._drag_kind == "watermark":
            dx = pt.x() - self._drag_start.x()
            dy = pt.y() - self._drag_start.y()
            nx = clamp(self._drag_orig_pos.x() + dx, 0.0, float(w)) / float(w)
            ny = clamp(self._drag_orig_pos.y() + dy, 0.0, float(h)) / float(h)
            self.watermark_moved.emit(nx, ny)
            event.accept()
            return

        if self._drag_kind == "item" and 0 <= self._drag_idx < len(self._items):
            dx = pt.x() - self._drag_start.x()
            dy = pt.y() - self._drag_start.y()
            it = self._items[self._drag_idx]
            nx = clamp((self._drag_orig_pos.x() + dx) / float(w), -0.1, 1.1)
            ny = clamp((self._drag_orig_pos.y() + dy) / float(h), -0.1, 1.1)
            self.item_transformed.emit(self._drag_idx, nx, ny, it.scale, it.rotation)
            event.accept()
            return

        hover_wm = self._is_point_in_watermark(pt)
        if hover_wm != self._hovering_wm:
            self._hovering_wm = hover_wm
            self.rebuild_scene()

        if hover_wm and not self._lasso_fill_mode:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        elif self._lasso_fill_mode:
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif not self._items:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._hit_test_item(pt, float(w), float(h)) >= 0:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

        super().mouseMoveEvent(event)

    def _update_live_lasso_path(self, w: float, h: float) -> None:
        if self._live_lasso_item is not None:
            self._scene.removeItem(self._live_lasso_item)
            self._live_lasso_item = None
        if len(self._live_lasso_pts) < 2:
            return
        path = QPainterPath()
        path.addPolygon(QPolygonF(self._live_lasso_pts))
        item = QGraphicsPathItem(path)
        pen = QPen(QColor(255, 110, 110, 230), max(2.0, max(w, h) * 0.0022), Qt.PenStyle.DashLine)
        item.setPen(pen)
        item.setBrush(QBrush(QColor(255, 80, 80, 38)))
        item.setZValue(95)
        self._scene.addItem(item)
        self._live_lasso_item = item

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_kind == "lasso_fill":
            idx = self._drag_idx
            pts = list(self._live_lasso_pts)
            self._drag_kind = None
            self._drag_idx = -1
            self._live_lasso_pts = []
            if self._live_lasso_item is not None:
                self._scene.removeItem(self._live_lasso_item)
                self._live_lasso_item = None
            w, h = get_mosaic_logical_dimensions(self._settings)
            if len(pts) >= 4 and w > 0 and h > 0:
                norm_pts = [(p.x() / float(w), p.y() / float(h)) for p in pts]
                self.expand_lasso_drawn.emit(idx, norm_pts)
            event.accept()
            return
        if self._drag_kind is not None:
            self._drag_kind = None
            self._drag_idx = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.rebuild_scene()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
            return

        pt = self.mapToScene(event.position().toPoint())
        w, h = get_mosaic_logical_dimensions(self._settings)
        idx = self._hit_test_item(pt, float(w), float(h))
        target = idx if idx >= 0 else (self._selected_index if self._selected_index is not None else -1)
        if 0 <= target < len(self._items):
            it = self._items[target]
            if self._selected_index != target:
                self.item_selected.emit(target)
            if mods & Qt.KeyboardModifier.ShiftModifier:
                delta_rot = 5.0 if event.angleDelta().y() > 0 else -5.0
                new_rot = ((it.rotation + delta_rot + 180.0) % 360.0) - 180.0
                self.item_transformed.emit(target, it.pos_x, it.pos_y, it.scale, new_rot)
            else:
                factor = 1.07 if event.angleDelta().y() > 0 else 1.0 / 1.07
                new_scale = clamp(it.scale * factor, 0.06, 1.35)
                self.item_transformed.emit(target, it.pos_x, it.pos_y, new_scale, it.rotation)
            event.accept()
            return

        super().wheelEvent(event)

    # --- Windows Explorer Drag & Drop ---
    def _extract_paths(self, mime_data) -> List[str]:
        if not mime_data.hasUrls():
            return []
        out = []
        for url in mime_data.urls():
            if url.isLocalFile():
                p = url.toLocalFile()
                if is_supported_image(p):
                    out.append(p)
        return out

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._extract_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = self._extract_paths(event.mimeData())
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            event.ignore()
