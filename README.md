# VIvidia

**VIvidia** is an experimental Xbox Series (Scarlett) compatibility, recompilation/translation, and HLE emulation layer for running **GTA VI** (`game_scarlett_master.exe`, Xbox Series v1.0.2.1) on Windows PCs with NVIDIA GeForce RTX GPUs.

It translates console GFX10/RDNA2 shaders to Direct3D 12 DXIL (SM 6.6) with full Wave64 → Wave32 lowering, emulates Scarlett/WinRT/GameInput APIs (including DualSense/DualShock 4 USB & Bluetooth), and bridges console unified memory to discrete PC VRAM.

> **Note (Self-Reported Status):** All milestones, shader counts, and FPS figures below are self-reported from local testing on the hardware listed below, running **native rendering without DLSS or Frame Generation**.

---

## Project Milestones

| Milestone | Status | Notes |
| --- | --- | --- |
| **Exe runs** | ✅ Done | `game_scarlett_master.exe` (v1.0.2.1) boots with HLE kernel/memory/file/GameInput modules. |
| **First frame** | ✅ Done | **25,787 / 25,787** runnable shaders translate & validate on Wave32 RTX 4090 (0 runnable failures; 195 dead-code `Gs`-only and 3 empty containers skipped). |
| **Main menu** | ✅ Done | Menu renders and responds to DualSense/DS4/XInput/keyboard input. |
| **In the world** | ✅ Done | Opening cutscenes, street gameplay, ocean/boat physics, and RT (`VICTORY_BVH_BUILDER=1`) run in-world. |
| **Playable (30 FPS)** | 🔧 In Progress | 29–34 FPS in 800–2,000 draw scenes; 14–27 FPS in heavy 3,500–7,900 draw scenes and RT mode. Currently optimizing CPU submission/memory-copy overhead to hit stable 30 FPS everywhere. |

---

## Test Hardware & Observed Performance (Self-Reported)

- **GPU:** NVIDIA GeForce RTX 4090 (24 GB VRAM, Wave32, SM 6.8, driver `32.0.16.1714`)
- **CPU:** Intel Core i9-13900K (24C / 32T)
- **RAM / OS:** 64 GB DDR5, Windows 11
- **Profile:** Series S (`1280x720` internal), **native rendering (no DLSS / no FrameGen)**, `VICTORY_HOST_WAVE=32`, `VICTORY_COPY_BESIDE=1`, `VICTORY_STORE_BESIDE=1`

| Scenario (Release Build) | Draws / Frame | Median Frame Time | Approx. FPS |
| --- | --- | --- | --- |
| Opening cutscene (title-locked) | 8–10 | 33.3 ms | 30.0 FPS |
| World — light/medium (boat / street) | 800–1,500 | 28.9–30.0 ms | 33.3–34.6 FPS |
| World — medium | 1,500–2,500 | 33.2–35.5 ms | 28.2–30.1 FPS |
| World — dense street | 2,500–3,500 | 37.3–38.5 ms | 26.0–26.8 FPS |
| World — heavy | 3,500–7,900 | 42.8–44.9+ ms | 14–23 FPS |

- **GPU vs CPU Bottleneck:** On RTX 4090, the GPU is ~55–71% busy (`0.0 ms` GPU wait, sitting idle 10–20 ms behind the CPU). The bottleneck is the single-threaded CPU submission preparation (`preparing` 35–45 ms/frame: `copy_mapped` ~70–100 MB/frame, readback/landing ~21–22 MB/frame, and texture refreshes).

---

## Shader & Wave64 Translation Status

Tested with `victory.exe shaders` (`VICTORY_HOST_WAVE=32`, `VICTORY_EARLY_DEPTH=1`):

- **25,787** shaders translated and cached (`0` compute/vertex/pixel/mesh failures).
- **All 22 Wave64 LDS-barrier compute shaders** lowered to Wave32 (`split_lds_kernel` + `SLOT_GROUP_SCRATCH` UAV `u250` for the two 32 KiB full-LDS `vfx_triangleClip` shaders).
- **All 5 dynamic-offset `shadowmask:CS_TraceShadowRays_Half` shaders** translated & PSO-validated (`SLOT_VIEW_ADDRESSES` SRV `t251` + Wave32 `MASK_ELSEWHERE` fix).
- **198** skipped containers are non-runnable (`195` dead-code `Gs`-only containers never bound by any pipeline, `3` empty containers).

---

## Known Issues

1. **Heavy-scene CPU bottleneck (< 30 FPS):** Scenes above ~2,500 draws/frame exceed 33.3 ms due to CPU-side `copy_mapped` (70–100 MB/frame), shader readback/landing (21–22 MB/frame), and `GetWriteWatch` scanning.
2. **Ray Tracing (`VICTORY_BVH_BUILDER=1`):** Functional, but adds CPU memory-copy/landing overhead; still being benchmarked and optimized for 30 FPS on RTX 4090.
3. **No game assets included:** This repository contains **zero** proprietary game files, dumps, or third-party SDK binaries (`cargo xtask policy` enforced).

---

## Quick Start (Build from Source)

1. Install Rust (`1.98+`), Windows 11 (or Windows 10 with D3D12 Agility SDK), and NVIDIA GeForce RTX drivers.
2. Clone this repository and build:
   ```powershell
   cargo build --release
   ```
3. Point `VICTORY_GAME_DIR` (or pass `--execute`) to your own legal Xbox Series v1.0.2.1 dump of `game_scarlett_master.exe` (keep game files outside this repository).
4. Optional: `victory.exe shaders <GAME_DIR>` pre-translates all 25,787 shaders into `%LOCALAPPDATA%\VIctory\cache-pareto`.

---

## Honest Credits & Upstream Acknowledgements

**VIvidia** builds directly upon and gratefully acknowledges the open-source research and engineering of the VIctory ecosystem, including:

- **[trustno1-coder/VIctory-NVIDIA](https://github.com/trustno1-coder/VIctory-NVIDIA)** — primary upstream base for NVIDIA Wave32 lowering, `beside` guard/copy optimizations, Streamline integration, DualSense/DS4 HLE, and memory-packing improvements.
- **fxceless/victory-fork**, **Marvisak/VIctory**, **DexNom/VIctory**, **Belobug/VIctory-Belobug-AMD**, and **FQY55kai/ZJOU-VICTORY** — foundational shader translator, GPU memory/write-watch, BVH builder, and HLE contributions documented in [docs/findings.md](docs/findings.md).
