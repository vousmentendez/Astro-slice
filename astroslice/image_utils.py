from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image, ImageOps
from PySide6.QtGui import QImage, QPixmap

from .models import LoadedImage

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def is_supported_image(path: str) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS and os.path.isfile(path)


def pil_to_qimage(pil_img: Image.Image) -> QImage:
    """Converts a Pillow Image to an owned QImage (RGBA8888)."""
    rgba = pil_img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(
        data,
        rgba.width,
        rgba.height,
        rgba.width * 4,
        QImage.Format.Format_RGBA8888,
    )
    return qimg.copy()  # Detach from Python bytes buffer


def qimage_to_pil(qimg: QImage) -> Image.Image:
    """Converts a QImage to a Pillow RGBA Image."""
    rgba = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    width = rgba.width()
    height = rgba.height()
    ptr = rgba.constBits()
    # PySide6 constBits() returns a memoryview
    raw_bytes = bytes(ptr[: rgba.sizeInBytes()])
    return Image.frombytes("RGBA", (width, height), raw_bytes, "raw", "RGBA")


def load_original_pil(file_path: str) -> Image.Image:
    """Opens an original full-resolution image with EXIF orientation applied."""
    with Image.open(file_path) as img:
        img = ImageOps.exif_transpose(img)
        return img.convert("RGBA")


def load_image_with_preview(
    file_path: str, max_preview_edge: int = 2000
) -> Tuple[LoadedImage, QPixmap]:
    """
    Loads image metadata (natural dimensions) and creates a smooth preview QPixmap
    while preserving the original file path for full-res export.
    """
    if not is_supported_image(file_path):
        raise ValueError(
            f"Định dạng không hỗ trợ: {Path(file_path).name}. Chỉ hỗ trợ JPG, JPEG, PNG."
        )

    with Image.open(file_path) as img:
        img = ImageOps.exif_transpose(img)
        nat_w, nat_h = img.size

        preview = img
        if max(nat_w, nat_h) > max_preview_edge:
            preview = img.copy()
            preview.thumbnail(
                (max_preview_edge, max_preview_edge), Image.Resampling.LANCZOS
            )

        qimg = pil_to_qimage(preview)
        pixmap = QPixmap.fromImage(qimg)

    meta = LoadedImage(
        file_path=file_path,
        name=Path(file_path).name,
        natural_width=nat_w,
        natural_height=nat_h,
    )
    return meta, pixmap


def load_logo_pixmap(file_path: str) -> Optional[QPixmap]:
    if not file_path or not os.path.isfile(file_path):
        return None
    try:
        pil_img = load_original_pil(file_path)
        return QPixmap.fromImage(pil_to_qimage(pil_img))
    except Exception:
        return None
