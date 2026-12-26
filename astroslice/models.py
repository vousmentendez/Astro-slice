from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import List, Optional, Tuple


@dataclass
class LoadedImage:
    file_path: str
    name: str
    natural_width: int
    natural_height: int


@dataclass
class StripItem:
    strip_id: str
    image: Optional[LoadedImage] = None
    offset_x: float = 0.0  # Fraction of canvas width
    offset_y: float = 0.0  # Fraction of canvas height
    scale: float = 1.0  # Multiplier on cover-strip base scale (0.2 - 5.0)
    rotation: float = 0.0  # Degrees (-180 to +180)

    def reset_transform(self) -> None:
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.scale = 1.0
        self.rotation = 0.0


@dataclass
class GridSettings:
    aspect_preset: str = "16:9"
    orientation: str = "landscape"  # 'landscape' | 'portrait'
    custom_width: int = 1920
    custom_height: int = 1080
    strip_count: int = 5  # 2 - 15
    angle: float = 15.0  # -45 to +45 degrees
    border_width: int = 4  # px relative to 1920px reference
    border_color: str = "#000000"
    background_color: str = "#121212"
    bg_mode: str = "solid"  # 'solid' | 'blur'
    bg_blur: int = 35
    bg_dim: int = 45
    carousel_splits: int = 1  # 1 = off, 2..10 = Instagram Carousel slides
    carousel_splits: int = 1  # 1 = single image, 2..10 = split into Instagram carousel slides


@dataclass
class MosaicItem:
    """Single nebula / astronomical object inside the Seamless Nebula Mosaic."""

    item_id: str
    image: LoadedImage
    mask_type: str = "ellipse"  # 'ellipse' | 'lasso'
    # Normalized 0..1 polygon vertices on source image when mask_type == 'lasso'
    lasso_points: List[Tuple[float, float]] = field(default_factory=list)
    # Normalized (x, y, w, h) on source image when mask_type == 'ellipse'
    ellipse_rect: Tuple[float, float, float, float] = (0.04, 0.04, 0.92, 0.92)
    feather: float = 22.0  # 0..100 softness (% of cutout short edge)
    black_cut: int = 10  # 0..80 crush dark sky background to pure black
    blend_mode: str = "screen"  # 'screen' | 'lighten' | 'normal'
    # Canvas placement (normalized 0..1 center, width fraction, degrees)
    pos_x: float = 0.5
    pos_y: float = 0.5
    scale: float = 0.34  # cutout width as fraction of canvas width
    rotation: float = 0.0
    label: str = ""
    show_label: bool = True
    # Non-destructive Voronoi expansion data (keeps original lasso_points intact!)
    expanded_mask_box: Optional[Tuple[float, float, float, float]] = None  # (x0, y0, x1, y1) norm on source
    expanded_mask_png: Optional[bytes] = None  # grayscale L mask PNG inside expanded_mask_box
    pre_expand_pose: Optional[Tuple[float, float, float]] = None  # saved (pos_x, pos_y, scale)

    def clear_expansion(self) -> None:
        if self.pre_expand_pose is not None:
            self.pos_x, self.pos_y, self.scale = self.pre_expand_pose
            self.pre_expand_pose = None
        self.expanded_mask_box = None
        self.expanded_mask_png = None

    def cutout_aspect(self) -> float:
        """Approximate width/height ratio of the active masked cutout."""
        nat_w = max(1, self.image.natural_width)
        nat_h = max(1, self.image.natural_height)
        if self.expanded_mask_box is not None:
            x0, y0, x1, y1 = self.expanded_mask_box
            cw = max(0.05, x1 - x0) * nat_w
            ch = max(0.05, y1 - y0) * nat_h
            return max(0.2, min(5.0, cw / ch))
        if self.mask_type == "lasso" and len(self.lasso_points) >= 3:
            xs = [p[0] for p in self.lasso_points]
            ys = [p[1] for p in self.lasso_points]
            cw = max(0.05, max(xs) - min(xs)) * nat_w
            ch = max(0.05, max(ys) - min(ys)) * nat_h
            return max(0.2, min(5.0, cw / ch))
        _, _, ew, eh = self.ellipse_rect
        cw = max(0.05, ew) * nat_w
        ch = max(0.05, eh) * nat_h
        return max(0.2, min(5.0, cw / ch))

    def core_source_box(self) -> Tuple[float, float, float, float]:
        """Normalized (x0, y0, x1, y1) of the original lasso/ellipse mask on the source image."""
        if self.mask_type == "lasso" and len(self.lasso_points) >= 3:
            xs = [p[0] for p in self.lasso_points]
            ys = [p[1] for p in self.lasso_points]
            return (
                max(0.0, min(xs)),
                max(0.0, min(ys)),
                min(1.0, max(xs)),
                min(1.0, max(ys)),
            )
        ex, ey, ew, eh = self.ellipse_rect
        return (
            max(0.0, ex),
            max(0.0, ey),
            min(1.0, ex + ew),
            min(1.0, ey + eh),
        )


