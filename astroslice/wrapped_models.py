from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .i18n import get_language
from .models import LoadedImage


@dataclass
class WrappedCardItem:
    """Single card inside Stacked Banner Cards, Adaptive Category Grid, or Before/After."""

    card_id: str
    image: Optional[LoadedImage] = None
    title: str = "Category 1"
    subtitle: str = ""
    stat_right: str = "00 photos"
    gear_png_path: str = ""
    gear_side: str = "left"  # 'left' | 'right'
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
class WrappedSlide:
    """A single slide in an Astro Wrapped deck."""

    slide_id: str
    preset_id: str = "cover"
    # 'full_stat' | 'framed' | 'magnifier' | 'cards' | 'grid_2x2' | 'mega_wall' | 'before_after'
    template: str = "full_stat"
    theme: str = "dark"  # 'dark' | 'light' | 'blur'
    bg_color: str = "#000000"
    bg_blur: int = 38
    bg_dim: int = 45

    # Primary photo (used by full_stat, framed, magnifier)
    image: Optional[LoadedImage] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    scale: float = 1.0
    rotation: float = 0.0
    frame_inset: int = 0
    frame_w_pct: int = 100  # 40..100 (%)
    frame_h_pct: int = 100  # 30..100 (%)
    frame_y_offset: int = 0  # -30..+30 (%)
    corner_radius: int = 24  # px relative to 1080w

    # Before / After split direction
    split_dir: str = "horizontal"  # 'horizontal' (Left/Right) | 'vertical' (Top/Bottom)

    # Text scrim behind typography
    scrim_mode: str = "gradient"  # 'gradient' | 'blur' | 'none'
    scrim_opacity: int = 72
    scrim_height: int = 38

    # Typography
    show_kicker: bool = True
    kicker: str = "2026 Wrapped"
    label_above: str = ""
    headline: str = "2026 Wrapped"
    subtitle: str = "My year in astrophotography"
    text_pos: str = "bottom"  # 'bottom' | 'top'
    text_align: str = "left"  # 'left' | 'center' | 'right'
    font_family: str = "Segoe UI"
    headline_size: int = 86
    text_color: str = ""  # empty = auto

    # Magnifier Loupe
    loupe_target_x: float = 0.72
    loupe_target_y: float = 0.14
    loupe_pos_x: float = 0.36
    loupe_pos_y: float = 0.28
    loupe_radius: float = 0.17
    loupe_zoom: float = 8.0
    loupe_label: str = "Object ID"

    # Stacked Banner Cards / Adaptive Grid / Before-After (2 cards)
    cards: List[WrappedCardItem] = field(default_factory=list)

    # Mega Collage Wall photos (1 or many!)
    wall_images: List[LoadedImage] = field(default_factory=list)
    wall_bento: bool = True  # True = randomized Bento wall when 2+ photos
    wall_seed: int = 1

    # WeChat multi-strip assignment (0 = Image 1, 1 = Image 2, 2 = Image 3, ...)
    strip_index: int = 0

    def reset_transform(self) -> None:
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.scale = 1.0
        self.rotation = 0.0


@dataclass
class WrappedDeckSettings:
    aspect_preset: str = "4:5"
    orientation: str = "portrait"
    custom_width: int = 1080
    custom_height: int = 1350
    global_kicker: str = "2026 Wrapped"
    wechat_stitch: bool = False
    wechat_strip_count: int = 1
    active_strip_idx: int = 0
    wechat_per_strip: int = 5
    wechat_gap: int = 0


def get_wechat_strip_entries(
    slides: List[WrappedSlide], strip_idx: int
) -> List[tuple[int, WrappedSlide]]:
    """Returns list of (global_slide_idx, slide) belonging to the given WeChat strip."""
    return [(i, s) for i, s in enumerate(slides) if s.strip_index == strip_idx]


def get_wechat_strip_groups(
    slides: List[WrappedSlide], strip_count: int
) -> List[List[WrappedSlide]]:
    """Returns non-empty vertical strip groups in order (each group can have any slide count)."""
    count = max(1, int(strip_count))
    groups: List[List[WrappedSlide]] = []
    for k in range(count):
        g = [s for s in slides if s.strip_index == k]
        if g:
            groups.append(g)
    # Fallback: include any orphan slides with strip_index >= count
    orphans = [s for s in slides if s.strip_index >= count or s.strip_index < 0]
    if orphans:
        groups.append(orphans)
    return groups


