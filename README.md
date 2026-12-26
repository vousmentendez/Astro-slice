<p align="center">
  <img src="assets/icon.png" alt="AstroSlice Logo" width="72" />
</p>

<h1 align="center">AstroSlice</h1>

<p align="center">
  A lightweight cross-platform desktop studio (Windows &amp; macOS Apple Silicon) for astrophotography — featuring <strong>4 core layouts</strong> (Diagonal Slice, Nebula Mosaic, Year-End Summary 01–12, and Classic/Bento Grid), <strong>Blurred-Photo Backdrops</strong>, <strong>Instagram Carousel Splits</strong>, <strong>16-bit TIFF</strong> support, and <strong>razor-sharp high-res watermarking</strong>.
</p>

<p align="center">
  <img src="assets/showcase.jpg" alt="AstroSlice Diagonal Strip Collage Showcase" width="100%" />
</p>

<p align="center">
  <img src="assets/showcase_summary.jpg" alt="AstroSlice Year-End Summary 01-12 Showcase" width="100%" />
</p>

<p align="center">
  <img src="assets/showcase_mosaic.jpg" alt="AstroSlice Seamless Nebula Mosaic Showcase" width="100%" />
</p>

---

## Features

- **4 Core Astrophotography Layouts**
  1. **Diagonal Slice Grid** — Divide any aspect ratio into `2–15` equal-width diagonal strips (`-45°` to `+45°`) with real-time edge-touch blue glow & unfilled frame alerts.
  2. **Seamless Nebula Mosaic** — Freehand **Lasso** / **Oval** crop each deep-sky object, auto-pack with **Target Utilization (%)**, **Spacing**, selectable **★ Hero** centerpiece, dimmed-photo Voronoi expansion preview, and direct **Draw Expand Lasso** (`Screen` / `Lighten` / `Normal` blends + catalog labels).
  3. **Year-End Summary (`01–12`)** — Iconic bold typographic numbered collage (`6 / 9 / 12` slots, `2 / 3 / 4` columns, Left/Right number flip, slot reordering, and edge-fill detection).
  4. **Classic / Bento Grid** — Old-school equal grids (`1×1` to `5×5`) or dynamic **Bento** highlight tiles (`3–12` tiles) with one-click **Shuffle**, adjustable gaps, outer padding, and corner radius.
- **Solid Color & Blurred-Photo Backdrops** — Every layout supports both solid colors and smooth ambient blurred-photo backdrops with adjustable **Blur Strength** and **Darken / Dim** controls.
- **Instagram Carousel Split on All 4 Layouts** — Split any wide collage cleanly into `2–10` Instagram slides with one-click `Match IG 4:5 × N` / `1:1 × N` canvas ratios and live slide preview guides.
- **Sharp Watermark & Auto-Saved Session** — Supports **Lanczos-resampled PNG logos** and system-font text with Opacity, Scale, Padding, 9-point anchors, free canvas dragging, saved presets (`config.json`), and automatic Mosaic session restore.
- **Full-Resolution Export + 16-bit TIFF Support** — Opens JPG, PNG, and 8/16/32-bit **TIFF** files and renders directly from originals at **2K**, **4K**, **8K**, or custom `W×H` in lossless **PNG** or **JPG (80%–100%)**.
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
