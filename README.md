<p align="center">
  <img src="assets/icon.png" alt="AstroSlice Logo" width="72" />
</p>

<h1 align="center">AstroSlice</h1>

<p align="center">
  A lightweight cross-platform desktop tool (Windows &amp; macOS Apple Silicon) for creating <strong>diagonal strip collages</strong>, seamless <strong>deep-sky nebula mosaics</strong>, <strong>Instagram carousel splits</strong>, and <strong>high-resolution watermarking</strong> — built with Python, PySide6 (Qt6), and Pillow.
</p>

<p align="center">
  <img src="assets/showcase.jpg" alt="AstroSlice Astrophotography Diagonal Collage Showcase" width="100%" />
</p>

---

## Features

- **Uniform Diagonal Strip Grid + Instagram Carousel Split** — Divide any aspect ratio (`Landscape` / `Portrait`, standard ratios, or social media frames like `FB Cover`, `IG Feed`, `TikTok`, `YT Banner`) into `2–15` equal-width diagonal strips (`-45°` to `+45°`). Split wide collages seamlessly into `2–10` Instagram carousel slides (`Match IG 4:5 × N` / `1:1 × N`).
- **Seamless Nebula Mosaic (Lasso + Feather + Auto-Layout)** — Import deep-sky photos, freehand **Lasso** or **Oval** crop each object, auto-pack with **Target Utilization (%)** & **Spacing**, preview dimmed-photo Voronoi mask expansion, or paint custom expansion areas directly on the canvas with **Draw Expand Lasso** (`Screen` / `Lighten` / `Normal` blend modes + optional catalog labels).
- **Single Image & Crop Mode** — Crop single photos with aspect-ratio locks (`Free`, `1:1`, `4:5`, `3:4`, `16:9`) and rule-of-thirds guides.
- **Fast Watermark & Auto-Saved Session** — Supports transparent PNG logos and system-font text with Opacity, Scale, Padding, 9-point anchor grid, free canvas dragging, presets in `config.json`, and automatic Mosaic session restore.
- **Full-Resolution Export** — Renders directly from original source files at **Original**, **2K**, **4K**, **8K**, or custom `W×H` in lossless **PNG** or **JPG (80%–100%)**.
- **Color-Neutral Dark UI & Multi-Language** — Neutral `#121212` / `#1e1e1e` workspace with instant **English / 中文 / Tiếng Việt** switching and automatic GitHub Release update alerts.

---

## Download

Go to [**Releases**](https://github.com/vousmentendez/Astro-slice/releases/latest):

### Windows (64-bit)
1. Download **`AstroSlice-Windows.zip`**.
2. Extract and double-click **`AstroSlice.exe`** — no Python installation required.

### macOS (Apple Silicon M1 / M2 / M3 / M4)
1. Download **`AstroSlice-macOS-AppleSilicon.zip`** and extract **`AstroSlice.app`**.
2. Because the app is open-source and unsigned, on first launch open **Terminal** and run:
   ```bash
   xattr -cr /path/to/AstroSlice.app
   ```
   Then double-click **`AstroSlice.app`** to launch normally.

---

## Run from Source

Requires **Python 3.10+**.

```bash
git clone https://github.com/vousmentendez/Astro-slice.git
cd Astro-slice
```

- **Windows:** Double-click **`run.bat`** (or **`build_exe.bat`** to build your own `.exe`).
- **macOS:** Run `chmod +x run_mac.command && ./run_mac.command`.

---

## Quick Tips

| Action | Shortcut / Gesture |
| --- | --- |
| Add photos | Drag & drop from Explorer / Finder directly onto the canvas |
| Pan / Zoom inside a strip | Drag image / Mouse wheel |
| Zoom canvas viewport | `Ctrl` / `Cmd` + Mouse wheel |
| Edit Nebula Lasso mask | Double-click any nebula in Mosaic mode |
| Reset any slider | Double-click its numeric value |
| Free-position watermark | Drag the watermark directly on the canvas |

---

## License

[MIT](LICENSE)
