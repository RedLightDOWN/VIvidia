# VIvidia

**VIvidia** is an experimental, clean-room Windows x86-64 user-mode compatibility runtime, D3D12.X translation layer, and RDNA2/GFX10-to-DXIL Shader Model 6.6+ recompiler targeting **Xbox Series (Scarlett)** PE32+ executables on **Direct3D 12** GPUs (with primary Wave32 & DXR tuning for **NVIDIA GeForce RTX** hardware).

> [!IMPORTANT]
> **Clean-Room & Copyright Notice**
> This repository contains **zero** copyrighted executables, proprietary game assets, encryption keys, third-party SDK redistributables, extracted shader dumps, or media. Users must supply their own legally obtained software outside the repository tree.
> Static verification (`cargo xtask policy` and `.githooks/pre-commit`) enforces strict file allowlists, size limits, and binary bans on every commit. See [docs/asset-policy.md](docs/asset-policy.md).

---

## Key Capabilities

1. **PE32+ Loader & CPU Emulation (`victory-pe`, `victory-loader`)**
   - Maps native x86-64 PE32+ executables and co-located libraries directly into the host process, resolves imports, and redirects console static TLS slot accesses.
   - Provides vectored exception handling for Zen 2-specific instructions (such as `clzero`) and structured crash diagnostics (`crashes.log`).
2. **High-Level Console Runtime & Input (`victory-hle`)**
   - Implements user-mode runtime stubs (`xgameruntime.dll`, virtualized saves/persistent storage under `VICTORY_DATA_DIR`, offline-only service interfaces, `DirectStorage` bridging, and pure-Rust audio/Opus decoding).
   - Enforces a strict `HostPolicy` controlling which host Windows DLLs are exposed to loaded images.
   - **SDL3 + PlayStation DualSense Integration**: Uses `SDL3.dll` as the primary gamepad backend with fallback to XInput + native HID. For DualSense / DualSense Edge controllers over USB and Bluetooth, adaptive triggers and lightbar effects are forwarded through SDL3's single HID output pipe (`SDL_SendGamepadEffect` 47-byte `DS5EffectsState_t` + `SDL_SetGamepadLED`), paired with WASAPI 4-channel voice-coil haptics (`channels 3 & 4`) and R2 vehicle notch / PS5 rumble curve hooks — avoiding dual-HID handle contention.
   - Optional upscaler interposition routing compatible dispatches through NVIDIA Streamline (DLSS Super Resolution / DLSS Frame Generation / Multi-Frame Generation) or AMD FSR 3.
3. **D3D12.X Translation & Discrete Memory Coherency (`victory-gpu`, `victory-simd`, `victory-formats`)**
   - **Asynchronous Submission & Relay Pipeline**: Submits command lists ahead (`late` mode) with a dedicated `victory-relay` landing thread, asynchronous list/allocator reset (`lander`), configurable in-flight cap (`LATE_MOST=384`, overridable via `VICTORY_LATE_MOST`), and lock-free allocator reset outside pool locks (`copy_list`, `small_list`).
   - **Low-Overhead Per-Draw Binding (`draw.rs`, `shadow.rs`, `v2_bind.rs`)**: Eliminates per-draw COM `GetGPUVirtualAddress()` calls via cached `Shadow::buffer_offset()`, borrows cached shadows via `Memo::find_ref()` without `Arc` refcount churn, expands thread-local `shadow::KEPT_ANSWERS` (`16` slots) to cache non-`fed` and in-class `bufobj` lookups lock-free, and deduplicates root/OM/topology state (`VICTORY_V2_BIND_DEDUP=1`).
   - **Graphics-Queue Copies, Early Prepared Groups & Direct Upload (`host.rs`, `sendprep.rs`, `heapfeed/direct.rs`)**: Runs host-initiated copies on the graphics queue by default (`VICTORY_COPIES_ON_GRAPHICS=1`, eliminating cross-queue waits), submits early ready command groups ahead of the final call group (`VICTORY_SEND_AS_PREPARED=1`), uses 4 KiB `heapfeed::direct` stripes (`VICTORY_HEAP_DIRECT`) + `VICTORY_OBJECT_DIRECT=1` for 91%–97% in-place buffer writes, and supports PGO Release builds (`victory-hle/pgo-flush`).
   - **Hardware DXR Ray Tracing + Non-RT Irradiance Fallback**: Supports hardware DXR 1.1 acceleration structures and inline ray queries (`rt.rs`, `bvh.rs`, `shaders/replace/`); when `VICTORY_RT=0`, falls back to `ambient.rs` screen-space irradiance & emissive lighting (`Role::LightMixer`, `Role::LightMixEmitters`, `Role::Miss`, `Role::Radiance`, `Role::Air`) so indoor scenes and emissive displays remain properly lit.
