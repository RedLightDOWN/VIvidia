# DLSS, DLSS Frame Generation & NVIDIA Streamline

VIvidia integrates **NVIDIA Streamline** (`sl.interposer.dll`, `sl.dlss.dll`, `sl.dlss_g.dll`, `sl.reflex.dll`) to provide **DLSS Super Resolution**, **DLSS Frame Generation (2x FG)**, **Multi-Frame Generation (MFG)**, and **NVIDIA Reflex** on compatible GeForce RTX GPUs.

## Quick Setup

Vendor SDK binaries are never stored in this repository. Fetch them directly from NVIDIA's official releases into your runtime directory:

```powershell
.\scripts\get-nvidia-sdks.ps1
```

Or configure them visually through the 720p GUI launcher (`VIvidia-Launcher.exe` / `VIvidia-Launcher.cmd`), which offers one-click presets (e.g. `1440p + DLSS Balanced + 2x FG + 60 FPS cap + RT On`).

## Environment Variables

| Variable | Values | Notes |
|---|---|---|
| `VICTORY_DLSS` | `auto`, `0`, `1`, `quality`, `balanced`, `performance`, `ultra-performance`, `dlaa` | Enables DLSS Super Resolution and selects the quality preset (`balanced` renders `1488x832 -> 2560x1440` at 1440p). |
| `VICTORY_DLSS_FG` | `0`, `1`, `2`, `3`, `4` | Enables DLSS Frame Generation (`2` = 2x FG on RTX 40/50 series; `3`/`4` = MFG on supported RTX 50 series). |
| `VICTORY_SL_DIR` / `VICTORY_DLSS_DIR` | Directory path | Optional override for locating Streamline / NGX DLLs outside the executable folder. |
| `VICTORY_REFLEX` | `auto`, `0`, `1`, `boost` | Controls NVIDIA Reflex low-latency pacing (automatically paired with DLSS Frame Generation). |

## How It Works

1. **Super Resolution (`crates/victory-gpu/src/dlss.rs`)**:
   - Interposes compatible upscaler dispatches, extracts color, depth, motion vectors, exposure, and jitter parameters, and evaluates DLSS on the host graphics command list.
   - Restores host D3D12 command list state afterward (`State::after_foreign`) so subsequent translated draws bind cleanly.
2. **Frame Generation (`crates/victory-gpu/src/slfg.rs`, `dlssfg.rs`)**:
   - Wraps swapchain creation and presentation through Streamline (`sl.dlss_g.dll`), tagging HUD-less color, depth, and motion vectors per frame.
   - Hardware-accelerated GPU Scheduling (HAGS) must be enabled in Windows for DLSS Frame Generation.
3. **Verification**:
   - Run `target\release\victory.exe upscaler-check` to inspect discovered Streamline/DLSS/FSR DLLs and adapter capability.
   - In-game, press `F1`/`F10` to adjust upscaler/FG settings live or `F9` to toggle the performance overlay.

## AMD FSR 3 Alternative

On non-RTX GPUs (or when preferred), fetch AMD FidelityFX binaries via `.\scripts\get-amd-fsr.ps1` and select FSR in the launcher or `F1` menu.
