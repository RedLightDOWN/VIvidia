# In-App Graphics Controls & Launcher Presets

VIvidia provides two coordinated ways to configure graphics and performance settings without hand-editing environment variables:

## 1. Standalone 720p Bilingual Launcher (`scripts/vividia_launcher.py`)

Packaged as `VIvidia-Launcher.exe` (`1280x720`, Chinese / English):
- **Quick Presets**:
  - **Balanced (Recommended)**: `1440p · DLSS Balanced · 2x FG · 60 FPS cap · RT On`
  - **Quality**: Higher internal render scale with RT On
  - **High FPS**: Performance-tuned upscaling and frame pacing
  - **4K Mode**: `2160p` output with DLSS + FG
  - **Low VRAM**: Reduced memory footprint for 12–16 GB GPUs
- **Display & Scaling**: 1:1 pixel-exact borderless toggle (`2560x1440` native without OS DPI stretching).
- **Tools**: Built-in log viewer, wallpaper switcher, and mandatory clean-room/legal disclaimer confirmation on first run.

## 2. In-App Overlay & Live Menu (`F1` / `F10` / `F9`)

- **`F1` / `F10`**: Opens the in-app settings menu to toggle Ray Tracing (`VICTORY_RT`), DLSS / FSR quality, Frame Generation, FPS cap, and controller/prompt options.
- **`F9`**: Toggles the lightweight real-time performance overlay (FPS, frame time, GPU busy %, draws/frame).
- **`Alt+Enter`**: Toggles borderless / fullscreen display mode (persisted cleanly across sessions).

## 3. Design Principles

- **Zero Visual Degradation by Default**: Performance tuning prioritizes eliminating CPU/driver bottlenecks (`draw.rs`, `host.rs`, `LATE_MOST`, async staging) rather than silently disabling Ray Tracing or degrading native visual fidelity.
- **Persistent User Settings**: Preferences are stored under `VICTORY_DATA_DIR` outside the repository and are never bundled into exported/shared configs.