4. **RDNA2 / GFX10-to-DXIL Recompiler (`victory-shader`, `victory-pipeline`)**
   - Lifts console shader binaries into SSA IR, structurizes control flow, resolves descriptor/buffer lineage, and lowers `Wave64` programs to `Wave32` Shader Model 6.6 DXIL.
   - Caches translated shaders and PSO metadata content-addressed in `VICTORY_CACHE_DIR` with offline pre-warming (`victory translate`, `victory shaders`, `victory warm`, `victory preload`).
5. **Bilingual Single-File GUI Launcher (`scripts/vividia_launcher.py`)**
   - 720p (`1280x720`) bilingual (Chinese / English) desktop launcher with mandatory disclaimer acceptance, quick graphics presets, 1:1 borderless scaling toggle, wallpaper switcher, and log viewer; packages into a standalone `VIvidia-Launcher.exe`.

---

## Workspace Crates

| Crate | Purpose |
|---|---|
| `apps/victory` | CLI front end (`inspect`, `census`, `lib-exports`, `shader-info`, `translate`, `shaders`, `warm`, `preload`, `play`, `run`, `config`, `upscaler-check`, `replay`) |
| `crates/victory-core` | Configuration loader, logging, path safety guards |
| `crates/victory-pe` | Read-only PE32+ parser and import-library analyzer |
| `crates/victory-loader` | Image mapper, import binder, TLS redirection, crash handler, PS5 hooks |
| `crates/victory-hle` | Console API HLE, virtual filesystem, SDL3/HID/XInput input, DualSense triggers & haptics, audio, upscaler interposition |
| `crates/victory-gpu` | D3D12.X bridge, coherency engine, descriptor management, DXR/ambient lighting, frame replay (`diagnostics`) |
| `crates/victory-shader` | GFX10/RDNA2 decoder, SSA structurizer, Wave64→Wave32 DXIL codegen |
| `crates/victory-simd` | Runtime CPU feature dispatch & AVX2/scalar memory diff kernels |
| `crates/victory-formats` | RDNA2 surface tiling/detiling, BCPack decompression, audio format helpers |
| `crates/victory-pipeline` | Asset conversion traits and content-addressed disk cache |
| `crates/victory-game` | Optional container decoders and PlayStation button prompt redrawing |
| `xtask` | Static repository asset-policy verifier (`cargo xtask policy`) and pre-commit installer |
| `tests/fixtures/hle-probe` | Self-contained synthetic PE fixture for loader and HLE tests |

---

## Project Status (2026-12-17)

| Area | Status | Notes |
|---|---|---|
| **PE Boot, HLE & Audio** | Operational | Console PE32+ binaries and `hle-probe` fixtures load, bind imports, run virtualized saves/storage, and decode audio cleanly. |
| **Shader Compiler (Wave32)** | Operational | Vertex, pixel, mesh, and compute shaders lower to SM 6.6 DXIL with disk caching and `shaders/replace/` overrides. |
| **Hardware DXR & Non-RT Fallback** | Operational | Hardware DXR 1.1 ray tracing runs by default; `VICTORY_RT=0` activates `ambient.rs` indoor/emissive irradiance fallback. |
| **Performance (i9-13900K + RTX 4090, Win11, PGO Release)** | Operational | 75s `W+A` circling: **`41.29–41.68` avg native fps** (median `40.90–42.00`, max `49.80`), heavy `6.5k–7.9k draws` **`40.37–40.59 fps`** (`75.5%–77.9%` GPU busy, `preparing 1.85–1.90 ms`, copy-queue wait `0.000 ms`, `HITCHES: 0`). See [docs/findings.md](docs/findings.md) for full test environment & benchmark tables. |
| **DualSense Adaptive Triggers & Haptics** | Operational | Single-pipe SDL3 `SDL_SendGamepadEffect` + `SDL_SetGamepadLED` + 4-channel WASAPI haptics; stable over USB and Bluetooth. |
| **Automated Verification** | Passing | `cargo xtask policy` (`678 files ok`), `victory-gpu` (`553 passed; 0 failed`), `victory-hle` (`318 passed; 0 failed`), `cargo clippy --workspace --all-targets -- -D warnings`. |

---

## Requirements & Build

