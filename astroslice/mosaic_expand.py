from __future__ import annotations

import heapq
import io
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtGui import QImage

from .geometry import clamp
from .image_utils import pil_to_qimage, qimage_to_pil
from .models import MosaicItem


@dataclass
class ExpansionProposalItem:
    item_id: str
    source_box: Tuple[float, float, float, float]  # (x0, y0, x1, y1) norm on source image
    mask_png: bytes  # smooth curved grayscale L mask PNG matching source_box
    new_pos_x: float
    new_pos_y: float
    new_scale: float


@dataclass
class ExpansionProposal:
    core_utilization: float  # 0..100 %
    expanded_utilization: float  # 0..100 %
    overlay_qimage: QImage  # soft curved red highlight + smooth red contour
    per_item: Dict[str, ExpansionProposalItem]


def _smooth_organic_curve_mask(raw_binary_mask: Image.Image, radius: float) -> Image.Image:
    """
    Turns any polygonal / Voronoi binary mask into silky-smooth organic curved contours
    (metaball-style rounding via GaussianBlur + threshold), eliminating all 90°/45° sharp edges.
    """
    r = max(1.5, radius)
    blurred = raw_binary_mask.filter(ImageFilter.GaussianBlur(radius=r))
    # Threshold slightly above 50% (138/255) to round all corners smoothly and preserve spacing
    return blurred.point(lambda v: 255 if v >= 138 else 0)


