<p align="center">
  <img src="assets/icon.png" alt="AstroSlice Logo" width="72" />
</p>

<h1 align="center">AstroSlice</h1>

<p align="center">
  A lightweight Windows desktop tool for creating <strong>diagonal strip collages</strong>, quick <strong>cropping</strong>, and <strong>high-resolution watermarking</strong> — built with Python, PySide6 (Qt6), and Pillow.
</p>

<p align="center">
  <img src="assets/showcase.jpg" alt="AstroSlice Astrophotography Diagonal Collage Showcase" width="100%" />
</p>

---

## Features

- **Uniform Diagonal Strip Grid** — Divide any aspect ratio (`16:9`, `21:9`, `3:1`, `4:5`, `1:1`, or custom `W×H`) into `2–15` equal-width diagonal strips (`-45°` to `+45°`) with customizable divider thickness and color.
- **Direct Strip Editing** — Drag & drop `JPG`/`JPEG`/`PNG` straight from Windows Explorer into any strip, then pan, zoom (mouse wheel), rotate (`-180°` to `+180°`), and reorder strips independently.
- **Single Image & Crop Mode** — Switch modes instantly to crop single photos with aspect-ratio locks (`Free`, `1:1`, `4:5`, `3:4`, `16:9`) and rule-of-thirds guides.
- **Fast Watermark & Presets** — Supports transparent PNG logos and system-font text with Opacity, Scale, Padding, 9-point anchor grid, free canvas dragging, and auto-saved presets in `config.json`.
- **Full-Resolution Export** — Renders directly from original source files at **Original**, **2K**, **4K**, **8K**, or custom `W×H` in lossless **PNG** or **JPG (80%–100%)**.
- **Color-Neutral Dark UI & Multi-Language** — Neutral `#121212` / `#1e1e1e` workspace with instant **English / 中文 / Tiếng Việt** switching and built-in GitHub Release update alerts.

---

## Download (Windows)

1. Go to [**Releases**](https://github.com/vousmentendez/Astro-slice/releases/latest) and download `AstroSlice-Windows.zip`.
2. Extract the archive and double-click **`AstroSlice.exe`** — no Python installation required.

---

## Run from Source

Requires **Python 3.10+**.

```bash
git clone https://github.com/vousmentendez/Astro-slice.git
cd Astro-slice
```

- Double-click **`run.bat`** (auto-creates `.venv`, installs `PySide6` & `Pillow`, and launches the app).
- To build your own standalone `.exe` package, double-click **`build_exe.bat`**.

---

## Quick Tips

| Action | Shortcut / Gesture |
| --- | --- |
| Add photo to a strip | Drag & drop from Windows Explorer directly onto the strip |
| Pan / Zoom inside a strip | Drag image / Mouse wheel |
| Zoom canvas viewport | `Ctrl` + Mouse wheel |
| Reset any slider | Double-click its numeric value |
| Free-position watermark | Drag the watermark directly on the canvas |

---

## License

[MIT](LICENSE)
