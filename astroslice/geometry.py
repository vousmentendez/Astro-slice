from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .models import BentoSettings, CropRect, GridSettings, MosaicSettings, SummarySettings
from .presets import resolve_canvas_dimensions, resolve_raw_dimensions

ASPECT_RATIO_PRESETS = {
    "16:9": (1920, 1080),
    "21:9": (2100, 900),
    "3:1": (2400, 800),
    "4:5": (1200, 1500),
    "1:1": (1440, 1440),
}

CROP_ASPECT_VALUES: dict[str, Optional[float]] = {
    "free": None,
    "1:1": 1.0,
    "4:5": 4.0 / 5.0,
    "3:4": 3.0 / 4.0,
    "16:9": 16.0 / 9.0,
}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def get_grid_logical_dimensions(settings: GridSettings) -> Tuple[int, int]:
    return resolve_canvas_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
        max_preview=2000,
    )


def get_grid_aspect_ratio(settings: GridSettings) -> float:
    w, h = resolve_raw_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
    )
    return w / max(1, h)


def get_mosaic_logical_dimensions(settings: MosaicSettings) -> Tuple[int, int]:
    return resolve_canvas_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
        max_preview=2000,
    )


def get_mosaic_aspect_ratio(settings: MosaicSettings) -> float:
    w, h = resolve_raw_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
    )
    return w / max(1, h)


@dataclass
class StripGeometry:
    index: int
    polygon: List[Tuple[float, float]]  # 4 vertices: TL, TR, BR, BL
    min_x: float
    max_x: float
    center_x: float
    center_y: float
    bbox_width: float
    bbox_height: float


@dataclass
class DividerLine:
    x_top: float
    y_top: float
    x_bot: float
    y_bot: float


def _clip_polygon_to_rect(
    poly: List[Tuple[float, float]], width: float, height: float
) -> List[Tuple[float, float]]:
    """Sutherland-Hodgman polygon clipping against [0, width] x [0, height]."""

    def clip_edge(
        pts: List[Tuple[float, float]], inside_fn, intersect_fn
    ) -> List[Tuple[float, float]]:
        if not pts:
            return []
        out: List[Tuple[float, float]] = []
        prev = pts[-1]
        prev_in = inside_fn(prev)
        for curr in pts:
            curr_in = inside_fn(curr)
            if curr_in:
                if not prev_in:
                    out.append(intersect_fn(prev, curr))
                out.append(curr)
            elif prev_in:
                out.append(intersect_fn(prev, curr))
            prev = curr
            prev_in = curr_in
        return out

    def lerp_x(a: Tuple[float, float], b: Tuple[float, float], x_val: float) -> Tuple[float, float]:
        dx = b[0] - a[0]
        t = 0.0 if abs(dx) < 1e-9 else (x_val - a[0]) / dx
        return (x_val, a[1] + t * (b[1] - a[1]))

    def lerp_y(a: Tuple[float, float], b: Tuple[float, float], y_val: float) -> Tuple[float, float]:
        dy = b[1] - a[1]
        t = 0.0 if abs(dy) < 1e-9 else (y_val - a[1]) / dy
        return (a[0] + t * (b[0] - a[0]), y_val)

    pts = poly
    pts = clip_edge(pts, lambda p: p[0] >= 0.0, lambda a, b: lerp_x(a, b, 0.0))
    pts = clip_edge(pts, lambda p: p[0] <= width, lambda a, b: lerp_x(a, b, width))
    pts = clip_edge(pts, lambda p: p[1] >= 0.0, lambda a, b: lerp_y(a, b, 0.0))
    pts = clip_edge(pts, lambda p: p[1] <= height, lambda a, b: lerp_y(a, b, height))
    return pts


def compute_diagonal_strips(
    width: float,
    height: float,
    strip_count: int,
    angle_deg: float,
) -> Tuple[List[StripGeometry], List[DividerLine]]:
    """
    Divides the full projected diagonal span (W + H * |tan(angle)|) into N strictly
    equal-width parallel diagonal strips so every strip — including the first and last —
    has the exact same perpendicular and horizontal width.
    Positive angle tilts top to the right (/). Negative tilts top to the left (\\).
    """
    n = max(2, min(15, int(strip_count)))
    rad = math.radians(angle_deg)
    tan_a = math.tan(rad)
    half_h = height / 2.0

    # Projected range of c = x + (y - H/2) * tan(angle) over [0, W] x [0, H]
    c_min = -half_h * abs(tan_a)
    c_max = width + half_h * abs(tan_a)
    step = (c_max - c_min) / n

    def x_top_at(k: int) -> float:
        c = c_min + k * step
        return c + half_h * tan_a

    def x_bot_at(k: int) -> float:
        c = c_min + k * step
        return c - half_h * tan_a

    strips: List[StripGeometry] = []
    dividers: List[DividerLine] = []

    for i in range(n):
        left_top = x_top_at(i)
        left_bot = x_bot_at(i)
        right_top = x_top_at(i + 1)
        right_bot = x_bot_at(i + 1)

        polygon = [
            (left_top, 0.0),
            (right_top, 0.0),
            (right_bot, height),
            (left_bot, height),
        ]

        # Clip to visible canvas [0, W] x [0, H] to get exact visible center & bbox
        vis = _clip_polygon_to_rect(polygon, width, height)
        if vis:
            xs = [p[0] for p in vis]
            ys = [p[1] for p in vis]
            min_x = min(xs)
            max_x = max(xs)
            min_y = min(ys)
            max_y = max(ys)
            center_x = sum(xs) / len(xs)
            center_y = sum(ys) / len(ys)
            bbox_w = max(1.0, max_x - min_x)
            bbox_h = max(1.0, max_y - min_y)
        else:
            min_x, max_x = 0.0, width
            center_x, center_y = width / 2.0, half_h
            bbox_w, bbox_h = width, height

        strips.append(
            StripGeometry(
                index=i,
                polygon=polygon,
                min_x=min_x,
                max_x=max_x,
                center_x=center_x,
                center_y=center_y,
                bbox_width=bbox_w,
                bbox_height=bbox_h,
            )
        )

        if i > 0:
            dividers.append(
                DividerLine(
                    x_top=left_top,
                    y_top=0.0,
                    x_bot=left_bot,
                    y_bot=height,
                )
            )

    return strips, dividers


