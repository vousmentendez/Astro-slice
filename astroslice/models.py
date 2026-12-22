from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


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
    aspect_preset: str = "16:9"  # '16:9', '21:9', '3:1', '4:5', '1:1', 'custom'
    custom_width: int = 1920
    custom_height: int = 1080
    strip_count: int = 5  # 2 - 15
    angle: float = 15.0  # -45 to +45 degrees
    border_width: int = 4  # px relative to 1920px reference
    border_color: str = "#000000"
    background_color: str = "#121212"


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
    # Text options
    text: str = "© AstroSlice Photography"
    font_family: str = "Segoe UI"
    font_bold: bool = True
    font_size: int = 36  # 12 - 120 base size
    text_color: str = "#ffffff"
    text_shadow: bool = True
    # Image logo options
    logo_path: str = ""
    # Shared layout options
    opacity: int = 80  # 0 - 100
    scale: int = 22  # 5 - 100 (% of canvas width)
    padding: float = 4.0  # 0 - 15 (% of short edge)
    anchor: str = "bottom-right"  # 9 anchors or 'custom'
    custom_x: float = 0.85  # normalized 0..1 center X when anchor == 'custom'
    custom_y: float = 0.90  # normalized 0..1 center Y when anchor == 'custom'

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