# 16 Original Localized Astrophotography Wrapped Presets (EN / ZH / VI, keeping "Wrapped" intact!)
WRAPPED_PRESET_LIST: List[Dict] = [
    {
        "id": "cover",
        "name_en": "Cover — Year Wrapped",
        "name_zh": "封面 — 年度 Wrapped",
        "name_vi": "Ảnh bìa — Wrapped năm",
        "template": "full_stat",
        "theme": "dark",
        "show_kicker": False,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "gradient",
        "headline_size": 96,
        "i18n": {
            "en": ("", "2026 Wrapped", "A year of deep-sky & nightscape captures", ""),
            "zh": ("", "2026 Wrapped", "我的年度星空与深空摄影集", ""),
            "vi": ("", "2026 Wrapped", "Hành trình chụp ảnh bầu trời đêm", ""),
        },
    },
    {
        "id": "total_exposure",
        "name_en": "Stat — Total Integration",
        "name_zh": "统计 — 全年累计曝光",
        "name_vi": "Thống kê — Tổng thời gian phơi sáng",
        "template": "full_stat",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "gradient",
        "headline_size": 84,
        "i18n": {
            "en": ("Total Integration", "000 hours", "Across 00 imaging sessions", ""),
            "zh": ("全年累计曝光", "000 小时", "共完成 00 次观测拍摄", ""),
            "vi": ("Tổng thời gian phơi sáng", "000 giờ", "Qua 00 buổi chụp trong năm", ""),
        },
    },
    {
        "id": "nights_under_stars",
        "name_en": "Stat — Clear Skies Logged",
        "name_zh": "统计 — 全年出勤晴夜",
        "name_vi": "Thống kê — Số đêm săn sao",
        "template": "full_stat",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "gradient",
        "headline_size": 76,
        "i18n": {
            "en": ("Clear Skies Logged", "00 nights", "Chasing dark skies & crisp horizons", ""),
            "zh": ("全年出勤记录", "00 个晴夜", "追逐暗夜与通透的星空", ""),
            "vi": ("Số đêm săn sao", "00 đêm", "Theo đuổi bầu trời quang đãng", ""),
        },
    },
    {
        "id": "most_liked",
        "name_en": "Framed — Community Favorite",
        "name_zh": "相框 — 最受欢迎作品",
        "name_vi": "Khung nổi — Tác phẩm nhiều like nhất",
        "template": "framed",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "none",
        "headline_size": 88,
        "i18n": {
            "en": ("Community Favorite", "0,000 likes", "Target Name · Platform", ""),
            "zh": ("最受欢迎作品", "0,000 赞", "天体名称 · 发布平台", ""),
            "vi": ("Tác phẩm được yêu thích nhất", "0,000 lượt thích", "Tên mục tiêu · Nền tảng", ""),
        },
    },
    {
        "id": "before_after",
        "name_en": "Before / After — Processing Magic",
        "name_zh": "前后对比 — 后期蜕变",
        "name_vi": "Before / After — Màn hậu kỳ ấn tượng",
        "template": "before_after",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "none",
        "headline_size": 68,
        "i18n": {
            "en": ("Processing Transformation", "Before / After", "Target Name · Raw Stack vs Final Render", ""),
            "zh": ("后期蜕变对比", "Before / After", "天体名称 · 原始叠加 vs 最终成片", ""),
            "vi": ("Màn hậu kỳ ấn tượng nhất", "Before / After", "Tên mục tiêu · Ảnh stack gốc vs Thành phẩm", ""),
        },
        "cards_i18n": {
            "en": [("BEFORE", "Raw Stack", ""), ("AFTER", "Final Render", "")],
            "zh": [("BEFORE", "原始叠加", ""), ("AFTER", "最终成片", "")],
            "vi": [("BEFORE", "Ảnh gốc", ""), ("AFTER", "Sau hậu kỳ", "")],
        },
    },
    {
        "id": "longest_photo",
        "name_en": "Framed — Deepest Project",
        "name_zh": "相框 — 最深曝光项目",
        "name_vi": "Khung nổi — Dự án phơi sáng sâu nhất",
        "template": "framed",
        "theme": "light",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "none",
        "headline_size": 92,
        "i18n": {
            "en": ("Deepest Project", "00 hours", "Target Name · 000 sub-exposures", ""),
            "zh": ("最深曝光项目", "00 小时", "天体名称 · 000 张单张叠加", ""),
            "vi": ("Dự án phơi sáng sâu nhất", "00 giờ", "Tên mục tiêu · 000 ảnh thành phần", ""),
        },
    },
    {
        "id": "subframes",
        "name_en": "Stat — Frames Captured",
        "name_zh": "统计 — 全年拍摄张数",
        "name_vi": "Thống kê — Tổng số khung hình",
        "template": "full_stat",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "gradient",
        "headline_size": 96,
        "i18n": {
            "en": ("Frames Captured", "0,000", "Calibrated light frames stacked", ""),
            "zh": ("全年拍摄张数", "0,000", "累计有效亮场单张", ""),
            "vi": ("Tổng số khung hình", "0,000", "Tổng số frame đã thu thập", ""),
        },
    },
    {
        "id": "favorite_moment",
        "name_en": "Framed — Personal Highlight",
        "name_zh": "相框 — 年度难忘瞬间",
        "name_vi": "Khung nổi — Khoảnh khắc đáng nhớ",
        "template": "framed",
        "theme": "dark",
        "show_kicker": False,
        "text_pos": "bottom",
        "text_align": "center",
        "scrim_mode": "none",
        "headline_size": 84,
        "i18n": {
            "en": ("Personal Highlight", "Memorable Night", "Date · Dark-Sky Site", ""),
            "zh": ("年度难忘瞬间", "高光之夜", "日期 · 观测地点", ""),
            "vi": ("Khoảnh khắc đáng nhớ", "Đêm chụp ấn tượng", "Ngày · Địa điểm", ""),
        },
    },
    {
        "id": "magnifier_furthest",
        "name_en": "Magnifier — Deepest Reach",
        "name_zh": "放大镜 — 触及最远深空",
        "name_vi": "Kính lúp — Tầm với xa nhất",
        "template": "magnifier",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "gradient",
        "headline_size": 74,
        "i18n": {
            "en": ("Deepest Reach", "0.0 billion light-years", "Target Name / Catalog ID", "Catalog ID"),
            "zh": ("触及最远深空", "0.0 亿光年", "天体名称 / 编号", "天体编号"),
            "vi": ("Tầm với xa nhất", "0.0 tỷ năm ánh sáng", "Tên vật thể / Mã danh mục", "Mã vật thể"),
        },
    },
    {
        "id": "magnifier_faintest",
        "name_en": "Magnifier — Faintest Detection",
        "name_zh": "放大镜 — 极限暗弱探测",
        "name_vi": "Kính lúp — Phát hiện mờ nhất",
        "template": "magnifier",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "bottom",
        "text_align": "left",
        "scrim_mode": "gradient",
        "headline_size": 82,
        "i18n": {
            "en": ("Faintest Detection", "Magnitude 00.0", "Starfield · Bandpass", "Catalog ID"),
            "zh": ("极限暗弱探测", "星等 00.0", "天区名称 · 波段", "天体编号"),
            "vi": ("Phát hiện mờ nhất", "Cấp sao 00.0", "Vùng trời · Kính lọc", "Mã danh mục"),
        },
    },
    {
        "id": "what_photographed",
        "name_en": "Cards — Targets by Type (Add / Remove)",
        "name_zh": "横卡 — 年度拍摄分类 (可增删)",
        "name_vi": "Thẻ ngang — Phân loại chủ thể (Thêm / Bớt)",
        "template": "cards",
        "theme": "light",
        "show_kicker": True,
        "i18n": {
            "en": ("Targets by Type", "", "", ""),
            "zh": ("年度拍摄分类", "", "", ""),
            "vi": ("Phân loại chủ thể", "", "", ""),
        },
        "cards_i18n": {
            "en": [("Category 1", "", "00 works"), ("Category 2", "", "00 works"), ("Category 3", "", "00 works")],
            "zh": [("分类 1", "", "00 幅"), ("分类 2", "", "00 幅"), ("分类 3", "", "00 幅")],
            "vi": [("Thể loại 1", "", "00 ảnh"), ("Thể loại 2", "", "00 ảnh"), ("Thể loại 3", "", "00 ảnh")],
        },
    },
    {
        "id": "top_constellations",
        "name_en": "Cards — Favorite Sky Regions",
        "name_zh": "横卡 — 最常瞄准的星座",
        "name_vi": "Thẻ ngang — Vùng trời chụp nhiều nhất",
        "template": "cards",
        "theme": "light",
        "show_kicker": True,
        "i18n": {
            "en": ("Favorite Sky Regions", "", "", ""),
            "zh": ("最常瞄准的星座", "", "", ""),
            "vi": ("Vùng trời chụp nhiều nhất", "", "", ""),
        },
        "cards_i18n": {
            "en": [("Constellation 1", "00 works · 00 hours", ""), ("Constellation 2", "00 works · 00 hours", "")],
            "zh": [("星座 1", "00 幅 · 00 小时", ""), ("星座 2", "00 幅 · 00 小时", "")],
            "vi": [("Chòm sao 1", "00 ảnh · 00 giờ", ""), ("Chòm sao 2", "00 ảnh · 00 giờ", "")],
        },
    },
    {
        "id": "gear_cameras",
        "name_en": "Cards + PNG — Primary Imaging Rig",
        "name_zh": "横卡+PNG — 主力摄影器材",
        "name_vi": "Thẻ + PNG — Bộ thiết bị chủ lực",
        "template": "cards",
        "theme": "light",
        "show_kicker": True,
        "i18n": {
            "en": ("Primary Imaging Rig", "", "", ""),
            "zh": ("主力摄影器材", "", "", ""),
            "vi": ("Bộ thiết bị chủ lực", "", "", ""),
        },
        "cards_i18n": {
            "en": [("Camera / Scope 1", "", "00h"), ("Camera / Scope 2", "", "00h"), ("Camera / Scope 3", "", "00h")],
            "zh": [("相机 / 望远镜 1", "", "00h"), ("相机 / 望远镜 2", "", "00h"), ("相机 / 望远镜 3", "", "00h")],
            "vi": [("Tên máy ảnh / Kính 1", "", "00h"), ("Tên máy ảnh / Kính 2", "", "00h"), ("Tên máy ảnh / Kính 3", "", "00h")],
        },
    },
    {
        "id": "deep_sky_2x2",
        "name_en": "Grid — Deep-Sky Summary (Add / Remove)",
        "name_zh": "网格 — 深空分类汇总 (可增删)",
        "name_vi": "Lưới ô — Tổng hợp Deep-Sky (Thêm / Bớt)",
        "template": "grid_2x2",
        "theme": "light",
        "show_kicker": True,
        "i18n": {
            "en": ("00 Deep-Sky Targets", "", "", ""),
            "zh": ("00 个深空天体目标", "", "", ""),
            "vi": ("00 mục tiêu Deep-Sky", "", "", ""),
        },
        "cards_i18n": {
            "en": [
                ("Category 1", "00 works · 00h", ""),
                ("Category 2", "00 works · 00h", ""),
                ("Category 3", "00 works · 00h", ""),
                ("Category 4", "00 works · 00h", ""),
            ],
            "zh": [
                ("分类 1", "00 幅 · 00h", ""),
                ("分类 2", "00 幅 · 00h", ""),
                ("分类 3", "00 幅 · 00h", ""),
                ("分类 4", "00 幅 · 00h", ""),
            ],
            "vi": [
                ("Thể loại 1", "00 ảnh · 00h", ""),
                ("Thể loại 2", "00 ảnh · 00h", ""),
                ("Thể loại 3", "00 ảnh · 00h", ""),
                ("Thể loại 4", "00 ảnh · 00h", ""),
            ],
        },
    },
    {
        "id": "mega_wall",
        "name_en": "Mega Wall — Completed Works",
        "name_zh": "照片墙 — 全年成片合集",
        "name_vi": "Tường ảnh — Bộ sưu tập hoàn thiện",
        "template": "mega_wall",
        "theme": "light",
        "show_kicker": True,
        "i18n": {
            "en": ("00 Completed Works", "", "", ""),
            "zh": ("全年 00 幅成片合集", "", "", ""),
            "vi": ("00 tác phẩm hoàn thiện", "", "", ""),
        },
    },
    {
        "id": "most_stars",
        "name_en": "Stat (Top) — Standout Metric",
        "name_zh": "顶部统计 — 年度亮眼数据",
        "name_vi": "Thống kê trên — Con số ấn tượng",
        "template": "full_stat",
        "theme": "dark",
        "show_kicker": True,
        "text_pos": "top",
        "text_align": "left",
        "scrim_mode": "gradient",
        "headline_size": 92,
        "i18n": {
            "en": ("Standout Metric", "00,000", "Target Name · Detail", ""),
            "zh": ("年度亮眼数据", "00,000", "天体名称 · 说明", ""),
            "vi": ("Con số ấn tượng", "00,000", "Tên vật thể · Chi tiết", ""),
        },
    },
]


