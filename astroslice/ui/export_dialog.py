from __future__ import annotations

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

from ..adjustments import ColorAdjustments
from ..bento_renderer import active_bento_slot_count, export_bento
from ..exporter import export_diagonal_grid, render_watermark_layer
from ..geometry import (
    compute_dims_for_long_edge,
    get_bento_aspect_ratio,
    get_grid_aspect_ratio,
    get_mosaic_aspect_ratio,
    get_summary_aspect_ratio,
)
from ..i18n import tr
from ..models import (
    BentoSettings,
    BentoSlot,
    GridSettings,
    MosaicItem,
    MosaicSettings,
    StripItem,
    SummarySettings,
    SummarySlot,
    WatermarkConfig,
)
from ..mosaic_renderer import export_mosaic
from ..summary_renderer import export_summary
from ..wrapped_models import (
    WrappedDeckSettings,
    WrappedSlide,
    get_wechat_strip_groups,
)
from ..wrapped_renderer import export_wrapped_deck, get_wrapped_aspect_ratio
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
        mosaic_settings: MosaicSettings,
        mosaic_items: List[MosaicItem],
        summary_settings: SummarySettings,
        summary_slots: List[SummarySlot],
        bento_settings: BentoSettings,
        bento_slots: List[BentoSlot],
        wrapped_slides: List[WrappedSlide],
        watermark_layer: Optional[Tuple[QImage, QRectF]],
        adjustments_by_path: Dict[str, ColorAdjustments],
        fmt: str,
        jpeg_quality: int,
        carousel_splits: int = 1,
        wechat_stitch: bool = False,
        strip_groups: Optional[List[List[WrappedSlide]]] = None,
    ) -> None:
        super().__init__()
        self._mode = mode
        self._output_path = output_path
        self._width = width
        self._height = height
        self._grid_settings = grid_settings
        self._strips = strips
        self._mosaic_settings = mosaic_settings
        self._mosaic_items = mosaic_items
        self._summary_settings = summary_settings
        self._summary_slots = summary_slots
        self._bento_settings = bento_settings
        self._bento_slots = bento_slots
        self._wrapped_slides = wrapped_slides
        self._watermark_layer = watermark_layer
        self._adjustments_by_path = adjustments_by_path
        self._fmt = fmt
        self._jpeg_quality = jpeg_quality
        self._carousel_splits = carousel_splits
        self._wechat_stitch = wechat_stitch
        self._strip_groups = strip_groups

    def run(self) -> None:
        try:
            if self._mode == "grid":
                saved = export_diagonal_grid(
                    output_path=self._output_path,
                    width=self._width,
                    height=self._height,
                    grid_settings=self._grid_settings,
                    strips=self._strips,
                    watermark_layer=self._watermark_layer,
                    fmt=self._fmt,
                    jpeg_quality=self._jpeg_quality,
                    carousel_splits=self._carousel_splits,
                    adjustments_by_path=self._adjustments_by_path,
                )
            elif self._mode == "mosaic":
                saved = export_mosaic(
                    output_path=self._output_path,
                    width=self._width,
                    height=self._height,
                    settings=self._mosaic_settings,
                    items=self._mosaic_items,
                    watermark_layer=self._watermark_layer,
                    fmt=self._fmt,
                    jpeg_quality=self._jpeg_quality,
                    carousel_splits=self._carousel_splits,
                    adjustments_by_path=self._adjustments_by_path,
                )
            elif self._mode == "summary":
                saved = export_summary(
                    output_path=self._output_path,
                    width=self._width,
                    height=self._height,
                    settings=self._summary_settings,
                    slots=self._summary_slots,
                    watermark_layer=self._watermark_layer,
                    fmt=self._fmt,
                    jpeg_quality=self._jpeg_quality,
                    carousel_splits=self._carousel_splits,
                    adjustments_by_path=self._adjustments_by_path,
                )
            elif self._mode == "wrapped":
                saved = export_wrapped_deck(
                    output_path=self._output_path,
                    slide_width=self._width,
                    slide_height=self._height,
                    slides=self._wrapped_slides,
                    watermark_layer=self._watermark_layer,
                    fmt=self._fmt,
                    jpeg_quality=self._jpeg_quality,
                    adjustments_by_path=self._adjustments_by_path,
                    wechat_stitch=self._wechat_stitch,
                    strip_groups=self._strip_groups,
                )
            else:
                saved = export_bento(
                    output_path=self._output_path,
                    width=self._width,
                    height=self._height,
                    settings=self._bento_settings,
                    slots=self._bento_slots,
                    watermark_layer=self._watermark_layer,
                    fmt=self._fmt,
                    jpeg_quality=self._jpeg_quality,
                    carousel_splits=self._carousel_splits,
                    adjustments_by_path=self._adjustments_by_path,
                )
            self.finished_ok.emit("\n".join(saved))
        except Exception as exc:
            self.failed.emit(str(exc))