def hit_test_strip(
    px: float,
    py: float,
    width: float,
    height: float,
    strip_count: int,
    angle_deg: float,
) -> int:
    """Exact O(1) hit test returning strip index 0..N-1, or -1 if outside canvas."""
    if px < 0 or px > width or py < 0 or py > height:
        return -1
    n = max(2, min(15, int(strip_count)))
    rad = math.radians(angle_deg)
    tan_a = math.tan(rad)
    half_h = height / 2.0
    c_min = -half_h * abs(tan_a)
    c_max = width + half_h * abs(tan_a)
    step = (c_max - c_min) / n
    c = px + (py - half_h) * tan_a
    idx = int(math.floor((c - c_min) / step))
    return max(0, min(n - 1, idx))


def compute_centered_crop_for_aspect(
    img_w: int, img_h: int, aspect_preset: str
) -> CropRect:
    target_ratio = CROP_ASPECT_VALUES.get(aspect_preset)
    if target_ratio is None or img_w <= 0 or img_h <= 0:
        return CropRect(0.0, 0.0, 1.0, 1.0)
    img_ratio = img_w / img_h
    if img_ratio > target_ratio:
        w = target_ratio / img_ratio
        h = 1.0
    else:
        w = 1.0
        h = img_ratio / target_ratio
    return CropRect(
        x=(1.0 - w) / 2.0,
        y=(1.0 - h) / 2.0,
        width=w,
        height=h,
    )


def get_summary_logical_dimensions(settings: SummarySettings) -> Tuple[int, int]:
    return resolve_canvas_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
        max_preview=2000,
    )


def get_summary_aspect_ratio(settings: SummarySettings) -> float:
    w, h = resolve_raw_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
    )
    return w / max(1, h)


def get_bento_logical_dimensions(settings: BentoSettings) -> Tuple[int, int]:
    return resolve_canvas_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
        max_preview=2000,
    )


def get_bento_aspect_ratio(settings: BentoSettings) -> float:
    w, h = resolve_raw_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
    )
    return w / max(1, h)


def compute_strip_coverage_clearance(
    geom: StripGeometry,
    canvas_w: float,
    canvas_h: float,
    img_w: float,
    img_h: float,
    offset_x: float,
    offset_y: float,
    scale: float,
    rotation_deg: float,
) -> float:
    """
    Returns minimum clearance (in canvas pixels) between the visible clipped strip polygon
    and the transformed image rectangle:
    - < 0.0: image does NOT fully cover the strip (empty dark gap visible!)
    - 0.0 .. ~8.0: image edge is touching / right at the strip border (show blue edge highlight!)
    - > 8.0: comfortably covered
    """
    if img_w <= 0 or img_h <= 0:
        return -999.0

    vis = _clip_polygon_to_rect(geom.polygon, canvas_w, canvas_h)
    if not vis:
        return 0.0

    base_scale = max(geom.bbox_width / img_w, geom.bbox_height / img_h)
    final_scale = base_scale * scale
    half_w = (img_w * final_scale) / 2.0
    half_h = (img_h * final_scale) / 2.0

    cx = geom.center_x + offset_x * canvas_w
    cy = geom.center_y + offset_y * canvas_h
    rad = math.radians(-rotation_deg)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)

    min_clearance = float("inf")
    for vx, vy in vis:
        dx = vx - cx
        dy = vy - cy
        lx = dx * cos_r - dy * sin_r
        ly = dx * sin_r + dy * cos_r
        c_x = half_w - abs(lx)
        c_y = half_h - abs(ly)
        min_clearance = min(min_clearance, c_x, c_y)

    return min_clearance


def compute_dims_for_long_edge(long_edge: int, aspect: float) -> Tuple[int, int]:
    if aspect >= 1.0:
        return round(long_edge), max(1, round(long_edge / aspect))
    return max(1, round(long_edge * aspect)), round(long_edge)