def _get_spec(preset_id: str) -> Dict:
    return next((p for p in WRAPPED_PRESET_LIST if p["id"] == preset_id), WRAPPED_PRESET_LIST[0])


def create_slide_from_preset(
    preset_id: str,
    global_kicker: str = "2026 Wrapped",
    lang: Optional[str] = None,
) -> WrappedSlide:
    spec = _get_spec(preset_id)
    use_lang = lang if lang in ("en", "zh", "vi") else get_language()
    if use_lang not in ("en", "zh", "vi"):
        use_lang = "en"

    i18n_map = spec.get("i18n", {})
    lbl, hl, sub, loupe_lbl = i18n_map.get(use_lang, i18n_map.get("en", ("", "", "", "")))

    sid = f"ws-{int(time.time() * 1000)}-{preset_id}"
    cards_raw = spec.get("cards_i18n", {}).get(use_lang, spec.get("cards_i18n", {}).get("en", []))
    cards = [
        WrappedCardItem(
            card_id=f"{sid}-c{idx}",
            title=t,
            subtitle=s,
            stat_right=st,
        )
        for idx, (t, s, st) in enumerate(cards_raw)
    ]
    theme = spec.get("theme", "dark")
    bg_color = "#ffffff" if theme == "light" else "#000000"
    return WrappedSlide(
        slide_id=sid,
        preset_id=preset_id,
        template=spec.get("template", "full_stat"),
        theme=theme,
        bg_color=bg_color,
        show_kicker=spec.get("show_kicker", True),
        kicker=global_kicker,
        label_above=lbl,
        headline=hl,
        subtitle=sub,
        text_pos=spec.get("text_pos", "bottom"),
        text_align=spec.get("text_align", "left"),
        scrim_mode=spec.get("scrim_mode", "gradient"),
        headline_size=spec.get("headline_size", 84),
        loupe_label=loupe_lbl,
        cards=cards,
    )