class ExportDialog(QDialog):
    """
    Clean, focused Export Dialog:
    - Output Resolution (2K / 4K / 8K / Custom WxH)
    - File Format (PNG / JPG + Quality)
    - Instagram Carousel Split (for Grid / Mosaic / Summary / Bento)
    Watermark & WeChat vertical strips are configured directly in the main workspace
    and applied automatically on export.
    """

    def __init__(
        self,
        mode: str,
        grid_settings: GridSettings,
        strips: List[StripItem],
        mosaic_settings: MosaicSettings,
        mosaic_items: List[MosaicItem],
        summary_settings: SummarySettings,
        summary_slots: List[SummarySlot],
        bento_settings: BentoSettings,
        bento_slots: List[BentoSlot],
        wrapped_settings: WrappedDeckSettings,
        wrapped_slides: List[WrappedSlide],
        adjustments_by_path: Dict[str, ColorAdjustments],
        watermark: WatermarkConfig,
        logo_pixmap: Optional[QPixmap],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("export_title"))
        self.setModal(True)
        self.setFixedWidth(440)

        self._mode = mode
        self._grid_settings = grid_settings
        self._strips = strips
        self._mosaic_settings = mosaic_settings
        self._mosaic_items = mosaic_items
        self._summary_settings = summary_settings
        self._summary_slots = summary_slots
        self._bento_settings = bento_settings
        self._bento_slots = bento_slots
        self._wrapped_settings = wrapped_settings
        self._wrapped_slides = wrapped_slides
        self._adjustments_by_path = {k: v.copy() for k, v in adjustments_by_path.items()}
        self._watermark = WatermarkConfig.from_dict(watermark.to_dict())
        self._logo_pixmap = logo_pixmap
        self._worker: Optional[_ExportWorker] = None
        self._syncing_dims = False

        if mode == "mosaic":
            aspect = get_mosaic_aspect_ratio(mosaic_settings)
        elif mode == "summary":
            aspect = get_summary_aspect_ratio(summary_settings)
        elif mode == "bento":
            aspect = get_bento_aspect_ratio(bento_settings)
        elif mode == "wrapped":
            aspect = get_wrapped_aspect_ratio(wrapped_settings)
        else:
            aspect = get_grid_aspect_ratio(grid_settings)

        default_edge = 2160 if mode == "wrapped" else 3840
        self._orig_w, self._orig_h = compute_dims_for_long_edge(default_edge, aspect)
        self._aspect = self._orig_w / max(1, self._orig_h)
        self._res_preset = "2k" if mode == "wrapped" else "4k"
        self._format = "jpeg"

        self._build_ui()
        self._update_dim_summary()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        t = QLabel(tr("export_header"))
        t.setStyleSheet("font-size: 14px; font-weight: 600; color: #f5f5f5;")
        self._dims_lbl = QLabel("")
        self._dims_lbl.setProperty("role", "mono")
        self._dims_lbl.setWordWrap(True)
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
        options = [
            ("2k", "2K (2560px)"),
            ("4k", "4K UHD (3840px)"),
            ("8k", "8K Ultra (7680px)"),
            ("custom", tr("export_res_custom")),
        ]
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

        self._split_spin: Optional[QSpinBox] = None
        if self._mode != "wrapped":
            init_splits = {
                "grid": self._grid_settings.carousel_splits,
                "mosaic": self._mosaic_settings.carousel_splits,
                "summary": self._summary_settings.carousel_splits,
                "bento": self._bento_settings.carousel_splits,
            }.get(self._mode, 1)
            sp_row = QHBoxLayout()
            sp_lbl = QLabel(tr("export_carousel_splits"))
            sp_lbl.setStyleSheet("color: #a3a3a3;")
            self._split_spin = QSpinBox()
            self._split_spin.setRange(1, 10)
            self._split_spin.setValue(max(1, min(10, int(init_splits))))
            self._split_spin.valueChanged.connect(lambda _: self._update_dim_summary())
            sp_row.addWidget(sp_lbl)
            sp_row.addStretch()
            sp_row.addWidget(self._split_spin)
            root.addLayout(sp_row)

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
        if self._res_preset == "custom":
            return self._w_spin.value(), self._h_spin.value()
        long_edge = PRESET_LONG_EDGES.get(self._res_preset, 3840)
        return compute_dims_for_long_edge(long_edge, self._aspect)

    def _update_dim_summary(self) -> None:
        w, h = self._target_dims()
        mp = (w * h) / 1_000_000.0
        if self._mode == "wrapped":
            if self._wrapped_settings.wechat_stitch:
                groups = get_wechat_strip_groups(
                    self._wrapped_slides, self._wrapped_settings.wechat_strip_count
                )
                counts_str = " + ".join(str(len(g)) for g in groups) if groups else "0"
                self._dims_lbl.setText(
                    tr(
                        "export_wechat_multi_summary",
                        strips=len(groups),
                        counts=counts_str,
                        w=w,
                    )
                )
            else:
                total = len(self._wrapped_slides)
                self._dims_lbl.setText(f"{total} slides · {w} × {h} px ({mp:.1f} MP each)")
            return

        splits = self._split_spin.value() if self._split_spin is not None else 1
        if splits > 1:
            sw = round(w / float(splits))
            self._dims_lbl.setText(
                tr("export_out_dims_split", w=w, h=h, n=splits, sw=sw, sh=h)
            )
        else:
            self._dims_lbl.setText(tr("export_out_dims", w=w, h=h, mp=mp))

    def _start_export(self) -> None:
        ext = "png" if self._format == "png" else "jpg"
        if self._mode == "mosaic":
            default_name = f"astroslice-mosaic-{len(self._mosaic_items)}objects.{ext}"
        elif self._mode == "summary":
            default_name = f"astroslice-summary-{self._summary_settings.slot_count}.{ext}"
        elif self._mode == "bento":
            n_tiles = active_bento_slot_count(self._bento_settings)
            default_name = f"astroslice-bento-{n_tiles}tiles.{ext}"
        elif self._mode == "wrapped":
            if self._wrapped_settings.wechat_stitch:
                groups = get_wechat_strip_groups(
                    self._wrapped_slides, self._wrapped_settings.wechat_strip_count
                )
                default_name = f"astroslice-wechat-{len(groups)}strips.{ext}"
            else:
                default_name = f"astroslice-wrapped-{len(self._wrapped_slides)}slides.{ext}"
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

        wm_layer = None
        if self._watermark.enabled:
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

        splits = self._split_spin.value() if self._split_spin is not None else 1
        wc_on = self._mode == "wrapped" and self._wrapped_settings.wechat_stitch
        strip_groups = (
            get_wechat_strip_groups(
                self._wrapped_slides, self._wrapped_settings.wechat_strip_count
            )
            if wc_on
            else None
        )

        self._worker = _ExportWorker(
            mode=self._mode,
            output_path=out_path,
            width=w,
            height=h,
            grid_settings=self._grid_settings,
            strips=self._strips,
            mosaic_settings=self._mosaic_settings,
            mosaic_items=self._mosaic_items,
            summary_settings=self._summary_settings,
            summary_slots=self._summary_slots,
            bento_settings=self._bento_settings,
            bento_slots=self._bento_slots,
            wrapped_slides=self._wrapped_slides,
            watermark_layer=wm_layer,
            adjustments_by_path=self._adjustments_by_path,
            fmt=self._format,
            jpeg_quality=round(self._quality_slider.value()),
            carousel_splits=splits,
            wechat_stitch=wc_on,
            strip_groups=strip_groups,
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
