from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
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

from ..exporter import compute_watermark_rect, render_watermark_layer
from ..geometry import CROP_ASPECT_VALUES, clamp
from ..i18n import tr
from ..image_utils import is_supported_image
from ..models import CropRect, LoadedImage, WatermarkConfig

MIN_CROP_FRAC = 0.05


class CropCanvasView(QGraphicsView):
    """
    Interactive QGraphicsView for Single Image Crop & Watermark Preview.
    - Supports drag & drop from Windows Explorer
    - Visual crop box with darkened mask, rule-of-thirds, 8 resize handles, and aspect ratio lock
    - Preview mode displays the cropped frame and supports direct watermark dragging
    """

    file_dropped = Signal(str)
    empty_clicked = Signal()
    crop_changed = Signal(float, float, float, float)  # x, y, width, height (0..1)
    watermark_moved = Signal(float, float)  # normalized custom_x, custom_y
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

        self._image: Optional[LoadedImage] = None
        self._pixmap: Optional[QPixmap] = None
        self._crop = CropRect()
        self._aspect_preset: str = "free"
        self._preview_mode: bool = False

        self._watermark = WatermarkConfig()
        self._logo_pixmap: Optional[QPixmap] = None
        self._wm_rect: Optional[QRectF] = None

        self._zoom_mode: str = "fit"
        self._manual_scale: float = 1.0

        # Active drag state
        self._drag_handle: Optional[str] = None
        self._drag_start_scene = QPointF()
        self._drag_start_crop = CropRect()
        self._drag_orig_wm_center = QPointF()
        self._hovering_wm: bool = False

    def set_state(
        self,
        image: Optional[LoadedImage],
        pixmap: Optional[QPixmap],
        crop: CropRect,
        aspect_preset: str,
        preview_mode: bool,
        watermark: WatermarkConfig,
        logo_pixmap: Optional[QPixmap],
    ) -> None:
        self._image = image
        self._pixmap = pixmap
        self._crop = crop
        self._aspect_preset = aspect_preset
        self._preview_mode = preview_mode
        self._watermark = watermark
        self._logo_pixmap = logo_pixmap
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

    def _scene_dims(self) -> tuple[float, float]:
        if self._pixmap is None or self._pixmap.isNull():
            return 800.0, 520.0
        pw = float(self._pixmap.width())
        ph = float(self._pixmap.height())
        if self._preview_mode:
            return max(20.0, self._crop.width * pw), max(20.0, self._crop.height * ph)
        return pw, ph

    def _apply_zoom(self) -> None:
        w, h = self._scene_dims()
        if w <= 0 or h <= 0:
            return
        if self._zoom_mode == "fit":
            margin = max(24.0, min(w, h) * 0.04)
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

    def rebuild_scene(self) -> None:
        self._scene.clear()
        self._wm_rect = None

        if self._image is None or self._pixmap is None or self._pixmap.isNull():
            w, h = 640.0, 380.0
            self._scene.setSceneRect(QRectF(0, 0, w, h))

            box = QGraphicsRectItem(QRectF(0, 0, w, h))
            box.setBrush(QBrush(QColor("#1a1a1a")))
            pen = QPen(QColor("#3c3c3c"), 2.0, Qt.PenStyle.DashLine)
            box.setPen(pen)
            self._scene.addItem(box)

            title = QGraphicsSimpleTextItem(tr("single_drop_title"))
            tf = QFont("Segoe UI")
            tf.setPixelSize(18)
            tf.setBold(True)
            title.setFont(tf)
            title.setBrush(QBrush(QColor("#e5e5e5")))
            tb = title.boundingRect()
            title.setPos((w - tb.width()) / 2.0, h / 2.0 - 26)
            self._scene.addItem(title)

            sub = QGraphicsSimpleTextItem(tr("single_drop_sub"))
            sf = QFont("Segoe UI")
            sf.setPixelSize(13)
            sub.setFont(sf)
            sub.setBrush(QBrush(QColor("#808080")))
            sb = sub.boundingRect()
            sub.setPos((w - sb.width()) / 2.0, h / 2.0 + 8)
            self._scene.addItem(sub)

            self._apply_zoom()
            return

        pw = float(self._pixmap.width())
        ph = float(self._pixmap.height())

        logo_qimg = (
            self._logo_pixmap.toImage()
            if self._logo_pixmap is not None and not self._logo_pixmap.isNull()
            else None
        )
        logo_size = (logo_qimg.width(), logo_qimg.height()) if logo_qimg is not None else None

        if self._preview_mode:
            # Cropped preview mode
            sx = round(self._crop.x * pw)
            sy = round(self._crop.y * ph)
            sw = max(1, round(self._crop.width * pw))
            sh = max(1, round(self._crop.height * ph))
            cropped_pix = self._pixmap.copy(sx, sy, sw, sh)

            self._scene.setSceneRect(QRectF(0, 0, sw, sh))
            pix_item = QGraphicsPixmapItem(cropped_pix)
            pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            self._scene.addItem(pix_item)

            if self._watermark.enabled:
                self._wm_rect = compute_watermark_rect(sw, sh, self._watermark, logo_size)
                rendered = render_watermark_layer(sw, sh, self._watermark, logo_qimg)
                if rendered is not None:
                    wm_qimg, draw_rect = rendered
                    wm_item = QGraphicsPixmapItem(QPixmap.fromImage(wm_qimg))
                    wm_item.setPos(draw_rect.topLeft())
                    wm_item.setZValue(50)
                    self._scene.addItem(wm_item)

                    if (self._hovering_wm or self._drag_handle == "watermark") and self._wm_rect:
                        pad = max(4.0, sw * 0.004)
                        box = QGraphicsRectItem(self._wm_rect.adjusted(-pad, -pad, pad, pad))
                        dash = QPen(QColor(255, 255, 255, 200))
                        dash.setWidthF(max(1.5, sw * 0.0014))
                        dash.setStyle(Qt.PenStyle.DashLine)
                        box.setPen(dash)
                        box.setZValue(55)
                        self._scene.addItem(box)
        else:
            # Interactive Crop mode
            self._scene.setSceneRect(QRectF(0, 0, pw, ph))
            pix_item = QGraphicsPixmapItem(self._pixmap)
            pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            self._scene.addItem(pix_item)

            cx = self._crop.x * pw
            cy = self._crop.y * ph
            cw = self._crop.width * pw
            ch = self._crop.height * ph
            crop_qrect = QRectF(cx, cy, cw, ch)

            # Live watermark preview inside crop area
            if self._watermark.enabled:
                rendered = render_watermark_layer(
                    max(1, round(cw)), max(1, round(ch)), self._watermark, logo_qimg
                )
                if rendered is not None:
                    wm_qimg, draw_rect = rendered
                    clip_path = QPainterPath()
                    clip_path.addRect(crop_qrect)
                    clip_holder = QGraphicsPathItem(clip_path)
                    clip_holder.setPen(QPen(Qt.PenStyle.NoPen))
                    clip_holder.setFlag(
                        QGraphicsPathItem.GraphicsItemFlag.ItemClipsChildrenToShape, True
                    )
                    clip_holder.setZValue(10)
                    self._scene.addItem(clip_holder)

                    wm_item = QGraphicsPixmapItem(QPixmap.fromImage(wm_qimg), clip_holder)
                    wm_item.setPos(cx + draw_rect.x(), cy + draw_rect.y())

            # Darkened exterior mask
            outer_path = QPainterPath()
            outer_path.addRect(QRectF(0, 0, pw, ph))
            inner_path = QPainterPath()
            inner_path.addRect(crop_qrect)
            mask_item = QGraphicsPathItem(outer_path.subtracted(inner_path))
            mask_item.setBrush(QBrush(QColor(0, 0, 0, 168)))
            mask_item.setPen(QPen(Qt.PenStyle.NoPen))
            mask_item.setZValue(20)
            self._scene.addItem(mask_item)

            # Rule-of-thirds lines
            line_w = max(1.0, max(pw, ph) * 0.0012)
            grid_pen = QPen(QColor(255, 255, 255, 80), line_w)
            for frac in (1.0 / 3.0, 2.0 / 3.0):
                vx = cx + cw * frac
                hy = cy + ch * frac
                vl = QGraphicsLineItem(vx, cy, vx, cy + ch)
                vl.setPen(grid_pen)
                vl.setZValue(25)
                self._scene.addItem(vl)
                hl = QGraphicsLineItem(cx, hy, cx + cw, hy)
                hl.setPen(grid_pen)
                hl.setZValue(25)
                self._scene.addItem(hl)

            # Crop border
            border_pen = QPen(QColor(255, 255, 255, 235), max(1.5, max(pw, ph) * 0.0018))
            border_item = QGraphicsRectItem(crop_qrect)
            border_item.setPen(border_pen)
            border_item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            border_item.setZValue(30)
            self._scene.addItem(border_item)

            # 8 Handles (4 corners + 4 midpoints)
            hs = max(10.0, max(pw, ph) * 0.012)
            handle_brush = QBrush(QColor("#ffffff"))
            handle_pen = QPen(QColor("#121212"), max(1.0, hs * 0.14))
            for hx, hy in self._handle_positions(crop_qrect).values():
                h_rect = QGraphicsRectItem(hx - hs / 2.0, hy - hs / 2.0, hs, hs)
                h_rect.setBrush(handle_brush)
                h_rect.setPen(handle_pen)
                h_rect.setZValue(35)
                self._scene.addItem(h_rect)

        self._apply_zoom()

    def _handle_positions(self, r: QRectF) -> dict[str, tuple[float, float]]:
        return {
            "nw": (r.left(), r.top()),
            "n": (r.center().x(), r.top()),
            "ne": (r.right(), r.top()),
            "e": (r.right(), r.center().y()),
            "se": (r.right(), r.bottom()),
            "s": (r.center().x(), r.bottom()),
            "sw": (r.left(), r.bottom()),
            "w": (r.left(), r.center().y()),
        }

    def _hit_test_crop_handle(self, pt: QPointF) -> Optional[str]:
        if self._pixmap is None or self._pixmap.isNull():
            return None
        pw, ph = float(self._pixmap.width()), float(self._pixmap.height())
        r = QRectF(
            self._crop.x * pw,
            self._crop.y * ph,
            self._crop.width * pw,
            self._crop.height * ph,
        )
        tol = max(18.0, max(pw, ph) * 0.022)
        for name, (hx, hy) in self._handle_positions(r).items():
            if abs(pt.x() - hx) <= tol and abs(pt.y() - hy) <= tol:
                return name
        if r.contains(pt):
            return "move"
        return None

    def _cursor_for_handle(self, handle: Optional[str]) -> Qt.CursorShape:
        mapping = {
            "nw": Qt.CursorShape.SizeFDiagCursor,
            "se": Qt.CursorShape.SizeFDiagCursor,
            "ne": Qt.CursorShape.SizeBDiagCursor,
            "sw": Qt.CursorShape.SizeBDiagCursor,
            "n": Qt.CursorShape.SizeVerCursor,
            "s": Qt.CursorShape.SizeVerCursor,
            "e": Qt.CursorShape.SizeHorCursor,
            "w": Qt.CursorShape.SizeHorCursor,
            "move": Qt.CursorShape.SizeAllCursor,
            "watermark": Qt.CursorShape.SizeAllCursor,
        }
        return mapping.get(handle or "", Qt.CursorShape.ArrowCursor)

    def _is_point_in_watermark(self, pt: QPointF) -> bool:
        if not self._preview_mode or not self._watermark.enabled or self._wm_rect is None:
            return False
        w, _ = self._scene_dims()
        pad = max(10.0, w * 0.008)
        return self._wm_rect.adjusted(-pad, -pad, pad, pad).contains(pt)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._image is None:
                self.empty_clicked.emit()
                event.accept()
                return

            pt = self.mapToScene(event.position().toPoint())

            if self._preview_mode:
                if self._is_point_in_watermark(pt) and self._wm_rect is not None:
                    self._drag_handle = "watermark"
                    self._drag_start_scene = pt
                    self._drag_orig_wm_center = self._wm_rect.center()
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    event.accept()
                    return
            else:
                handle = self._hit_test_crop_handle(pt)
                if handle:
                    self._drag_handle = handle
                    self._drag_start_scene = pt
                    self._drag_start_crop = CropRect(
                        self._crop.x, self._crop.y, self._crop.width, self._crop.height
                    )
                    self.setCursor(self._cursor_for_handle(handle))
                    event.accept()
                    return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._image is None or self._pixmap is None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            super().mouseMoveEvent(event)
            return

        pt = self.mapToScene(event.position().toPoint())

        if self._drag_handle == "watermark":
            w, h = self._scene_dims()
            dx = pt.x() - self._drag_start_scene.x()
            dy = pt.y() - self._drag_start_scene.y()
            nx = clamp(self._drag_orig_wm_center.x() + dx, 0.0, w) / w
            ny = clamp(self._drag_orig_wm_center.y() + dy, 0.0, h) / h
            self.watermark_moved.emit(nx, ny)
            event.accept()
            return

        if self._drag_handle is not None and not self._preview_mode:
            self._update_crop_drag(pt)
            event.accept()
            return

        # Hover feedback
        if self._preview_mode:
            hover_wm = self._is_point_in_watermark(pt)
            if hover_wm != self._hovering_wm:
                self._hovering_wm = hover_wm
                self.rebuild_scene()
            self.setCursor(
                Qt.CursorShape.SizeAllCursor if hover_wm else Qt.CursorShape.ArrowCursor
            )
        else:
            handle = self._hit_test_crop_handle(pt)
            self.setCursor(self._cursor_for_handle(handle))

        super().mouseMoveEvent(event)

    def _update_crop_drag(self, pt: QPointF) -> None:
        assert self._pixmap is not None and self._image is not None
        pw, ph = float(self._pixmap.width()), float(self._pixmap.height())
        dx = (pt.x() - self._drag_start_scene.x()) / pw
        dy = (pt.y() - self._drag_start_scene.y()) / ph
        s = self._drag_start_crop
        h = self._drag_handle or ""

        if h == "move":
            nx = clamp(s.x + dx, 0.0, 1.0 - s.width)
            ny = clamp(s.y + dy, 0.0, 1.0 - s.height)
            self.crop_changed.emit(nx, ny, s.width, s.height)
            return

        left = s.x
        right = s.x + s.width
        top = s.y
        bottom = s.y + s.height

        if "w" in h:
            left = clamp(s.x + dx, 0.0, right - MIN_CROP_FRAC)
        if "e" in h:
            right = clamp(s.x + s.width + dx, left + MIN_CROP_FRAC, 1.0)
        if "n" in h:
            top = clamp(s.y + dy, 0.0, bottom - MIN_CROP_FRAC)
        if "s" in h:
            bottom = clamp(s.y + s.height + dy, top + MIN_CROP_FRAC, 1.0)

        locked_ratio = CROP_ASPECT_VALUES.get(self._aspect_preset)
        if locked_ratio is not None:
            img_aspect = self._image.natural_width / max(1, self._image.natural_height)
            norm_ratio = locked_ratio / img_aspect
            new_w = right - left
            new_h = bottom - top

            if h in ("n", "s"):
                new_w = new_h * norm_ratio
                cx = (s.x + s.x + s.width) / 2.0
                left = cx - new_w / 2.0
                right = cx + new_w / 2.0
                if left < 0.0:
                    left, right = 0.0, new_w
                if right > 1.0:
                    right, left = 1.0, 1.0 - new_w
                if left < 0.0:
                    left, right = 0.0, 1.0
                    new_w = 1.0
                    new_h = new_w / norm_ratio
                    if h == "n":
                        top = bottom - new_h
                    else:
                        bottom = top + new_h
            elif h in ("e", "w"):
                new_h = new_w / norm_ratio
                cy = (s.y + s.y + s.height) / 2.0
                top = cy - new_h / 2.0
                bottom = cy + new_h / 2.0
                if top < 0.0:
                    top, bottom = 0.0, new_h
                if bottom > 1.0:
                    bottom, top = 1.0, 1.0 - new_h
                if top < 0.0:
                    top, bottom = 0.0, 1.0
                    new_h = 1.0
                    new_w = new_h * norm_ratio
                    if h == "w":
                        left = right - new_w
                    else:
                        right = left + new_w
            else:
                new_h = new_w / norm_ratio
                if "n" in h:
                    top = bottom - new_h
                    if top < 0.0:
                        top = 0.0
                        new_h = bottom
                        new_w = new_h * norm_ratio
                        if "w" in h:
                            left = right - new_w
                        else:
                            right = left + new_w
                else:
                    bottom = top + new_h
                    if bottom > 1.0:
                        bottom = 1.0
                        new_h = 1.0 - top
                        new_w = new_h * norm_ratio
                        if "w" in h:
                            left = right - new_w
                        else:
                            right = left + new_w

        nx = clamp(left, 0.0, 1.0 - MIN_CROP_FRAC)
        ny = clamp(top, 0.0, 1.0 - MIN_CROP_FRAC)
        nw = clamp(right - left, MIN_CROP_FRAC, 1.0 - nx)
        nh = clamp(bottom - top, MIN_CROP_FRAC, 1.0 - ny)
        self.crop_changed.emit(nx, ny, nw, nh)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_handle is not None:
            self._drag_handle = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.rebuild_scene()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    # --- Windows Explorer Drag & Drop ---
    def _first_supported_path(self, mime_data) -> Optional[str]:
        if not mime_data.hasUrls():
            return None
        for url in mime_data.urls():
            if url.isLocalFile():
                p = url.toLocalFile()
                if is_supported_image(p):
                    return p
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._first_supported_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._first_supported_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        path = self._first_supported_path(event.mimeData())
        if path:
            self.file_dropped.emit(path)
            event.acceptProposedAction()
        else:
            event.ignore()