def compute_expansion_proposal(
    items: List[MosaicItem],
    cutouts: Dict[str, QImage],
    canvas_w: int,
    canvas_h: int,
    spacing_pct: float = 3.0,
    src_pils: Optional[Dict[str, Image.Image]] = None,
) -> Optional[ExpansionProposal]:
    """
    Computes a Smooth Organic Euclidean Voronoi Mask Expansion:
    - Uses 8-neighbor Euclidean/Chamfer distance (not boxy 4-neighbor Manhattan!)
    - Constrains expansion to a smooth rounded ellipse inside each source photo (never a hard box!)
    - Applies metaball-style Gaussian curve smoothing to every region so all proposed & applied
      boundaries are soft organic curves with zero straight lines or sharp corners.
    - Solid 'normal'-blend objects (e.g. Moon) keep their original mask intact.
    """
    n = len(items)
    if n == 0 or canvas_w <= 0 or canvas_h <= 0:
        return None

    short_grid = 160
    if canvas_w >= canvas_h:
        gh = short_grid
        gw = max(short_grid, min(320, round(short_grid * (canvas_w / canvas_h))))
    else:
        gw = short_grid
        gh = max(short_grid, min(320, round(short_grid * (canvas_h / canvas_w))))

    total_cells = gw * gh
    spacing_cells = max(1.5, min(gw, gh) * clamp(spacing_pct, 0.0, 15.0) / 100.0)
    half_gap = max(1.0, spacing_cells * 0.55)

    core_owner = [-1] * total_cells
    reachable_masks: List[bytearray] = []
    can_expand: List[bool] = []
    item_transforms: List[Tuple[float, float, float, float, float, float, float]] = []

    core_count = 0
    owner = [-1] * total_cells
    dist_map = [1e9] * total_cells
    # Dijkstra priority queue for true isotropic Euclidean/Chamfer distance (curved, not boxy!)
    heap: List[Tuple[float, int, int, int]] = []

    for idx, it in enumerate(items):
        sx0, sy0, sx1, sy1 = it.core_source_box()
        core_src_w = max(0.02, sx1 - sx0)
        core_src_h = max(0.02, sy1 - sy0)
        core_src_cx = (sx0 + sx1) / 2.0
        core_src_cy = (sy0 + sy1) / 2.0

        nat_w = max(1, it.image.natural_width)
        nat_h = max(1, it.image.natural_height)
        core_asp = (core_src_w * nat_w) / max(1.0, core_src_h * nat_h)

        if it.pre_expand_pose is not None:
            base_px, base_py, base_scale = it.pre_expand_pose
        else:
            base_px, base_py, base_scale = it.pos_x, it.pos_y, it.scale

        draw_w_g = max(4.0, base_scale * gw)
        draw_h_g = max(4.0, draw_w_g / max(0.15, core_asp))
        cx_g = base_px * gw
        cy_g = base_py * gh

        g_per_src_x = draw_w_g / core_src_w
        g_per_src_y = draw_h_g / core_src_h
        rot_rad = math.radians(it.rotation)
        item_transforms.append(
            (cx_g, cy_g, g_per_src_x, g_per_src_y, core_src_cx, core_src_cy, rot_rad)
        )

        # Solid 'normal'-blend objects (like Moon) should NOT expand boxy sky around them
        expandable = it.blend_mode != "normal"
        can_expand.append(expandable)

        cos_r = math.cos(rot_rad)
        sin_r = math.sin(rot_rad)

        def src_to_grid(u: float, v: float) -> Tuple[float, float]:
            dx = (u - core_src_cx) * g_per_src_x
            dy = (v - core_src_cy) * g_per_src_y
            return (dx * cos_r - dy * sin_r + cx_g, dx * sin_r + dy * cos_r + cy_g)

        # Reachable source area is a SMOOTH INSET ELLIPSE / SUPER-ELLIPSE (NEVER a sharp rectangle!)
        # Superellipse exponent p=3.0 gives generous coverage while keeping every corner softly curved
        reach_img = Image.new("L", (gw, gh), 0)
        if expandable:
            rdraw = ImageDraw.Draw(reach_img)
            pts = []
            margin = 0.08  # 8% inset from photo edges so feather never hits a straight photo border
            rx_s = 0.5 - margin
            ry_s = 0.5 - margin
            for k in range(48):
                ang = (k / 48.0) * math.tau
                ca = math.cos(ang)
                sa = math.sin(ang)
                # Superellipse (n=2.6): soft organic curve with zero straight lines or corners
                u = 0.5 + rx_s * math.copysign(abs(ca) ** 0.78, ca)
                v = 0.5 + ry_s * math.copysign(abs(sa) ** 0.78, sa)
                pts.append(src_to_grid(u, v))
            rdraw.polygon(pts, fill=255)
        reach_bytes = bytearray(reach_img.tobytes())
        reachable_masks.append(reach_bytes)

        # Project core silhouette onto (gw x gh)
        core_img = Image.new("L", (gw, gh), 0)
        cut = cutouts.get(it.item_id) if it.expanded_mask_box is None else None
        if cut is not None and not cut.isNull():
            a_pil = qimage_to_pil(cut).getchannel("A")
            rw = max(2, round(draw_w_g))
            rh = max(2, round(draw_h_g))
            a_res = a_pil.resize((rw, rh), Image.Resampling.BILINEAR)
            if abs(it.rotation) > 0.1:
                a_res = a_res.rotate(-it.rotation, resample=Image.Resampling.BILINEAR, expand=True)
            core_img.paste(a_res, (round(cx_g - a_res.width / 2.0), round(cy_g - a_res.height / 2.0)))
        else:
            cdraw = ImageDraw.Draw(core_img)
            if it.mask_type == "lasso" and len(it.lasso_points) >= 3:
                cdraw.polygon([src_to_grid(u, v) for u, v in it.lasso_points], fill=255)
            else:
                ex, ey, ew, eh = it.ellipse_rect
                pts = [
                    src_to_grid(
                        ex + ew * (0.5 + 0.5 * math.cos(k * math.tau / 32.0)),
                        ey + eh * (0.5 + 0.5 * math.sin(k * math.tau / 32.0)),
                    )
                    for k in range(32)
                ]
                cdraw.polygon(pts, fill=255)

        cbytes = core_img.tobytes()
        for y in range(gh):
            row_off = y * gw
            for x in range(gw):
                pos = row_off + x
                if cbytes[pos] >= 90:
                    if core_owner[pos] == -1:
                        core_count += 1
                    core_owner[pos] = idx
                    owner[pos] = idx
                    dist_map[pos] = 0.0
                    reach_bytes[pos] = 255
                    if expandable:
                        # Only push boundary pixels of the core to the priority queue for speed
                        heapq.heappush(heap, (0.0, x, y, idx))

    # 2. Isotropic 8-neighbor Euclidean Chamfer Voronoi expansion
    max_expand_dist = max(12.0, min(gw, gh) * 0.22)
    nbrs8 = (
        (-1, 0, 1.0),
        (1, 0, 1.0),
        (0, -1, 1.0),
        (0, 1, 1.0),
        (-1, -1, 1.4142),
        (1, -1, 1.4142),
        (-1, 1, 1.4142),
        (1, 1, 1.4142),
    )

    while heap:
        d, x, y, idx = heapq.heappop(heap)
        pos = y * gw + x
        if d > dist_map[pos] + 1e-6:
            continue
        rmask = reachable_masks[idx]
        for dx, dy, step_cost in nbrs8:
            nx, ny = x + dx, y + dy
            if 0 <= nx < gw and 0 <= ny < gh:
                nd = d + step_cost
                if nd > max_expand_dist:
                    continue
                npos = ny * gw + nx
                if core_owner[npos] != -1:
                    continue
                if rmask[npos] > 0 and nd < dist_map[npos]:
                    dist_map[npos] = nd
                    owner[npos] = idx
                    heapq.heappush(heap, (nd, nx, ny, idx))

    # 3. Smooth EVERY item's Voronoi region into organic curves & apply spacing cleanly!
    # Also keep canvas-edge organic margin so expanded regions stay softly rounded near canvas edges
    smooth_radius = max(3.0, min(gw, gh) * 0.032)
    carve_radius = max(1.0, half_gap)

    # First carve uniform spacing along seams between different owners
    seam_img = Image.new("L", (gw, gh), 0)
    seam_bytes = bytearray(total_cells)
    for y in range(gh):
        row_off = y * gw
        for x in range(gw):
            pos = row_off + x
            o = owner[pos]
            if o == -1 or core_owner[pos] != -1:
                continue
            for dx, dy, _ in nbrs8[:4]:
                nx, ny = x + dx, y + dy
                if 0 <= nx < gw and 0 <= ny < gh:
                    no = owner[ny * gw + nx]
                    if no != -1 and no != o:
                        seam_bytes[pos] = 255
                        break
    seam_img = Image.frombytes("L", (gw, gh), bytes(seam_bytes))
    if carve_radius >= 1.2:
        ksize = min(9, int(round(carve_radius)) * 2 + 1)
        seam_img = seam_img.filter(ImageFilter.MaxFilter(size=max(3, ksize)))
    carved_mask = seam_img.tobytes()

    # Build individually smoothed organic curved masks per item
    smoothed_item_masks: List[bytes] = []
    final_owner = [-1] * total_cells
    for idx in range(n):
        raw_b = bytearray(total_cells)
        for pos in range(total_cells):
            if core_owner[pos] == idx:
                raw_b[pos] = 255
            elif can_expand[idx] and owner[pos] == idx and carved_mask[pos] == 0:
                raw_b[pos] = 255

        if can_expand[idx]:
            raw_img = Image.frombytes("L", (gw, gh), bytes(raw_b))
            curved_img = _smooth_organic_curve_mask(raw_img, radius=smooth_radius)
            cb = bytearray(curved_img.tobytes())
            # Guarantee core pixels stay intact & never intrude into another item's core
            for pos in range(total_cells):
                if core_owner[pos] == idx:
                    cb[pos] = 255
                    final_owner[pos] = idx
                elif core_owner[pos] != -1:
                    cb[pos] = 0
                elif cb[pos] > 0 and final_owner[pos] == -1:
                    final_owner[pos] = idx
                elif cb[pos] > 0 and final_owner[pos] != -1:
                    cb[pos] = 0
            smoothed_item_masks.append(bytes(cb))
        else:
            for pos in range(total_cells):
                if core_owner[pos] == idx:
                    final_owner[pos] = idx
            smoothed_item_masks.append(bytes(raw_b))

    # 4. Build dimmed real-photo + soft red wash preview overlay + compute Expanded Utilization
    expanded_count = 0
    for pos in range(total_cells):
        if final_owner[pos] != -1:
            expanded_count += 1

    # Render real dimmed source pixels + subtle red wash in proposed expansion zones (no harsh red outlines!)
    ov_w = min(640, max(240, gw * 2))
    ov_h = max(240, round(ov_w * (canvas_h / max(1.0, float(canvas_w)))))
    overlay_canvas = Image.new("RGBA", (ov_w, ov_h), (0, 0, 0, 0))
    scale_gx = ov_w / float(gw)
    scale_gy = ov_h / float(gh)

    # Extract per-item source-space masks AND composite dimmed real-photo preview
    per_item: Dict[str, ExpansionProposalItem] = {}

    for idx, it in enumerate(items):
        if not can_expand[idx]:
            continue
        cx_g, cy_g, g_per_src_x, g_per_src_y, core_src_cx, core_src_cy, rot_rad = item_transforms[idx]
        cos_inv = math.cos(-rot_rad)
        sin_inv = math.sin(-rot_rad)
        item_mask_g = smoothed_item_masks[idx]

        claimed_pts: List[Tuple[int, int]] = []
        for y in range(gh):
            row_off = y * gw
            for x in range(gw):
                if item_mask_g[row_off + x] > 0:
                    claimed_pts.append((x, y))

        if not claimed_pts:
            continue

        min_u, max_u = 1.0, 0.0
        min_v, max_v = 1.0, 0.0
        for gx, gy in claimed_pts:
            dx = (gx + 0.5) - cx_g
            dy = (gy + 0.5) - cy_g
            ux = dx * cos_inv - dy * sin_inv
            uy = dx * sin_inv + dy * cos_inv
            u = clamp(core_src_cx + ux / max(1e-5, g_per_src_x), 0.0, 1.0)
            v = clamp(core_src_cy + uy / max(1e-5, g_per_src_y), 0.0, 1.0)
            if u < min_u:
                min_u = u
            if u > max_u:
                max_u = u
            if v < min_v:
                min_v = v
            if v > max_v:
                max_v = v

        csx0, csy0, csx1, csy1 = it.core_source_box()
        min_u = max(0.0, min(min_u, csx0))
        min_v = max(0.0, min(min_v, csy0))
        max_u = min(1.0, max(max_u, csx1))
        max_v = min(1.0, max(max_v, csy1))
        span_u = max(0.02, max_u - min_u)
        span_v = max(0.02, max_v - min_v)

        nat_w = max(1, it.image.natural_width)
        nat_h = max(1, it.image.natural_height)
        box_asp = (span_u * nat_w) / max(1.0, span_v * nat_h)
        if box_asp >= 1.0:
            mw = 180
            mh = max(28, round(180 / box_asp))
        else:
            mh = 180
            mw = max(28, round(180 * box_asp))

        cos_r = math.cos(rot_rad)
        sin_r = math.sin(rot_rad)
        mask_bytes = bytearray(mw * mh)
        new_only_bytes = bytearray(mw * mh)
        for my in range(mh):
            v = min_v + ((my + 0.5) / mh) * span_v
            dy_src = (v - core_src_cy) * g_per_src_y
            row_o = my * mw
            for mx in range(mw):
                u = min_u + ((mx + 0.5) / mw) * span_u
                dx_src = (u - core_src_cx) * g_per_src_x
                gx = round(dx_src * cos_r - dy_src * sin_r + cx_g)
                gy = round(dx_src * sin_r + dy_src * cos_r + cy_g)
                if 0 <= gx < gw and 0 <= gy < gh:
                    gpos = gy * gw + gx
                    if item_mask_g[gpos] > 0:
                        mask_bytes[row_o + mx] = 255
                        if core_owner[gpos] == -1:
                            new_only_bytes[row_o + mx] = 255

        mask_img = Image.frombytes("L", (mw, mh), bytes(mask_bytes))
        erode_k = max(3, min(11, (round(min(mw, mh) * 0.05) * 2) + 1))
        mask_img = mask_img.filter(ImageFilter.MinFilter(size=erode_k))
        md = ImageDraw.Draw(mask_img)
        b_pad = max(3, round(min(mw, mh) * 0.04))
        md.rectangle([0, 0, mw - 1, b_pad], fill=0)
        md.rectangle([0, mh - 1 - b_pad, mw - 1, mh - 1], fill=0)
        md.rectangle([0, 0, b_pad, mh - 1], fill=0)
        md.rectangle([mw - 1 - b_pad, 0, mw - 1, mh - 1], fill=0)
        buf = io.BytesIO()
        mask_img.save(buf, format="PNG")

        new_src_cx = (min_u + max_u) / 2.0
        new_src_cy = (min_v + max_v) / 2.0
        shift_dx = (new_src_cx - core_src_cx) * g_per_src_x
        shift_dy = (new_src_cy - core_src_cy) * g_per_src_y
        new_cx_g = cx_g + (shift_dx * cos_r - shift_dy * sin_r)
        new_cy_g = cy_g + (shift_dx * sin_r + shift_dy * cos_r)
        new_draw_w_g = span_u * g_per_src_x

        per_item[it.item_id] = ExpansionProposalItem(
            item_id=it.item_id,
            source_box=(min_u, min_v, max_u, max_v),
            mask_png=buf.getvalue(),
            new_pos_x=clamp(new_cx_g / gw, -0.2, 1.2),
            new_pos_y=clamp(new_cy_g / gh, -0.2, 1.2),
            new_scale=clamp(new_draw_w_g / gw, 0.06, 1.5),
        )

        # Render dimmed original photo + soft red wash into overlay_canvas for the NEW zone only
        src_pil = src_pils.get(it.image.file_path) if src_pils else None
        if src_pil is not None:
            sw, sh = src_pil.size
            crop_box = (
                max(0, int(min_u * sw)),
                max(0, int(min_v * sh)),
                min(sw, max(1, int(max_u * sw))),
                min(sh, max(1, int(max_v * sh))),
            )
            if crop_box[2] > crop_box[0] + 2 and crop_box[3] > crop_box[1] + 2:
                draw_w_ov = max(8, round(new_draw_w_g * scale_gx))
                draw_h_ov = max(8, round(draw_w_ov / max(0.15, box_asp)))
                patch = src_pil.crop(crop_box).convert("RGBA").resize(
                    (draw_w_ov, draw_h_ov), Image.Resampling.BILINEAR
                )
                # Blend a gentle red tint (18%) onto the dimmed preview patch
                red_wash = Image.new("RGBA", (draw_w_ov, draw_h_ov), (255, 65, 65, 255))
                patch = Image.blend(patch, red_wash, alpha=0.22)

                new_mask = Image.frombytes("L", (mw, mh), bytes(new_only_bytes)).resize(
                    (draw_w_ov, draw_h_ov), Image.Resampling.BILINEAR
                )
                new_mask = new_mask.filter(ImageFilter.GaussianBlur(radius=max(2.0, min(draw_w_ov, draw_h_ov) * 0.04)))
                # Dim opacity to ~48% so proposed expand looks soft & ghosted
                new_mask = new_mask.point(lambda v: round(v * 0.48))
                patch.putalpha(new_mask)

                if abs(it.rotation) > 0.1:
                    patch = patch.rotate(-it.rotation, resample=Image.Resampling.BILINEAR, expand=True)

                px_ov = round(new_cx_g * scale_gx - patch.width / 2.0)
                py_ov = round(new_cy_g * scale_gy - patch.height / 2.0)
                overlay_canvas.alpha_composite(patch, (px_ov, py_ov))

    overlay_qimg = pil_to_qimage(overlay_canvas)
    core_util = (core_count / float(total_cells)) * 100.0
    exp_util = (expanded_count / float(total_cells)) * 100.0
    return ExpansionProposal(
        core_utilization=core_util,
        expanded_utilization=exp_util,
        overlay_qimage=overlay_qimg,
        per_item=per_item,
    )


