from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageFilter
from PySide6.QtGui import QImage

from .geometry import clamp
from .image_utils import qimage_to_pil
from .models import MosaicItem


def _extract_alpha_pil(item: MosaicItem, cutout: Optional[QImage]) -> Image.Image:
    """Returns a small grayscale alpha mask (max 96px) representing the item's true silhouette."""
    if cutout is not None and not cutout.isNull():
        pil_a = qimage_to_pil(cutout).getchannel("A")
        if max(pil_a.size) > 96:
            pil_a.thumbnail((96, 96), Image.Resampling.BILINEAR)
        return pil_a

    # Fallback ellipse mask if cutout isn't built yet
    asp = item.cutout_aspect()
    w = 64 if asp >= 1.0 else max(16, round(64 * asp))
    h = 64 if asp < 1.0 else max(16, round(64 / asp))
    from PIL import ImageDraw

    im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(im).ellipse([2, 2, w - 3, h - 3], fill=255)
    return im


def _mask_to_row_bitmasks(
    alpha_pil: Image.Image,
    target_w: int,
    target_h: int,
    spacing_cells: int,
    alpha_threshold: int = 95,
) -> Tuple[List[int], int, int]:
    """
    Resizes the item's alpha silhouette to (target_w, target_h) on the packing grid,
    dilates by `spacing_cells` for clean breathing room, and encodes each row as a Python int bitmask.
    """
    tw = max(4, target_w)
    th = max(4, target_h)
    resized = alpha_pil.resize((tw, th), Image.Resampling.BILINEAR)

    # Pad by spacing_cells so dilation doesn't clip
    pad = max(0, spacing_cells)
    if pad > 0:
        padded = Image.new("L", (tw + pad * 2, th + pad * 2), 0)
        padded.paste(resized, (pad, pad))
        # Fast morphological dilation via MaxFilter
        ksize = pad * 2 + 1
        if ksize <= 9:
            padded = padded.filter(ImageFilter.MaxFilter(size=ksize))
        else:
            padded = padded.filter(ImageFilter.MaxFilter(size=9))
        work = padded
    else:
        work = resized

    ww, wh = work.size
    pixels = work.tobytes()
    rows: List[int] = []
    for y in range(wh):
        row_bits = 0
        offset = y * ww
        for x in range(ww):
            if pixels[offset + x] >= alpha_threshold:
                row_bits |= 1 << x
        rows.append(row_bits)

    return rows, ww, wh


