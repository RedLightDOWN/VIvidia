# VIvidia

**VIvidia** is an experimental, clean-room Windows x86-64 user-mode compatibility runtime, D3D12.X translation layer, and RDNA2/GFX10-to-DXIL Shader Model 6.6+ recompiler targeting **Xbox Series (Scarlett)** PE32+ executables on **Direct3D 12** GPUs (with primary Wave32 & DXR 1.1 tuning for **NVIDIA GeForce RTX** hardware).

> [!IMPORTANT]
> **Clean-Room & Copyright Notice**
> This repository contains **zero** copyrighted executables, proprietary game assets, encryption keys, third-party SDK redistributables, extracted shader dumps, or media. Users must supply their own legally obtained software outside the repository tree.
> Static verification (`cargo xtask policy` and `.githooks/pre-commit`) enforces strict file allowlists, size limits, and binary bans on every commit. See [docs/asset-policy.md](docs/asset-policy.md).

---

## Where It Stands (2026-12-17)

### Test Environment

- **OS:** `Microsoft Windows 11 Pro 10.0.26300 (Build 26300)`
- **CPU:** `13th Gen Intel(R) Core(TM) i9-13900K` (24 cores / 32 threads, hybrid P/E-core)
- **GPU:** `NVIDIA GeForce RTX 4090` (24 GB VRAM, driver `32.0.16.1714`)
- **System Memory:** `64 GB` (`63.69 GiB` usable)
- **Toolchain & Build:** `rustc 1.98.1 (48a229cea 2026-09-01)` (`x86_64-pc-windows-msvc`), Release + LTO + 13.5-minute real-world PGO (`585.57B` execution counts, `0` `victory-gpu` hash mismatches)

### Measured Performance & Telemetry

All `2026-12-17` benchmarks below were recorded on the test machine with `VICTORY_RT=1`, `VICTORY_OBJECT_DIRECT=1`, `VICTORY_COPIES_ON_GRAPHICS=1`, `VICTORY_SEND_AS_PREPARED=1`, `VICTORY_V2_BIND_DEDUP=1`, and `VICTORY_HEAP_DIRECT=1` (native render FPS, before optional Frame Generation):

| Scenario / Run | World Avg FPS (`draws>=2000`) | Median FPS (`p10 / p90 / Max`) | Heavy Bucket (`6500–7999 draws`) | GPU Busy | `preparing` | Key Telemetry |
|---|---|---|---|---|---|---|
| **75s `W+A` Circling Baseline (`1eaab55`, 75s PGO)** | `39.25` | `40.40` | `38.82 @ 7216 draws` | `73.9%` | `1.96 ms` | `VICTORY_SEND_AS_PREPARED=1` (`=0` dropped to `37.48 avg`) |
| **75s `W+A` Circling (`5a19f48`, `+KEPT_ANSWERS`, Run 1)** | **`41.29`** (`+2.04`) | **`42.00`** (`40.00 / 45.60 / 49.80`) | **`40.37 @ 7457 draws`** | `73.9%` (`75.5%` heavy) | **`1.85 ms`** | `0` errors; `objdirect 96.6%–97.7%`; `order_violations=0` |
| **75s `W+A` Circling (`5a19f48`, `+KEPT_ANSWERS`, Run 2)** | **`41.68`** (`+2.43`) | `40.90` (`40.10 / 49.30 / 49.30`) | **`40.59 @ 7251 draws`** | **`76.4%`** (`77.9%` heavy) | `1.87 ms` | `times between presents` median `22.0–23.1 ms` (shortest `17.1 ms`) |
| **75s `W+A` Circling (`5a19f48` + 10m City PGO)** | `36.21` *(new save area; steady tail `40.8–41.4`)* | `36.70` (`30.80 / 44.80 / 44.80`) | `36.65 @ 6829 draws` (`8000+`: `37.60 @ 8082`) | `69.5%` (`76.5%` in `6.5k–7.9k`) | `2.13 ms` | `sendprep` gained **`1.75–1.79 ms/frame`** (`10.50–10.63` early groups/frame) |
| **13.5m Real City Driving (`pgo-flush` instrumented)** | — | — | — | — | `~2.0 ms` *(instrumented)* | `HITCHES: 0`; `SUBMIT_THREAD` `at present 0.000 ms`; `objdirect 94.2%–96.6%`; `heap_direct 81.0%–83.0%` |

See [docs/findings.md](docs/findings.md) for the full optimization history (including rejected experiments and historical `RX 7900 XTX` / `2026-12-09` `2x FG` runs).

### Known Limits