- **OS:** Windows 10/11 x64 (Linux/Proton cross-compile notes in [docs/linux-proton.md](docs/linux-proton.md))
- **CPU:** x86-64 with AVX2 support (`VICTORY_SKIP_CPU_CHECK=1` only for software emulation)
- **GPU:** Direct3D 12 GPU with Shader Model 6.6+ (DXR 1.1 recommended for ray tracing; Mesh Shaders for mesh pipelines)
- **Memory:** Sufficient Windows commit / pagefile headroom (see [docs/windows-memory.md](docs/windows-memory.md))
- **Toolchain:** Rust toolchain pinned in `rust-toolchain.toml`, MSVC C++ Build Tools

```powershell
# 1. Install the pre-commit asset-policy hook
cargo xtask install-hooks

# 2. Verify repository policy and run unit tests (no external game files required)
cargo xtask policy
cargo test -p victory-gpu --lib -- --test-threads=1
cargo test -p victory-hle --lib
cargo test -p victory --bin victory

# 3. Copy and configure paths OUTSIDE the repository
copy victory.example.toml victory.toml

# 4. Build release (or diagnostics build with capture/replay support)
cargo build --release -p victory
cargo build --profile diag -p victory --features diagnostics
```

---

## Usage

### GUI Launcher (Recommended)
Run `VIvidia-Launcher.cmd` (or the packaged `target\release\VIvidia-Launcher.exe`), accept the disclaimer, pick a preset, and launch. In-app hotkeys: `F1`/`F10` menu, `F9` performance overlay, `Alt+Enter` fullscreen toggle.

### CLI
```powershell
# Inspect PE headers and imports
target\release\victory.exe inspect D:\path\to\title.exe --imports

# Pre-translate shaders into VICTORY_CACHE_DIR
target\release\victory.exe shaders D:\path\to\title\

# Launch directly
target\release\victory.exe play --exe D:\path\to\title.exe
```

Optional third-party SDKs (NVIDIA Streamline / DLSS, AMD FSR 3, DirectX Agility SDK) are never bundled in this repository and are fetched directly from official vendor releases when requested (`scripts/get-nvidia-sdks.ps1`, `scripts/get-amd-fsr.ps1`, `scripts/get-d3d12.ps1`).

---

## Key Environment Variables

| Variable | Default | Description |
|---|---|---|
| `VICTORY_RT` | `1` | Enable hardware DXR ray tracing (`0` switches to `ambient.rs` non-RT irradiance/emissive fallback) |
| `VICTORY_DLSS` / `VICTORY_DLSS_FG` | `auto` / `0` | NVIDIA Streamline DLSS Super Resolution and Frame Generation (see [docs/dlss.md](docs/dlss.md)) |
| `VICTORY_LATE_MOST` | `384` | Max in-flight host command lists (`64..=1024`) before `relay_wait(WHY_MOST)` |
| `VICTORY_PREPARE_BREAKDOWN` | `0` | Always print per-phase `Host::submit` and `gpu wait` breakdown (auto-prints when `preparing >= 8.5 ms` or `gpu >= 1.5 ms`) |
| `VICTORY_DS_TRIGGERS` | `auto` | DualSense adaptive triggers (`0` off, `1` force on, `2` test, `3` preset demo) |
| `VICTORY_DS_HAPTICS` | `auto` | DualSense 4-channel WASAPI voice-coil haptics (`0` disables) |
| `VICTORY_DS_LIGHTBAR` | unset | Override DualSense/DualShock 4 lightbar (`#RRGGBB`, `red`, `amber`, `magenta`, `white`, `blue`, `off`) |
| `VICTORY_PROMPTS` | `auto` | Button prompt icon style (`auto`, `xbox`, `playstation`, `mnk`) |
| `VICTORY_COPY_TOP` | `1` | Prioritize copy-queue uploads ahead of submission work |

---

## Documentation Index

- [docs/architecture.md](docs/architecture.md) — System architecture & execution pipeline
- [docs/asset-policy.md](docs/asset-policy.md) — Clean-room repository asset policy
- [docs/dlss.md](docs/dlss.md) — NVIDIA DLSS / Frame Generation / Streamline integration
- [docs/fork-ray-tracing.md](docs/fork-ray-tracing.md) — Hardware DXR ray tracing & `ambient.rs` fallback design
- [docs/windows-memory.md](docs/windows-memory.md) — Windows commit limit & pagefile troubleshooting
- [docs/linux-proton.md](docs/linux-proton.md) — Experimental Linux / Proton notes
- [docs/replay.md](docs/replay.md) — Diagnostics frame capture & replay guide
- [docs/native-graphics-proposal.md](docs/native-graphics-proposal.md) — In-app graphics controls design
- [docs/bug-journal.md](docs/bug-journal.md) — Engineering bug & root-cause journal
- [docs/findings.md](docs/findings.md) — Hardware, test environment & performance benchmark findings
- [shaders/replace/README.md](shaders/replace/README.md) — Replacement HLSL shader authoring guide