@dataclass
class MosaicSettings:
    aspect_preset: str = "4:5"
    orientation: str = "portrait"  # 'landscape' | 'portrait'
    custom_width: int = 1600
    custom_height: int = 2400
    background_color: str = "#030305"
    bg_mode: str = "solid"  # 'solid' | 'blur'
    bg_blur: int = 40
    bg_dim: int = 60
    carousel_splits: int = 1  # 1 = off, 2..10 = Instagram Carousel slides
    layout_style: str = "organic"  # 'organic' | 'hero' | 'staggered'
    hero_item_id: str = ""  # item_id chosen as centerpiece in 'hero' layout style
    target_utilization: float = 82.0  # 55..95 (%) target die/canvas utilization
    spacing: float = 3.0  # 0..15 (%) uniform spacing between objects
    preview_expand: bool = True  # highlight proposed red Voronoi mask expansion
    show_labels: bool = True
    label_font_family: str = "Segoe UI"
    label_font_size: int = 24  # relative to 1920px reference
    label_color: str = "#e5e5e5"
    label_opacity: int = 85  # 0..100


@dataclass
class SummarySlot:
    """Single numbered slot (01..12) in the Year-End Summary typographic mask layout."""

    slot_id: str
    number_text: str  # "01", "02", ..., "12"
    number_side: str = "left"  # 'left' | 'right'
    image: Optional[LoadedImage] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    scale: float = 1.0
    rotation: float = 0.0

    def reset_transform(self) -> None:
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.scale = 1.0
        self.rotation = 0.0


@dataclass
class SummarySettings:
    aspect_preset: str = "3:2"
    orientation: str = "landscape"
    custom_width: int = 2400
    custom_height: int = 1600
    slot_count: int = 12  # 6, 9, 12
    columns: int = 3  # 2, 3, 4
    show_title: bool = True
    title_text: str = "2026 YEAR IN REVIEW"
    title_font_family: str = "Impact"
    title_size: int = 92  # relative to 1920px
    title_color: str = "#ffffff"
    number_font_family: str = "Impact"
    number_shade: int = 38  # 0..80% dark tint on digits outside photo rect for legibility
    cell_gap: int = 28  # px relative to 1920px
    background_color: str = "#000000"
    bg_mode: str = "solid"  # 'solid' | 'blur'
    bg_blur: int = 38
    bg_dim: int = 55
    carousel_splits: int = 1  # 1 = off, 2..10 = Instagram Carousel slides


@dataclass
class BentoSlot:
    """Single tile in the Classic Equal Grid / Bento Highlight Grid layout."""

    slot_id: str
    image: Optional[LoadedImage] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    scale: float = 1.0
    rotation: float = 0.0

    def reset_transform(self) -> None:
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.scale = 1.0
        self.rotation = 0.0


@dataclass
class BentoSettings:
    aspect_preset: str = "4:5"
    orientation: str = "portrait"
    custom_width: int = 1600
    custom_height: int = 2000
    style: str = "equal"  # 'equal' (classic rows x cols) | 'bento' (dynamic highlight tiles)
    rows: int = 3  # 1..5 for equal grid
    cols: int = 3  # 1..5 for equal grid
    bento_count: int = 6  # 3..12 tiles for dynamic bento mode
    bento_seed: int = 1
    gap: int = 18  # px relative to 1920px
    outer_padding: int = 28  # px relative to 1920px
    corner_radius: int = 10  # px relative to 1920px
    background_color: str = "#0c0c0e"
    bg_mode: str = "solid"  # 'solid' | 'blur'
    bg_blur: int = 35
    bg_dim: int = 45
    carousel_splits: int = 1  # 1 = off, 2..10 = Instagram Carousel slides


@dataclass
class CropRect:
    """Normalized 0..1 coordinates relative to the original image dimensions."""

    x: float = 0.0
    y: float = 0.0
    width: float = 1.0
    height: float = 1.0


@dataclass
class WatermarkConfig:
    enabled: bool = False
    wm_type: str = "text"  # 'text' | 'image'
    text: str = "© AstroSlice Photography"
    font_family: str = "Segoe UI"
    font_bold: bool = True
    font_size: int = 36  # 12 - 120 base size
    text_color: str = "#ffffff"
    text_shadow: bool = True
    logo_path: str = ""
    opacity: int = 80  # 0 - 100
    scale: int = 22  # 5 - 100 (% of canvas width)
    padding: float = 4.0  # 0 - 15 (% of short edge)
    anchor: str = "bottom-right"  # 9 anchors or 'custom'
    custom_x: float = 0.85
    custom_y: float = 0.90

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "WatermarkConfig":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


@dataclass
class WatermarkPreset:
    preset_id: str
    name: str
    config: WatermarkConfig = field(default_factory=WatermarkConfig)

    def to_dict(self) -> dict:
        return {
            "preset_id": self.preset_id,
            "name": self.name,
            "config": self.config.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WatermarkPreset":
        return cls(
            preset_id=str(data.get("preset_id", "")),
            name=str(data.get("name", "Preset")),
            config=WatermarkConfig.from_dict(data.get("config", {})),
        )
