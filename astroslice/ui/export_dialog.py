from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QRectF, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..exporter import export_diagonal_grid, export_single_cropped, render_watermark_layer
from ..geometry import compute_dims_for_long_edge, get_grid_aspect_ratio
from ..i18n import tr
from ..models import CropRect, GridSettings, LoadedImage, StripItem, WatermarkConfig
from .widgets import SliderRow, make_divider

PRESET_LONG_EDGES = {
    "2k": 2560,
    "4k": 3840,
    "8k": 7680,
}


class _ExportWorker(QThread):
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        mode: str,
        output_path: str,
        width: int,
        height: int,
        grid_settings: GridSettings,
        strips: List[StripItem],
        single_image: Optional[LoadedImage],
        crop: CropRect,
        watermark_layer: Optional[Tuple[QImage, QRectF]],
        fmt: str,
        jpeg_quality: int,
    ) -> None:
        super().__init__()
        self._mode = mode
        self._output_path = output_path
        self._width = width
        self._height = height
        self._grid_settings = grid_settings
        self._strips = strips
        self._single_image = single_image
        self._crop = crop
        self._watermark_layer = watermark_layer
        self._fmt = fmt
        self._jpeg_quality = jpeg_quality

    def run(self) -> None:
        try:
            if self._mode == "grid":
                export_diagonal_grid(
                    output_path=self._output_path,
                    width=self._width,
                    height=self._height,
                    grid_settings=self._grid_settings,
                    strips=self._strips,
                    watermark_layer=self._watermark_layer,
                    fmt=self._fmt,
                    jpeg_quality=self._jpeg_quality,
                )
            else:
                if self._single_image is None:
                    raise RuntimeError("No image to export.")
                export_single_cropped(
                    output_path=self._output_path,
                    width=self._width,
                    height=self._height,
                    image_meta=self._single_image,
                    crop=self._crop,
                    watermark_layer=self._watermark_layer,
                    fmt=self._fmt,
                    jpeg_quality=self._jpeg_quality,
                )
            self.finished_ok.emit(self._output_path)
        except Exception as exc:
            self.failed.emit(str(exc))