- **CPU-Bound Recording Bubble in Heavy Scenes**: At `~7,250 draws/frame`, GPU busy is `76.4%–77.9%` (`~17.7 ms` GPU work vs `~22.7 ms` median CPU frame time), leaving a `~5 ms` CPU-side bubble driven by per-draw recording (`draw.rs` / `descriptor.rs`), emulated audio DSP (`XDspSubmitCommand`), and translated title execution. In `10,000+` draw city scenes, lowering shadow distance, traffic/pedestrian density, or RT detail in-game reduces draw count directly.
- **High-Streaming `VICTORY_HEAP_DIRECT` Fallbacks**: During heavy city driving (`23.4–24.2 MB/frame` fed heap traffic), `81.0%–83.0%` writes land in place while `17%–19%` fall back to queued copies due to D3D12 `CopyPending` / `InFlight` stripe hazards.

---

## What You Need

- **OS:** Windows 10/11 x64 (experimental Linux/Proton cross-compile notes in [docs/linux-proton.md](docs/linux-proton.md))
- **CPU:** x86-64 with AVX2 support (`VICTORY_SKIP_CPU_CHECK=1` only for software emulation)
- **GPU:** Direct3D 12 GPU with Shader Model 6.6+ (DXR 1.1 and Mesh Shaders recommended; `GPUUploadHeapSupported` enables `VICTORY_HEAP_DIRECT`)
- **Memory:** 32 GB+ RAM (64 GB recommended) and sufficient Windows commit / pagefile headroom (see [docs/windows-memory.md](docs/windows-memory.md))
- **Toolchain:** Rust toolchain pinned in `rust-toolchain.toml` (`rustc 1.98.1`), Visual Studio Build Tools (MSVC + Windows SDK)
- **External User Files:** Your own legally obtained title files placed **outside** this repository, plus optional vendor SDKs fetched via `scripts/get-nvidia-sdks.ps1`, `scripts/get-amd-fsr.ps1`, and `scripts/get-d3d12.ps1`.

---

## Build & PGO

```powershell
# 1. Install the pre-commit asset-policy hook
cargo xtask install-hooks

# 2. Verify repository policy and run unit tests (no external game files required)
cargo xtask policy
cargo test -p victory-gpu --locked
cargo test -p victory-hle --locked
cargo clippy --workspace --all-targets -- -D warnings

# 3. Standard Release build (or diagnostics build with capture/replay support)
cargo build --release --locked -p victory --bin victory
cargo build --profile diag --locked -p victory --features diagnostics
```

### Profile-Guided Optimization (PGO) Workflow

`victory-hle` provides an opt-in `pgo-flush` feature that calls `__llvm_profile_write_file()` cleanly before `TerminateProcess` when the game window is closed:

```powershell
# 1. Build instrumented binary
$env:RUSTFLAGS = "-Cprofile-generate=C:\path\to\pgo-data"
cargo build --release --locked -p victory --bin victory --features victory-hle/pgo-flush

# 2. Play normally, then close the window cleanly (X or Alt+F4) to flush .profraw
# 3. Merge profiles with llvm-profdata and rebuild clean Release
llvm-profdata merge -o C:\path\to\pgo-data\merged.profdata C:\path\to\pgo-data\*.profraw
$env:RUSTFLAGS = "-Cprofile-use=C:\path\to\pgo-data\merged.profdata"
cargo build --release --locked -p victory --bin victory
```

---

## Setup & Usage

1. **Configure external paths (outside the repo):**
   ```powershell
   copy victory.example.toml victory.toml
   ```
2. **GUI Launcher (Recommended):**
   Run `VIvidia-Launcher.cmd` (or packaged `VIvidia-Launcher.exe`), accept the disclaimer, pick a preset, and launch. In-app hotkeys: `F1`/`F10` settings menu, `F9` performance overlay, `Alt+Enter` borderless/fullscreen toggle.
3. **CLI:**
   ```powershell
   # Inspect PE headers and imports
   target\release\victory.exe inspect D:\path\to\title.exe --imports

   # Pre-translate shaders into VICTORY_CACHE_DIR
   target\release\victory.exe shaders D:\path\to\title\

   # Launch directly
   target\release\victory.exe play --exe D:\path\to\title.exe
   ```

---

## Key Capabilities & Architecture

1. **PE32+ Loader & CPU Emulation (`victory-pe`, `victory-loader`)**
   - Maps native x86-64 PE32+ executables and co-located libraries directly into the host process, resolves imports, and redirects console static TLS slot accesses.
   - Provides vectored exception handling for Zen 2-specific instructions (`clzero`) and structured crash diagnostics (`crashes.log`).