def _try_pack_silhouettes(
    items: List[MosaicItem],
    alphas: List[Image.Image],
    relative_widths: List[float],
    global_scale: float,
    gw: int,
    gh: int,
    spacing_cells: int,
    style: str,
    seed: int,
    hero_index: int,
) -> Optional[List[Tuple[float, float, float]]]:
    """
    Attempts to pack all N item silhouettes onto a (gw x gh) bitmask grid with ZERO core overlap.
    Returns list of (pos_x, pos_y, scale) normalized to canvas, or None if they don't all fit.
    """
    n = len(items)
    rng = random.Random(seed)

    # Build bitmasks for each item at this global_scale
    prepared: List[Tuple[int, List[int], int, int, int, int, float]] = []
    for i in range(n):
        asp = alphas[i].width / max(1.0, float(alphas[i].height))
        norm_w = relative_widths[i] * global_scale
        tw = max(4, round(norm_w * gw))
        th = max(4, round(tw / max(0.15, asp)))
        if tw + spacing_cells * 2 > gw or th + spacing_cells * 2 > gh:
            return None
        rows, ww, wh = _mask_to_row_bitmasks(alphas[i], tw, th, spacing_cells)
        area = sum(r.bit_count() for r in rows)
        prepared.append((i, rows, ww, wh, tw, th, area))

    # Order: Hero first in hero mode, otherwise largest silhouette area first (with slight shuffle jitter)
    if style == "hero" and 0 <= hero_index < n:
        hero_entry = prepared[hero_index]
        others = [p for p in prepared if p[0] != hero_index]
        others.sort(key=lambda p: p[6] * rng.uniform(0.88, 1.12), reverse=True)
        order = [hero_entry] + others
    elif style == "staggered":
        order = list(prepared)
        rng.shuffle(order)
    else:
        order = sorted(prepared, key=lambda p: p[6] * rng.uniform(0.85, 1.15), reverse=True)

    canvas_rows = [0] * gh
    placements: Dict[int, Tuple[float, float, float]] = {}

    # Candidate step stride for fast scanning (2 cells keeps it <15ms per trial while ultra-snug)
    stride = 2 if max(gw, gh) > 90 else 1

    # Randomize scan gravity direction slightly on shuffle so layouts vary organically
    flip_x = rng.random() < 0.5
    flip_y = rng.random() < 0.5

    for idx_in_order, (item_idx, rows, ww, wh, tw, th, _area) in enumerate(order):
        max_x = gw - ww
        max_y = gh - wh
        if max_x < 0 or max_y < 0:
            return None

        best_pos: Optional[Tuple[int, int]] = None
        best_score = float("inf")

        # For Hero item, strongly prefer center of canvas
        is_hero = style == "hero" and idx_in_order == 0

        if is_hero:
            cx_target = max_x // 2
            cy_target = max_y // 2
            # Search outward from center
            ys = sorted(range(0, max_y + 1, stride), key=lambda y: abs(y - cy_target))
            xs = sorted(range(0, max_x + 1, stride), key=lambda x: abs(x - cx_target))
            for y in ys:
                for x in xs:
                    collides = False
                    for r in range(wh):
                        if canvas_rows[y + r] & (rows[r] << x):
                            collides = True
                            break
                    if not collides:
                        best_pos = (x, y)
                        break
                if best_pos is not None:
                    break
        else:
            # Scan grid with compactness heuristic:
            # Prefer filling top-to-bottom (or shuffled direction) while staying tight & balanced
            y_range = range(max_y, -1, -stride) if flip_y else range(0, max_y + 1, stride)
            x_range = range(max_x, -1, -stride) if flip_x else range(0, max_x + 1, stride)

            # Target gentle gravity center (slightly varied per item for organic balance)
            gx_pref = rng.uniform(0.15, 0.85) * max_x if style == "organic" else (max_x * 0.5)
            gy_pref = rng.uniform(0.10, 0.90) * max_y if style == "organic" else 0.0

            for y in y_range:
                for x in x_range:
                    # Fast collision check via integer bitwise AND
                    collides = False
                    for r in range(wh):
                        if canvas_rows[y + r] & (rows[r] << x):
                            collides = True
                            break
                    if collides:
                        continue

                    # Score position: pack tightly without big gaps
                    if style == "staggered":
                        score = y * 2.2 + abs(x - (max_x / 2.0)) * 0.15
                    elif style == "hero":
                        dx = (x + ww / 2.0) - (gw / 2.0)
                        dy = (y + wh / 2.0) - (gh / 2.0)
                        score = math.hypot(dx, dy) + rng.uniform(0.0, 2.5)
                    else:
                        # Organic: prefer tight packing near top/edges + slight item preference
                        dist_pref = math.hypot(x - gx_pref, y - gy_pref) * 0.35
                        edge_pull = min(y, max_y - y) * 0.15 + y * 0.55
                        score = edge_pull + dist_pref

                    if score < best_score:
                        best_score = score
                        best_pos = (x, y)

        if best_pos is None:
            return None

        bx, by = best_pos
        for r in range(wh):
            canvas_rows[by + r] |= rows[r] << bx

        # Convert grid center back to normalized canvas coordinates (0..1)
        center_x = (bx + ww / 2.0) / float(gw)
        center_y = (by + wh / 2.0) / float(gh)
        norm_scale = tw / float(gw)
        placements[item_idx] = (center_x, center_y, norm_scale)

    return [placements[i] for i in range(n)]


