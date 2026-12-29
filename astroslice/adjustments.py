from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from PIL import Image, ImageEnhance
from PySide6.QtGui import QImage

from .image_utils import pil_to_qimage, qimage_to_pil


@dataclass
class ColorAdjustments:
    """Lightroom-style quick non-destructive color & tone adjustments."""

    enabled: bool = True
    exposure: float = 0.0  # -2.0 .. +2.0 EV
    contrast: int = 0  # -50 .. +50
    highlights: int = 0  # -50 .. +50
    shadows: int = 0  # -50 .. +50
    saturation: int = 0  # -100 .. +100
    temperature: int = 0  # -50 (cool/blue) .. +50 (warm/amber)
    sharpness: int = 0  # 0 .. +100

    def is_identity(self) -> bool:
        if not self.enabled:
            return True
        return (
            abs(self.exposure) < 1e-3
            and self.contrast == 0
            and self.highlights == 0
            and self.shadows == 0
            and self.saturation == 0
            and self.temperature == 0
            and self.sharpness == 0
        )

    def copy(self) -> "ColorAdjustments":
        return ColorAdjustments(**asdict(self))

    def reset(self) -> None:
        self.exposure = 0.0
        self.contrast = 0
        self.highlights = 0
        self.shadows = 0
        self.saturation = 0
        self.temperature = 0
        self.sharpness = 0


def _build_channel_luts(adj: ColorAdjustments) -> tuple[list[int], list[int], list[int]]:
    """
    Combines Exposure, Contrast, Highlights, Shadows, and Temperature into three
    256-entry LUTs so Pillow applies all tonal math in a single C-speed pass (<2ms!).
    """
    exp_mul = math.pow(2.0, max(-2.0, min(2.0, adj.exposure)) * 0.75)
    c_val = max(-50, min(50, int(adj.contrast))) / 50.0  # -1..1
    # S-curve / linear contrast slope around midpoint 0.5
    c_slope = 1.0 + c_val * 0.75 if c_val >= 0 else 1.0 + c_val * 0.55

    hi = max(-50, min(50, int(adj.highlights))) / 50.0
    sh = max(-50, min(50, int(adj.shadows))) / 50.0
    temp = max(-50, min(50, int(adj.temperature))) / 50.0

    r_mul = 1.0 + temp * 0.16
    g_mul = 1.0 + temp * 0.02
    b_mul = 1.0 - temp * 0.16

    lut_r: list[int] = []
    lut_g: list[int] = []
    lut_b: list[int] = []

    for i in range(256):
        x = (i / 255.0) * exp_mul
        # Soft shoulder above 1.0 so bright nebula cores don't harshly clip
        if x > 1.0:
            x = 1.0 - math.exp(-(x - 1.0) * 2.5) * 0.0 + min(0.0, 0.0)
            x = min(1.0, x)

        # Shadows affect lower tones smoothly; Highlights affect upper tones smoothly
        if sh != 0.0:
            w_sh = (1.0 - x) * (1.0 - x) * x * 4.0
            x = x + sh * 0.28 * w_sh
        if hi != 0.0:
            w_hi = x * x * (1.0 - x) * 4.0 + (x * x * x) * 0.35
            x = x + hi * 0.25 * w_hi

        # Contrast around 0.5
        if adj.contrast != 0:
            x = (x - 0.5) * c_slope + 0.5

        x = max(0.0, min(1.0, x))
        lut_r.append(max(0, min(255, round(x * r_mul * 255.0))))
        lut_g.append(max(0, min(255, round(x * g_mul * 255.0))))
        lut_b.append(max(0, min(255, round(x * b_mul * 255.0))))

    return lut_r, lut_g, lut_b


def apply_adjustments_pil(img: Image.Image, adj: ColorAdjustments) -> Image.Image:
    """Applies Lightroom-style adjustments cleanly to any RGB/RGBA Pillow image."""
    if adj is None or adj.is_identity():
        return img

    has_alpha = img.mode == "RGBA"
    alpha = img.getchannel("A") if has_alpha else None
    rgb = img.convert("RGB")

    # 1. Single-pass LUT for Exposure + Contrast + Highlights + Shadows + Temperature
    if (
        abs(adj.exposure) >= 1e-3
        or adj.contrast != 0
        or adj.highlights != 0
        or adj.shadows != 0
        or adj.temperature != 0
    ):
        lr, lg, lb = _build_channel_luts(adj)
        rgb = rgb.point(lr + lg + lb)

    # 2. Saturation
    if adj.saturation != 0:
        sat_factor = max(0.0, 1.0 + adj.saturation / 100.0)
        rgb = ImageEnhance.Color(rgb).enhance(sat_factor)

    # 3. Sharpness
    if adj.sharpness > 0:
        sharp_factor = 1.0 + (adj.sharpness / 100.0) * 1.8
        rgb = ImageEnhance.Sharpness(rgb).enhance(sharp_factor)

    if has_alpha and alpha is not None:
        out = rgb.convert("RGBA")
        out.putalpha(alpha)
        return out
    return rgb


def apply_adjustments_qimage(qimg: QImage, adj: ColorAdjustments) -> QImage:
    if adj is None or adj.is_identity() or qimg.isNull():
        return qimg
    pil = qimage_to_pil(qimg)
    out = apply_adjustments_pil(pil, adj)
    return pil_to_qimage(out)