2. **High-Level Console Runtime & Input (`victory-hle`)**
   - Implements user-mode runtime stubs (`xgameruntime.dll`, virtualized saves under `VICTORY_DATA_DIR`, offline service stubs, `DirectStorage` bridging, pure-Rust Opus/XMA audio decoding, `HostPolicy` DLL allowlist).
   - **SDL3 + PlayStation DualSense Integration**: Single-pipe `SDL_SendGamepadEffect` (47-byte `DS5EffectsState_t`) + `SDL_SetGamepadLED` over USB/Bluetooth, paired with 4-channel WASAPI voice-coil haptics (`channels 3 & 4`) and R2 vehicle notch / PS5 rumble curve hooks.
   - Optional upscaler interposition via NVIDIA Streamline (DLSS SR / FG / MFG) or AMD FSR 3.
3. **D3D12.X Translation & Discrete Memory Coherency (`victory-gpu`, `victory-simd`, `victory-formats`)**
   - **Asynchronous Submission & Relay Pipeline**: `late` mode submission with dedicated `victory-relay` landing and `lander` reset threads (`LATE_MOST=384`), `VICTORY_COPIES_ON_GRAPHICS=1` eliminating cross-queue copy waits (`0.000 ms`), and `VICTORY_SEND_AS_PREPARED=1` dispatching early ready command groups before the final call group lands.
   - **Low-Overhead Per-Draw Binding (`draw.rs`, `shadow.rs`, `v2_bind.rs`)**: Caches `Shadow::buffer_offset()`, borrows shadows via `Memo::find_ref()`, expands thread-local `shadow::KEPT_ANSWERS` (`16` slots) to cache non-`fed` and `in_class` `bufobj` lookups lock-free, and deduplicates root/OM/topology state (`VICTORY_V2_BIND_DEDUP=1`).
   - **Direct Upload Stripes & Texture Staging**: `4 KiB` `heapfeed::direct` stripes (`VICTORY_HEAP_DIRECT`), opt-in `VICTORY_OBJECT_DIRECT=1`, 4-worker texture staging (`victory-textures-0..3`), background mip creation (`mips.rs`), and throttled DXGI VRAM queries (`cardmem.rs`).
   - **Hardware DXR 1.1 + Non-RT Irradiance Fallback**: Supports inline ray queries and acceleration structures (`rt.rs`, `bvh.rs`, `shaders/replace/`); `VICTORY_RT=0` activates `ambient.rs` screen-space irradiance & emissive fallback.
4. **RDNA2 / GFX10-to-DXIL Recompiler (`victory-shader`, `victory-pipeline`)**
   - Lifts console shader binaries into SSA IR, structurizes control flow, and lowers `Wave64` programs to `Wave32` SM 6.6 DXIL with content-addressed disk caching (`VICTORY_CACHE_DIR`).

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

## Key Environment Variables

| Variable | Default | Description |
|---|---|---|
| `VICTORY_RT` | `1` | Enable hardware DXR ray tracing (`0` switches to `ambient.rs` non-RT irradiance/emissive fallback) |
| `VICTORY_DLSS` / `VICTORY_DLSS_FG` | `auto` / `0` | NVIDIA Streamline DLSS Super Resolution and Frame Generation (see [docs/dlss.md](docs/dlss.md)) |
| `VICTORY_COPIES_ON_GRAPHICS` | `1` | Execute host-initiated copies on the graphics queue (`0` reverts to separate copy queue + fence wait) |
| `VICTORY_SEND_AS_PREPARED` | `1` | Submit early prepared command groups ahead of the call's final group |
| `VICTORY_V2_BIND_DEDUP` | `1` | Zero-allocation root/OM/topology binding deduplication |
| `VICTORY_FAST_HEAP_TABLES` | `1` | Per-state `(list.id(), heaps)` descriptor table cache |
| `VICTORY_HEAP_DIRECT` | `1` (if supported) | Direct CPU-mapped `GPU_UPLOAD` fed heap using 4 KiB hazard stripes |
| `VICTORY_OBJECT_DIRECT` | `0` | Write closed buffer objects directly into card memory when safe (`1` enables; `91%–97%` in-place) |
| `VICTORY_CORES` | `free` (hybrid) | Thread placement (`free` lets Windows Thread Director schedule; `fast` binds title threads to P-cores) |
| `VICTORY_LATE_MOST` | `384` | Max in-flight host command lists (`64..=1024`) before `relay_wait(WHY_MOST)` |
| `VICTORY_PREPARE_BREAKDOWN` | `0` | Always print `Host::submit` and `gpu wait` breakdowns (auto-prints on `preparing >= 8.5 ms` or `gpu >= 1.5 ms`) |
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

Verification: `buildcheck-bdf301b918` `portwatch-verify-tye8fvoewwgj`