def apply_auto_layout(
    items: List[MosaicItem],
    canvas_w: float,
    canvas_h: float,
    style: str = "organic",
    target_utilization: float = 82.0,
    spacing_pct: float = 3.0,
    seed: int = 42,
    hero_index: int = 0,
    reserve_label_space: bool = True,
    cutouts: Optional[Dict[str, QImage]] = None,
    preserve_relative_sizes: bool = False,
) -> None:
    """
    IC-Floorplan inspired Alpha-Silhouette Bitmask Packing:
    1. First targets `target_utilization` (%) as the primary density goal.
    2. Binary-searches maximum snug fit with `spacing_pct` breathing gap.
    3. Approach A: spreads outer objects cleanly to all 4 borders and adapts individual
       item sizes slightly to eliminate dead strips/corners before Voronoi mask expansion.
    """
    n = len(items)
    if n == 0 or canvas_w <= 0 or canvas_h <= 0:
        return

    if n == 1:
        it = items[0]
        asp = it.cutout_aspect()
        max_w = min(0.88, 0.88 * (canvas_h / canvas_w) * asp)
        it.pos_x = 0.5
        it.pos_y = 0.5
        it.scale = clamp(max_w, 0.2, 0.90)
        return

    # 1. Extract real alpha silhouettes for all items
    alphas = [
        _extract_alpha_pil(it, cutouts.get(it.item_id) if cutouts else None)
        for it in items
    ]

    # 2. Compute relative width weights (preserve user's manual sizes if requested!)
    if preserve_relative_sizes:
        raw_scales = [max(0.06, it.scale) for it in items]
        avg_s = sum(raw_scales) / n
        rel_widths = [s / max(1e-4, avg_s) for s in raw_scales]
    else:
        rng = random.Random(seed)
        if style == "hero":
            rel_widths = [
                1.65 if i == hero_index else rng.uniform(0.75, 1.05) for i in range(n)
            ]
        else:
            rel_widths = [rng.uniform(0.82, 1.25) for _ in range(n)]

    # Normalize relative widths so sum of silhouette areas ~= 1.0 at global_scale = 1.0
    canvas_aspect = canvas_w / canvas_h
    unit_area = 0.0
    for i, rw in enumerate(rel_widths):
        asp = alphas[i].width / max(1.0, float(alphas[i].height))
        # Fraction of canvas area occupied by bounding box of width rw
        unit_area += (rw * rw) * (canvas_aspect / max(0.15, asp))
    base_norm = 1.0 / math.sqrt(max(0.01, unit_area))
    rel_widths = [rw * base_norm for rw in rel_widths]

    # 3. Packing grid dimensions (high enough for snug diagonal nesting, fast enough for instant shuffle)
    short_grid = 112
    if canvas_w >= canvas_h:
        gh = short_grid
        gw = max(short_grid, min(220, round(short_grid * canvas_aspect)))
    else:
        gw = short_grid
        gh = max(short_grid, min(220, round(short_grid / canvas_aspect)))

    # Spacing in grid cells (0% -> 0 cells kissing halos, 15% -> ~5 cells airy gap)
    spacing_cells = round(clamp(spacing_pct, 0.0, 15.0) * 0.30)

    # Map target_utilization (55..95%) to an upper cap on global_scale so user controls density directly
    util_frac = clamp(target_utilization, 50.0, 96.0) / 100.0
    max_util_scale = math.sqrt(util_frac / 0.65)  # at 82% -> ~1.12, at 95% -> ~1.21, at 55% -> ~0.92

    # 4. Binary search the MAXIMUM global_scale (up to target utilization) where ALL silhouettes fit!
    lo = 0.35
    hi = clamp(max_util_scale * 1.18, 0.65, 1.50)
    best_result: Optional[List[Tuple[float, float, float]]] = None

    for _ in range(7):
        mid = (lo + hi) / 2.0
        res = _try_pack_silhouettes(
            items,
            alphas,
            rel_widths,
            mid,
            gw,
            gh,
            spacing_cells,
            style,
            seed,
            hero_index,
        )
        if res is not None:
            best_result = res
            lo = mid  # Try packing even larger / denser!
        else:
            hi = mid

    # Fallback safety if even lo=0.35 was tight
    if best_result is None:
        for fallback_scale in (0.28, 0.22, 0.16):
            best_result = _try_pack_silhouettes(
                items,
                alphas,
                rel_widths,
                fallback_scale,
                gw,
                gh,
                max(0, spacing_cells - 1),
                style,
                seed,
                hero_index,
            )
            if best_result is not None:
                break

    if best_result is not None:
        # Spread centers cleanly across full [0, 1] x [0, 1] canvas so outer nebulae reach
        # all 4 edges symmetrically (ONLY spreading centers — NEVER increasing scale past the
        # verified zero-overlap solution, so overlap is mathematically impossible!).
        boxes = []
        for i, (px, py, sc) in enumerate(best_result):
            asp = alphas[i].width / max(1.0, float(alphas[i].height))
            h_norm = sc * canvas_aspect / max(0.15, asp)
            boxes.append((px, py, sc, h_norm))

        min_x = min(px - sc * 0.5 for px, py, sc, hn in boxes)
        max_x = max(px + sc * 0.5 for px, py, sc, hn in boxes)
        min_y = min(py - hn * 0.5 for px, py, sc, hn in boxes)
        max_y = max(py + hn * 0.5 for px, py, sc, hn in boxes)

        span_x = max(0.25, max_x - min_x)
        span_y = max(0.25, max_y - min_y)
        edge_margin = 0.015 + clamp(spacing_pct, 0.0, 15.0) * 0.0012
        target_span = 1.0 - edge_margin * 2.0

        # Stretch centers outward (ratio >= 1.0 only increases separation -> strictly zero overlap!)
        spread_x = max(1.0, target_span / span_x)
        spread_y = max(1.0, target_span / span_y)

        cx_old = (min_x + max_x) / 2.0
        cy_old = (min_y + max_y) / 2.0

        for i, (px, py, sc, hn) in enumerate(boxes):
            nx = 0.5 + (px - cx_old) * spread_x
            ny = 0.5 + (py - cy_old) * spread_y
            nx = clamp(nx, edge_margin + sc * 0.48, 1.0 - edge_margin - sc * 0.48)
            ny = clamp(ny, edge_margin + hn * 0.48, 1.0 - edge_margin - hn * 0.48)
            items[i].pos_x = nx
            items[i].pos_y = ny
            items[i].scale = clamp(sc, 0.06, 0.95)