def apply_manual_lasso_expand(
    item: MosaicItem,
    canvas_norm_points: List[Tuple[float, float]],
    canvas_w: float,
    canvas_h: float,
) -> bool:
    """
    Maps a freehand Lasso polygon drawn directly on the Mosaic canvas into `item`'s
    original source photo space, unions it smoothly with `item`'s existing mask,
    and updates `item.expanded_mask_box` / `expanded_mask_png` without shifting the core!
    """
    if len(canvas_norm_points) < 3 or canvas_w <= 0 or canvas_h <= 0:
        return False

    # Base core geometry on canvas
    sx0, sy0, sx1, sy1 = item.core_source_box()
    core_src_w = max(0.02, sx1 - sx0)
    core_src_h = max(0.02, sy1 - sy0)
    core_src_cx = (sx0 + sx1) / 2.0
    core_src_cy = (sy0 + sy1) / 2.0

    nat_w = max(1, item.image.natural_width)
    nat_h = max(1, item.image.natural_height)
    core_asp = (core_src_w * nat_w) / max(1.0, core_src_h * nat_h)

    if item.pre_expand_pose is None:
        item.pre_expand_pose = (item.pos_x, item.pos_y, item.scale)
    base_px, base_py, base_scale = item.pre_expand_pose

    draw_w = max(8.0, base_scale * canvas_w)
    draw_h = max(8.0, draw_w / max(0.15, core_asp))
    cx_c = base_px * canvas_w
    cy_c = base_py * canvas_h

    c_per_src_x = draw_w / core_src_w
    c_per_src_y = draw_h / core_src_h
    rot_rad = math.radians(item.rotation)
    cos_inv = math.cos(-rot_rad)
    sin_inv = math.sin(-rot_rad)
    cos_r = math.cos(rot_rad)
    sin_r = math.sin(rot_rad)

    # Convert drawn canvas polygon into normalized source photo coordinates (u, v)
    drawn_uv: List[Tuple[float, float]] = []
    for nx, ny in canvas_norm_points:
        dx = nx * canvas_w - cx_c
        dy = ny * canvas_h - cy_c
        ux = dx * cos_inv - dy * sin_inv
        uy = dx * sin_inv + dy * cos_inv
        u = clamp(core_src_cx + ux / max(1e-5, c_per_src_x), 0.01, 0.99)
        v = clamp(core_src_cy + uy / max(1e-5, c_per_src_y), 0.01, 0.99)
        drawn_uv.append((u, v))

    # Compute union bounding box of (existing mask box + core box + drawn loop)
    prev_box = item.expanded_mask_box if item.expanded_mask_box is not None else (sx0, sy0, sx1, sy1)
    min_u = max(0.0, min(prev_box[0], sx0, *(p[0] for p in drawn_uv)))
    min_v = max(0.0, min(prev_box[1], sy0, *(p[1] for p in drawn_uv)))
    max_u = min(1.0, max(prev_box[2], sx1, *(p[0] for p in drawn_uv)))
    max_v = min(1.0, max(prev_box[3], sy1, *(p[1] for p in drawn_uv)))
    span_u = max(0.02, max_u - min_u)
    span_v = max(0.02, max_v - min_v)

    box_asp = (span_u * nat_w) / max(1.0, span_v * nat_h)
    if box_asp >= 1.0:
        mw = 220
        mh = max(32, round(220 / box_asp))
    else:
        mh = 220
        mw = max(32, round(220 * box_asp))

    def uv_to_local(u: float, v: float) -> Tuple[float, float]:
        return ((u - min_u) / span_u * mw, (v - min_v) / span_v * mh)

    mask_img = Image.new("L", (mw, mh), 0)
    mdraw = ImageDraw.Draw(mask_img)

    # 1. Paste existing expanded mask if present, otherwise draw core lasso/ellipse
    if item.expanded_mask_box is not None and item.expanded_mask_png is not None:
        old_m = Image.open(io.BytesIO(item.expanded_mask_png)).convert("L")
        ox0, oy0, ox1, oy1 = item.expanded_mask_box
        lx0, ly0 = uv_to_local(ox0, oy0)
        lx1, ly1 = uv_to_local(ox1, oy1)
        ow = max(2, round(lx1 - lx0))
        oh = max(2, round(ly1 - ly0))
        mask_img.paste(old_m.resize((ow, oh), Image.Resampling.BICUBIC), (round(lx0), round(ly0)))
    else:
        if item.mask_type == "lasso" and len(item.lasso_points) >= 3:
            mdraw.polygon([uv_to_local(u, v) for u, v in item.lasso_points], fill=255)
        else:
            ex, ey, ew, eh = item.ellipse_rect
            p0 = uv_to_local(ex, ey)
            p1 = uv_to_local(ex + ew, ey + eh)
            mdraw.ellipse([p0[0], p0[1], p1[0], p1[1]], fill=255)

    # 2. Union the user's newly drawn freehand Lasso loop!
    mdraw.polygon([uv_to_local(u, v) for u, v in drawn_uv], fill=255)

    # Smooth curves slightly
    mask_img = _smooth_organic_curve_mask(mask_img, radius=2.5)
    buf = io.BytesIO()
    mask_img.save(buf, format="PNG")

    # Re-center canvas placement so the core stays 100% pixel-locked
    new_src_cx = (min_u + max_u) / 2.0
    new_src_cy = (min_v + max_v) / 2.0
    shift_dx = (new_src_cx - core_src_cx) * c_per_src_x
    shift_dy = (new_src_cy - core_src_cy) * c_per_src_y
    new_cx_c = cx_c + (shift_dx * cos_r - shift_dy * sin_r)
    new_cy_c = cy_c + (shift_dx * sin_r + shift_dy * cos_r)

    item.expanded_mask_box = (min_u, min_v, max_u, max_v)
    item.expanded_mask_png = buf.getvalue()
    item.pos_x = clamp(new_cx_c / canvas_w, -0.2, 1.2)
    item.pos_y = clamp(new_cy_c / canvas_h, -0.2, 1.2)
    item.scale = clamp((span_u * c_per_src_x) / canvas_w, 0.06, 1.6)
    return True