def retranslate_wrapped_slides(slides: List[WrappedSlide], new_lang: str) -> None:
    """
    Updates default preset strings on Wrapped slides when user switches app language
    (EN / ZH / VI), preserving any custom text the user already edited AND keeping 'Wrapped'!
    """
    if new_lang not in ("en", "zh", "vi"):
        new_lang = "en"
    for sl in slides:
        spec = _get_spec(sl.preset_id)
        i18n_map = spec.get("i18n", {})
        if not i18n_map or new_lang not in i18n_map:
            continue
        new_lbl, new_hl, new_sub, new_loupe = i18n_map[new_lang]
        all_lbls = {v[0] for v in i18n_map.values()}
        all_hls = {v[1] for v in i18n_map.values()}
        all_subs = {v[2] for v in i18n_map.values()}
        all_loupes = {v[3] for v in i18n_map.values()}

        if sl.label_above in all_lbls:
            sl.label_above = new_lbl
        if sl.headline in all_hls:
            sl.headline = new_hl
        if sl.subtitle in all_subs:
            sl.subtitle = new_sub
        if sl.loupe_label in all_loupes:
            sl.loupe_label = new_loupe

        cards_map = spec.get("cards_i18n", {})
        if cards_map and new_lang in cards_map:
            new_cards = cards_map[new_lang]
            for cidx, card in enumerate(sl.cards):
                if cidx >= len(new_cards):
                    break
                all_t = {v[cidx][0] for v in cards_map.values() if cidx < len(v)}
                all_s = {v[cidx][1] for v in cards_map.values() if cidx < len(v)}
                all_r = {v[cidx][2] for v in cards_map.values() if cidx < len(v)}
                if card.title in all_t:
                    card.title = new_cards[cidx][0]
                if card.subtitle in all_s:
                    card.subtitle = new_cards[cidx][1]
                if card.stat_right in all_r:
                    card.stat_right = new_cards[cidx][2]


def create_default_wrapped_deck(global_kicker: str = "2026 Wrapped") -> List[WrappedSlide]:
    return [
        create_slide_from_preset("cover", global_kicker),
        create_slide_from_preset("total_exposure", global_kicker),
        create_slide_from_preset("before_after", global_kicker),
        create_slide_from_preset("most_liked", global_kicker),
    ]
