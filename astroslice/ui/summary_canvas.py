from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
)

from ..exporter import compute_watermark_rect, render_watermark_layer
from ..geometry import clamp, get_summary_logical_dimensions
from ..image_utils import is_supported_image
from ..models import SummarySettings, SummarySlot, WatermarkConfig
from ..summary_renderer import SummarySlotGeometry, render_summary_to_painter


class SummaryCanvasView(QGraphicsView):
    """
    Interactive QGraphicsView for the Year-End Numbered Summary (01..12) layout.
    - Drag & drop JPG/PNG/TIFF directly onto any numbered slot
    - Click to select, drag to pan photo inside slot, mouse wheel to zoom photo
    - Drag watermark freely on canvas
    """

    slot_selected = Signal(int)  # -1 = none
    slot_transformed = Signal(int, float, float, float)  # idx, offset_x, offset_y, scale
    files_dropped_on_slot = Signal(int, list)  # slot_idx, List[str]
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

        self._settings = SummarySettings()
        self._slots: List[SummarySlot] = []
        self._pixmaps: Dict[str, QPixmap] = {}
        self._qimages: Dict[str, QImage] = {}
        self._geoms: List[SummarySlotGeometry] = []
        self._selected_index: Optional[int] = 0
        self._hovered_drop_index: Optional[int] = None

        self._watermark = WatermarkConfig()
        self._logo_pixmap: Optional[QPixmap] = None
        self._wm_rect: Optional[QRectF] = None

        self._zoom_mode: str = "fit"
        self._manual_scale: float = 1.0

        self._drag_kind: Optional[str] = None
        self._drag_idx: int = -1
        self._drag_start = QPointF()
        self._drag_orig_ox: float = 0.0
        self._drag_orig_oy: float = 0.0
        self._drag_orig_wm_center = QPointF()
        self._hovering_wm: bool = False

    def set_state(
        self,
        settings: SummarySettings,
        slots: List[SummarySlot],
        pixmaps: Dict[str, QPixmap],
        selected_index: Optional[int],
        watermark: WatermarkConfig,
        logo_pixmap: Optional[QPixmap],
    ) -> None:
        self._settings = settings
        self._slots = slots
        self._pixmaps = pixmaps
        # Cache QImages for fast QPainter preview rendering
        for slot in slots[: settings.slot_count]:
            if slot.image and slot.image.file_path in pixmaps:
                fp = slot.image.file_path
                if fp not in self._qimages:
                    self._qimages[fp] = pixmaps[fp].toImage()
        self._selected_index = selected_index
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

    def _apply_zoom(self) -> None:
        w, h = get_summary_logical_dimensions(self._settings)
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

    def rebuild_scene(self) -> None:
        w, h = get_summary_logical_dimensions(self._settings)
        self._scene.clear()
        self._scene.setSceneRect(QRectF(0, 0, w, h))
        self._wm_rect = None

        logo_qimg = (
            self._logo_pixmap.toImage()
            if self._logo_pixmap is not None and not self._logo_pixmap.isNull()
            else None
        )
        logo_size = (logo_qimg.width(), logo_qimg.height()) if logo_qimg is not None else None
        wm_layer = None
        if self._watermark.enabled:
            self._wm_rect = compute_watermark_rect(w, h, self._watermark, logo_size)
            wm_layer = render_watermark_layer(w, h, self._watermark, logo_qimg)

        canvas_img = QImage(w, h, QImage.Format.Format_RGBA8888)
        painter = QPainter(canvas_img)
        self._geoms = render_summary_to_painter(
            painter=painter,
            width=float(w),
            height=float(h),
            settings=self._settings,
            slots=self._slots,
            images_by_path=self._qimages,
            pixmaps_cache=self._pixmaps,
            is_export=False,
            selected_index=self._selected_index,
            hovered_drop_index=self._hovered_drop_index,
            watermark_layer=wm_layer,
        )
        painter.end()

        pix_item = QGraphicsPixmapItem(QPixmap.fromImage(canvas_img))
        pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(pix_item)

        border = QGraphicsRectItem(QRectF(0, 0, w, h))
        border.setPen(QPen(QColor("#2c2c2c"), max(1.0, w * 0.001)))
        border.setZValue(10)
        self._scene.addItem(border)

        if (self._hovering_wm or self._drag_kind == "watermark") and self._wm_rect is not None:
            pad = max(5.0, w * 0.004)
            box = QGraphicsRectItem(self._wm_rect.adjusted(-pad, -pad, pad, pad))
            dash = QPen(QColor(255, 255, 255, 195), max(1.5, w * 0.0014), Qt.PenStyle.DashLine)
            box.setPen(dash)
            box.setZValue(50)
            self._scene.addItem(box)

        self._apply_zoom()

    def _hit_test_slot(self, pt: QPointF) -> int:
        for g in self._geoms:
            if g.cell_rect.contains(pt):
                return g.index
        return -1

    def _is_point_in_watermark(self, pt: QPointF) -> bool:
        if not self._watermark.enabled or self._wm_rect is None:
            return False
        w, _ = get_summary_logical_dimensions(self._settings)
        pad = max(10.0, w * 0.008)
        return self._wm_rect.adjusted(-pad, -pad, pad, pad).contains(pt)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = self.mapToScene(event.position().toPoint())
            if self._is_point_in_watermark(pt) and self._wm_rect is not None:
                self._drag_kind = "watermark"
                self._drag_start = pt
                self._drag_orig_wm_center = self._wm_rect.center()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return

            idx = self._hit_test_slot(pt)
            if idx >= 0:
                self.slot_selected.emit(idx)
                slot = self._slots[idx]
                if slot.image is not None:
                    self._drag_kind = "slot"
                    self._drag_idx = idx
                    self._drag_start = pt
                    self._drag_orig_ox = slot.offset_x
                    self._drag_orig_oy = slot.offset_y
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
            else:
                self.slot_selected.emit(-1)

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pt = self.mapToScene(event.position().toPoint())
        w, h = get_summary_logical_dimensions(self._settings)

        if self._drag_kind == "watermark":
            dx = pt.x() - self._drag_start.x()
            dy = pt.y() - self._drag_start.y()
            nx = clamp(self._drag_orig_wm_center.x() + dx, 0.0, float(w)) / float(w)
            ny = clamp(self._drag_orig_wm_center.y() + dy, 0.0, float(h)) / float(h)
            self.watermark_moved.emit(nx, ny)
            event.accept()
            return

        if self._drag_kind == "slot" and 0 <= self._drag_idx < len(self._geoms):
            cell = self._geoms[self._drag_idx].cell_rect
            dx = pt.x() - self._drag_start.x()
            dy = pt.y() - self._drag_start.y()
            slot = self._slots[self._drag_idx]
            new_ox = clamp(self._drag_orig_ox + dx / max(1.0, cell.width()), -1.5, 1.5)
            new_oy = clamp(self._drag_orig_oy + dy / max(1.0, cell.height()), -1.5, 1.5)
            self.slot_transformed.emit(self._drag_idx, new_ox, new_oy, slot.scale)
            event.accept()
            return

        hover_wm = self._is_point_in_watermark(pt)
        if hover_wm != self._hovering_wm:
            self._hovering_wm = hover_wm
            self.rebuild_scene()

        if hover_wm:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            idx = self._hit_test_slot(pt)
            if idx >= 0 and self._slots[idx].image is not None:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_kind is not None:
            self._drag_kind = None
            self._drag_idx = -1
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

        pt = self.mapToScene(event.position().toPoint())
        idx = self._hit_test_slot(pt)
        target = idx if idx >= 0 else (self._selected_index if self._selected_index is not None else -1)
        if 0 <= target < len(self._slots) and self._slots[target].image is not None:
            slot = self._slots[target]
            if self._selected_index != target:
                self.slot_selected.emit(target)
            factor = 1.08 if event.angleDelta().y() > 0 else 1.0 / 1.08
            new_scale = clamp(slot.scale * factor, 0.25, 5.0)
            self.slot_transformed.emit(target, slot.offset_x, slot.offset_y, new_scale)
            event.accept()
            return

        super().wheelEvent(event)

    # --- Windows Explorer / Finder Drag & Drop ---
    def _extract_paths(self, mime_data) -> List[str]:
        if not mime_data.hasUrls():
            return []
        return [
            url.toLocalFile()
            for url in mime_data.urls()
            if url.isLocalFile() and is_supported_image(url.toLocalFile())
        ]

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if not self._extract_paths(event.mimeData()):
            event.ignore()
            return
        pt = self.mapToScene(event.position().toPoint())
        idx = self._hit_test_slot(pt)
        new_hover = idx if idx >= 0 else None
        if new_hover != self._hovered_drop_index:
            self._hovered_drop_index = new_hover
            self.rebuild_scene()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        if self._hovered_drop_index is not None:
            self._hovered_drop_index = None
            self.rebuild_scene()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        paths = self._extract_paths(event.mimeData())
        pt = self.mapToScene(event.position().toPoint())
        idx = self._hit_test_slot(pt)
        self._hovered_drop_index = None
        if paths:
            self.files_dropped_on_slot.emit(idx if idx >= 0 else 0, paths)
            event.acceptProposedAction()
        else:
            self.rebuild_scene()
            event.ignore()