class ExportDialog(QDialog):
    def __init__(
        self,
        mode: str,
        grid_settings: GridSettings,
        strips: List[StripItem],
        single_image: Optional[LoadedImage],
        crop: CropRect,
        watermark: WatermarkConfig,
        logo_pixmap: Optional[QPixmap],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("export_title"))
        self.setModal(True)
        self.setFixedWidth(445)

        self._mode = mode
        self._grid_settings = grid_settings
        self._strips = strips
        self._single_image = single_image
        self._crop = crop
        self._watermark = watermark
        self._logo_pixmap = logo_pixmap
        self._worker: Optional[_ExportWorker] = None
        self._syncing_dims = False

        if mode == "single" and single_image is not None:
            self._orig_w = max(1, round(crop.width * single_image.natural_width))
            self._orig_h = max(1, round(crop.height * single_image.natural_height))
        else:
            aspect = get_grid_aspect_ratio(grid_settings)
            self._orig_w, self._orig_h = compute_dims_for_long_edge(3840, aspect)

        self._aspect = self._orig_w / max(1, self._orig_h)
        self._res_preset = "original" if mode == "single" else "4k"
        self._format = "jpeg"

        self._build_ui()
        self._update_dim_summary()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        t = QLabel(tr("export_header"))
        t.setStyleSheet("font-size: 14px; font-weight: 600; color: #f5f5f5;")
        self._dims_lbl = QLabel("")
        self._dims_lbl.setProperty("role", "mono")
        hdr.addWidget(t)
        hdr.addWidget(self._dims_lbl)
        root.addLayout(hdr)

        root.addWidget(make_divider())

        res_sec = QLabel(tr("export_res_section"))
        res_sec.setProperty("role", "section")
        root.addWidget(res_sec)

        res_grid = QGridLayout()
        res_grid.setSpacing(6)
        self._res_btns: Dict[str, QPushButton] = {}

        options: List[Tuple[str, str]] = []
        if self._mode == "single":
            options.append(
                ("original", tr("export_res_orig", w=self._orig_w, h=self._orig_h))
            )
        options.extend(
            [
                ("2k", "2K (2560px)"),
                ("4k", "4K UHD (3840px)"),
                ("8k", "8K Ultra (7680px)"),
                ("custom", tr("export_res_custom")),
            ]
        )

        for idx, (pid, label) in enumerate(options):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(pid == self._res_preset)
            btn.clicked.connect(lambda checked=False, p=pid: self._select_res(p))
            self._res_btns[pid] = btn
            res_grid.addWidget(btn, idx // 2, idx % 2)
        root.addLayout(res_grid)

        self._custom_box = QWidget()
        cb_lay = QHBoxLayout(self._custom_box)
        cb_lay.setContentsMargins(0, 2, 0, 0)
        cb_lay.setSpacing(8)
        self._w_spin = QSpinBox()
        self._w_spin.setRange(100, 16000)
        self._w_spin.setPrefix("W: ")
        self._w_spin.setValue(self._orig_w)
        self._w_spin.valueChanged.connect(self._on_custom_w_changed)

        self._lock_chk = QCheckBox(tr("export_lock_ratio"))
        self._lock_chk.setChecked(True)

        self._h_spin = QSpinBox()
        self._h_spin.setRange(100, 16000)
        self._h_spin.setPrefix("H: ")
        self._h_spin.setValue(self._orig_h)
        self._h_spin.valueChanged.connect(self._on_custom_h_changed)

        cb_lay.addWidget(self._w_spin, 1)
        cb_lay.addWidget(self._lock_chk)
        cb_lay.addWidget(self._h_spin, 1)
        self._custom_box.setVisible(False)
        root.addWidget(self._custom_box)

        root.addWidget(make_divider())

        fmt_sec = QLabel(tr("export_fmt_section"))
        fmt_sec.setProperty("role", "section")
        root.addWidget(fmt_sec)

        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(8)
        self._btn_png = QPushButton(tr("export_fmt_png"))
        self._btn_png.setCheckable(True)
        self._btn_png.clicked.connect(lambda: self._select_format("png"))

        self._btn_jpg = QPushButton(tr("export_fmt_jpg"))
        self._btn_jpg.setCheckable(True)
        self._btn_jpg.setChecked(True)
        self._btn_jpg.clicked.connect(lambda: self._select_format("jpeg"))

        fmt_row.addWidget(self._btn_png)
        fmt_row.addWidget(self._btn_jpg)
        root.addLayout(fmt_row)

        self._quality_slider = SliderRow(
            tr("export_jpg_quality"), 80, 100, 95, step=1, unit="%", default_val=95
        )
        root.addWidget(self._quality_slider)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setFixedHeight(6)
        self._progress.setTextVisible(False)
        self._progress.setVisible(False)
        root.addWidget(self._progress)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._cancel_btn = QPushButton(tr("export_cancel"))
        self._cancel_btn.clicked.connect(self.reject)
        self._export_btn = QPushButton(tr("export_start"))
        self._export_btn.setProperty("role", "primary")
        self._export_btn.clicked.connect(self._start_export)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addWidget(self._export_btn)
        root.addLayout(btn_row)

    def _select_res(self, preset: str) -> None:
        self._res_preset = preset
        for pid, btn in self._res_btns.items():
            btn.setChecked(pid == preset)
        self._custom_box.setVisible(preset == "custom")
        self._update_dim_summary()

    def _select_format(self, fmt: str) -> None:
        self._format = fmt
        self._btn_png.setChecked(fmt == "png")
        self._btn_jpg.setChecked(fmt == "jpeg")
        self._quality_slider.setVisible(fmt == "jpeg")

    def _on_custom_w_changed(self, val: int) -> None:
        if self._syncing_dims:
            return
        if self._lock_chk.isChecked():
            self._syncing_dims = True
            self._h_spin.setValue(max(100, round(val / self._aspect)))
            self._syncing_dims = False
        self._update_dim_summary()

    def _on_custom_h_changed(self, val: int) -> None:
        if self._syncing_dims:
            return
        if self._lock_chk.isChecked():
            self._syncing_dims = True
            self._w_spin.setValue(max(100, round(val * self._aspect)))
            self._syncing_dims = False
        self._update_dim_summary()

    def _target_dims(self) -> Tuple[int, int]:
        if self._res_preset == "original":
            return self._orig_w, self._orig_h
        if self._res_preset == "custom":
            return self._w_spin.value(), self._h_spin.value()
        long_edge = PRESET_LONG_EDGES.get(self._res_preset, 3840)
        return compute_dims_for_long_edge(long_edge, self._aspect)

    def _update_dim_summary(self) -> None:
        w, h = self._target_dims()
        mp = (w * h) / 1_000_000.0
        self._dims_lbl.setText(tr("export_out_dims", w=w, h=h, mp=mp))

    def _start_export(self) -> None:
        ext = "png" if self._format == "png" else "jpg"
        if self._mode == "single" and self._single_image is not None:
            stem = Path(self._single_image.name).stem
            default_name = f"{stem}-edited.{ext}"
        else:
            default_name = f"astroslice-collage-{self._grid_settings.strip_count}strips.{ext}"

        file_filter = tr("export_filter_png") if ext == "png" else tr("export_filter_jpg")
        out_path, _ = QFileDialog.getSaveFileName(
            self, tr("export_save_title"), default_name, file_filter
        )
        if not out_path:
            return
        if not out_path.lower().endswith(f".{ext}"):
            out_path = f"{out_path}.{ext}"

        w, h = self._target_dims()

        logo_qimg = (
            self._logo_pixmap.toImage()
            if self._logo_pixmap is not None and not self._logo_pixmap.isNull()
            else None
        )
        wm_layer = render_watermark_layer(w, h, self._watermark, logo_qimg)

        self._export_btn.setEnabled(False)
        self._cancel_btn.setEnabled(False)
        self._export_btn.setText(tr("export_rendering"))
        self._progress.setVisible(True)

        self._worker = _ExportWorker(
            mode=self._mode,
            output_path=out_path,
            width=w,
            height=h,
            grid_settings=self._grid_settings,
            strips=self._strips,
            single_image=self._single_image,
            crop=self._crop,
            watermark_layer=wm_layer,
            fmt=self._format,
            jpeg_quality=round(self._quality_slider.value()),
        )
        self._worker.finished_ok.connect(self._on_export_done)
        self._worker.failed.connect(self._on_export_failed)
        self._worker.start()

    def _on_export_done(self, path: str) -> None:
        self._progress.setVisible(False)
        QMessageBox.information(
            self,
            tr("export_ok_title"),
            tr("export_ok_msg", path=path),
        )
        self.accept()

    def _on_export_failed(self, err: str) -> None:
        self._progress.setVisible(False)
        self._export_btn.setEnabled(True)
        self._cancel_btn.setEnabled(True)
        self._export_btn.setText(tr("export_start"))
        QMessageBox.critical(
            self, tr("export_err_title"), tr("export_err_msg", err=err)
        )
