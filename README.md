# VIvidia

**VIvidia** is an experimental, clean-room Windows x86-64 user-mode compatibility runtime, D3D12.X translation layer, and RDNA2/GFX10-to-DXIL Shader Model 6.6+ translator targeting **Xbox Series (Scarlett)** PE32+ executables on **Direct3D 12** GPUs (with primary Wave32 tuning for **NVIDIA GeForce RTX** hardware).

> [!IMPORTANT]
> **Clean-Room & Copyright Notice**
> This repository contains **zero** copyrighted executables, proprietary assets, encryption keys, SDK redistributables, extracted shader dumps, or media. External test inputs must be user-created binaries (such as homebrew, SDK samples, or `tests/fixtures/hle-probe`) or legally obtained software provided independently by the user outside the repository tree.
> Automated static checks (`cargo xtask policy` and `.githooks/pre-commit`) enforce strict allowlists, size limits, binary/magic-byte bans, and path separation on every commit and test run. See [docs/asset-policy.md](docs/asset-policy.md).

---

## Core Architecture

On Xbox Series hardware, the Zen 2 CPU and RDNA2 GPU share unified coherent memory and record inline D3D12.X command packets using 64-lane wave execution (`Wave64`). Running unmodified statically linked console PE32+ binaries on discrete Windows hardware requires bridging ABI, memory coherency, descriptor models, and wave execution semantics:

1. **PE32+ Loader & CPU Emulation (`victory-pe`, `victory-loader`)**
   - Loads native x86-64 PE32+ executables and co-located libraries directly into the host process, resolves imports, and redirects console-specific static TLS slot accesses.
   - Provides vectored instruction handling for Zen 2-only CPU instructions (such as `clzero`) when running on processors that lack them, plus unwound fault reporting (`crashes.log`).
2. **High-Level Console Runtime (`victory-hle`)**
   - Implements user-mode runtime stubs (`xgameruntime.dll`, virtualized save/persistent-storage paths under `VICTORY_DATA_DIR`, offline-only network/service interfaces, `DirectStorage` bridging, and pure-Rust `opus-pure` audio decoding).
   - Enforces a strict `HostPolicy` controlling which host Windows DLLs are exposed to loaded images.
   - Maps XInput and optional HID gamepads (DualSense, DualSense Edge, DualShock 4 over USB and Bluetooth) to console input interfaces.
   - Optional import interposition for FidelityFX upscaling (`ffxDispatch`) to route compatible dispatches through host NVIDIA Streamline (DLSS Super Resolution / DLSS Frame Generation) or AMD FSR 3 Frame Generation.
3. **D3D12.X Translation & Discrete Memory Coherency (`victory-gpu`, `victory-simd`, `victory-formats`)**
   - **Write-Watched Mirror Coherency & `victory-simd`**: Tracks CPU modifications to GPU-visible title memory using OS write-watch queries (`VICTORY_ASK_FAST=1` defers synchronous TLB-shootdown resets to a background helper thread), multi-threaded AVX2/SIMD diffing (`victory-simd`), `64 KiB` virtual page tracking (`VICTORY_SOFT_VIEWS`), and optional Class 2 `64 KiB` VRAM residency ownership (`VICTORY_GPU_RESIDENT=1`, opt-in with `PAGE_NOACCESS` VEH pull-on-fault and `VICTORY_LAZY_BACK` re-promotion).
   - **`D3D12_HEAP_TYPE_GPU_UPLOAD` Heap Twin (`VICTORY_HEAP_TWIN`)**: Reserves the title's graphics heap as private write-watched memory and mirrors modified `4 KiB` slices into a persistent `GPU_UPLOAD` buffer via parallelized chunk scanning (`heap_twin::sync`), supporting aligned direct CBV binding (`VICTORY_CBV_ALIGN`).
   - **Submission & GPU Workloads**: Supports batched indirect argument clamping (`VICTORY_INDIRECT_WIDE=1` supporting `>65,535` X-groups on AMD and NVIDIA), compute shader RDNA2 texture detiling (`VICTORY_GPU_DETILE`), pooled UAV scratch buffers (`VICTORY_UAV_POOL`), graphics root-argument deduplication (`VICTORY_ROOT_ARG_SKIP`), O(1) due-indexed texture staging (`TextureQueue`), per-page `64 KiB` GPU-write preservation across host refreshes, and optional background send/sweep/retire offload (`VICTORY_SEND_THREAD`, `VICTORY_SWEEP_OFF_THREAD`).
   - **Ray Tracing vs. Screen-Space Ambient Approximation (`VICTORY_AMBIENT`)**: Experimental compute BVH builder/traversal (`VICTORY_BVH_BUILDER=1`, off by default) emulates console ray/box and ray/triangle intrinsics in DXIL; by default, a lightweight screen-space radiance harmonic & irradiance-cache fallback (`ambient.rs`, including `CS_LightMixer_SampleIrradianceCache` and `LightMixOutputCS_Scene_Emitters` paths) provides indoor/emissive illumination without ray traversal overhead.
4. **RDNA2 / GFX10-to-DXIL Recompiler (`victory-shader`, `victory-pipeline`)**
   - Lifts console shader binaries into SSA IR (`victory_shader::ir`), structurizes control flow (`victory_shader::structure`), resolves descriptor/buffer lineage (`victory_shader::resource`), and lowers `Wave64` programs to `Wave32` Shader Model 6.6 DXIL (`VICTORY_NAN_GUARD` off by default).
   - Translated shaders and host PSO metadata are cached content-addressed in `VICTORY_CACHE_DIR` and can be pre-warmed offline via `victory translate`, `victory shaders`, `victory warm`, and `victory preload`.

### Workspace Crates

| Crate | Purpose |
|---|---|
| `apps/victory` | CLI front end (`inspect`, `census`, `lib-exports`, `shader-info`, `translate`, `shaders`, `warm`, `preload`, `play`, `run`, `config`, `upscaler-check`, `replay`) |
| `crates/victory-core` | Configuration loader, logging, path safety guards |
| `crates/victory-pe` | Read-only PE32+ parser and import-library analyzer |
| `crates/victory-loader` | Image mapper, import binder, TLS redirection, crash handler |
| `crates/victory-hle` | Console API HLE, virtual filesystem, input, audio, optional upscaler interposition |
| `crates/victory-gpu` | D3D12.X bridge, coherency engine, descriptor management, frame replay (`diagnostics`) |
| `crates/victory-shader` | GFX10/RDNA2 decoder, SSA structurizer, Wave64->Wave32 DXIL codegen |
| `crates/victory-simd` | Runtime CPU feature dispatch & AVX2/scalar memory diff kernels |
| `crates/victory-formats` | RDNA2 surface tiling/detiling, BCPack decompression, audio format helpers |
| `crates/victory-pipeline` | Asset conversion traits and content-addressed disk cache |
| `crates/victory-game` | Optional container decoders (e.g. `SGD5` shader bundle reader) |
| `xtask` | Static repository asset-policy verifier and git pre-commit installer |
| `tests/fixtures/hle-probe` | Self-contained synthetic PE fixture for loader and HLE tests |

---

## Project Status (2026-12-05)

| Area | Current State | Verification & Notes |
|---|---|---|
| **PE Boot, HLE & Input** | Operational | Console PE binaries and synthetic `hle-probe` fixtures map, bind imports, run virtualized `saves/` + `storage/`, decode audio, and handle XInput + USB/Bluetooth HID controllers. |
| **Shader Compiler (Wave32)** | Operational (partial Wave64 gaps) | Vast majority of vertex, pixel, mesh, and compute shaders lower to SM 6.6 DXIL; `VICTORY_NAN_GUARD` disabled by default (`17303ca`) to avoid shadow-mask infinity clamping artifacts. A small set of Wave64 compute shaders exceeding 8,192 LDS dwords or using dynamic descriptor table offsets remain untranslatable on Wave32. |
| **Series X / 1440p & Indirect Dispatches** | Fixed (`89e9f54`) | Enabled wide indirect dispatches (`>65,535` X-groups) on NVIDIA alongside AMD in `indirect.rs`, eliminating 8x8 trailing screen-tile dropouts in 2560x1440 workloads (`victory-gpu --lib`: 493 passed, 0 failed, 36 ignored). |
| **Indoor / Emissive Lighting (`ambient.rs`)** | Fixed (`cb0fb7c`, `b67c405`) | Added `CS_LightMixer_SampleIrradianceCache` and `LightMixOutputCS_Scene_Emitters` irradiance fallback paths + 64 KiB `gpu_written_pages` preservation in `shadow.rs`, fixing dark emissive displays and corrupted skin/paint buffer overwrites when RT BVH is disabled. |
| **CPU Submission & Heap Twin (`28dfc5b`)** | Improved, still CPU-limited | Landed P0/P1 non-RT optimizations (`root_args`, `askfast`, `TextureQueue::by_due`, `uav_pool`, `cores`, `victory-simd`, `gpudetile`, `lazy_back`) plus parallel `heap_twin::sync` and `VICTORY_CBV_ALIGN` (`28dfc5b`). On a 75s Series X 1440p streaming release test: `preparing` dropped `51.1 ms -> 39.2 ms`, `copies` `23.4 ms / 115.1 MB -> 18.7 ms / 104.4 MB`, throughput `7.9 -> 8.8 fps`. |
| **Known Bottlenecks** | Open | Heavy world-streaming frames remain CPU-limited by synchronous host readbacks (`copying back`), `waiting for flights`, and page-level mirror transfers across PCIe. Compute BVH ray tracing (`VICTORY_BVH_BUILDER=1`) remains experimental and off by default. |

---

## Requirements & Setup

- **OS:** Windows 10/11 x64 (cross-compilation from Linux is documented in [docs/linux-proton.md](docs/linux-proton.md))
- **CPU:** x86-64 with AVX2 support (override check with `VICTORY_SKIP_CPU_CHECK=1` only under software emulation)
- **GPU:** Direct3D 12 GPU with Shader Model 6.6+ (and Mesh Shaders for mesh-pipeline workloads)
- **Memory:** Sufficient Windows commit / pagefile headroom for multi-gigabyte workloads (see [docs/windows-memory.md](docs/windows-memory.md))
- **Toolchain:** Rust toolchain pinned in `rust-toolchain.toml`, MSVC C++ Build Tools

### Build & Verify

```powershell
# 1. Install the pre-commit asset-policy hook
cargo xtask install-hooks

# 2. Verify repository policy and run workspace unit tests (no external files required)
cargo xtask policy
cargo test -p victory-formats -p victory -p victory-shader --locked
cargo test -p victory-gpu --lib --locked -- --test-threads=1

# 3. Copy and configure paths OUTSIDE the repository
copy victory.example.toml victory.toml

# 4. Build release (or diagnostics build with timeline/capture/replay support)
cargo build --release --locked -p victory
cargo build --profile diag --locked -p victory --features diagnostics
```

*(Note: `victory-shader` validation tests load Microsoft's `dxil.dll` from an installed Windows SDK or `$env:VICTORY_DXIL`; runtime execution does not require `dxil.dll`. For Windows 10 systems lacking OS-level SM 6.6 support, `victory get-d3d12` / `scripts/get-d3d12.ps1` downloads Microsoft's signed Agility SDK `D3D12Core.dll` beside `victory.exe`.)*

---

## Usage

Inspect, pre-translate, or execute any user-supplied console PE32+ binary located **outside** this repository:

```powershell
# Inspect PE headers and import classification
target\release\victory.exe inspect D:\victory-data\title\my_title.exe --imports
target\release\victory.exe census D:\victory-data\title\

# Pre-translate discovered shaders into VICTORY_CACHE_DIR
target\release\victory.exe shaders D:\victory-data\title\

# Run an executable directly (add --console series-s for 720p/1080p Series S profile)
target\release\victory.exe run D:\victory-data\title\my_title.exe --console series-x --execute

# Launch with tuned NVIDIA RTX defaults (in-app F1 menu, F3 stats overlay)
.\scripts\play-rtx.ps1 -Exe D:\victory-data\title\my_title.exe
```

Launcher scripts (`Play-VIctory.cmd`, `PLAY_FRAMEGEN.cmd`, `scripts/play-framegen.ps1`, `scripts/play-rtx.ps1`, `scripts/play.ps1`) read your external paths via `victory.toml` (`VICTORY_GAME_DIR`), `VICTORY_GAME_EXE`, or `-Exe`. Optional third-party SDK libraries (NVIDIA Streamline / DLSS, AMD FidelityFX FSR 3) are never bundled and are only downloaded directly from vendor releases when requested by the user (`Get-NVIDIA-DLSS.cmd`, `Get-AMD-FSR.cmd`).

---

## Key Environment Switches

Defaults reflect standard non-RT RTX operation (`scripts/play-rtx.ps1` / `victory play`):

| Variable | Default / Launcher | Purpose |
|---|---|---|
| `VICTORY_HEAP_TWIN` | `1` (on) | Mirror title graphics heap via persistent `D3D12_HEAP_TYPE_GPU_UPLOAD` buffer; `0` disables |
| `VICTORY_CBV_ALIGN` | `0` (`1` = direct aligned CBV) | Bypass shadow copy for 256-byte-aligned root CBVs backed by `heap_twin` |
| `VICTORY_GPU_RESIDENT` | `0` (opt-in `1`) | Class 2 `64 KiB` VRAM block ownership with `PAGE_NOACCESS` VEH pull-on-fault & `VICTORY_LAZY_BACK` |
| `VICTORY_GPU_DETILE` | `1` (on) | Compute-shader RDNA2 texture detiling on GPU (`0` falls back to CPU/SIMD) |
| `VICTORY_ASK_FAST` | `1` (on) | Defer write-watch resets to background helper to avoid synchronous TLB shootdowns |
| `VICTORY_INDIRECT_WIDE` | `1` (AMD & NVIDIA) | Allow indirect compute dispatches `>65,535` X-groups (`0` caps at 65,535; `force` enables on all vendors) |
| `VICTORY_ROOT_ARG_SKIP` | `1` (on) | Deduplicate unchanged graphics root parameters per command list |
| `VICTORY_UAV_POOL` | `1` (on) | Pool device-local scratch UAV buffers across command list resets |
| `VICTORY_AMBIENT` | `0.8` | Screen-space directional irradiance + `LightMixer` fallback when ray tracing is off (`0` disables) |
| `VICTORY_BVH_BUILDER` | `0` (off) | Enable experimental compute BVH build & ray traversal (`1` enables; high frame-time cost) |
| `VICTORY_NAN_GUARD` | `0` (off) | Legacy shader NaN/Inf clamping pass (`1` enables; alters infinity shadow masks) |
| `VICTORY_DLSS` / `VICTORY_FRAMEGEN` | `0` (off via CLI; Streamline in `play`) | Interpose `ffxDispatch` for NVIDIA DLSS Super Resolution & Frame Generation |

---

## Further Documentation

- [docs/architecture.md](docs/architecture.md) — Crate responsibilities, import resolution, shader pipeline
- [docs/asset-policy.md](docs/asset-policy.md) — Repository clean-room & static policy rules
- [docs/bug-journal.md](docs/bug-journal.md) — Memory residency, Wave32 resource pruning, and `d16` engineering log
- [docs/dlss.md](docs/dlss.md) — Streamline DLSS / Frame Generation integration & FidelityFX interposition
- [docs/findings.md](docs/findings.md) — Profiling breakdowns, write-watch behavior, and Wave32 lowering measurements
- [docs/fork-ray-tracing.md](docs/fork-ray-tracing.md) — BVH structure notes, DXIL ray intrinsics, and screen-probe ambient design
- [docs/lightmixer-emissive-fix.md](docs/lightmixer-emissive-fix.md) — Irradiance-cache fallback for emissive displays & `64 KiB` GPU-write preservation
- [docs/linux-proton.md](docs/linux-proton.md) — Cross-compiling with `cargo-xwin` and experimental Proton notes
- [docs/native-graphics-proposal.md](docs/native-graphics-proposal.md) — Native settings UI integration proposal
- [docs/replay.md](docs/replay.md) — Single-frame capture and offline GPU replay tool (`diagnostics`)
- [docs/windows-memory.md](docs/windows-memory.md) — Windows commit limits, paging file sizing, and pool headroom
- [HANDOVER-VIvidia.md](HANDOVER-VIvidia.md) — Engineering status & technical notes (中文)

## License

Workspace crates are licensed under **GPL-3.0-or-later** (see [LICENSE](LICENSE) and [Cargo.toml](Cargo.toml); see [docs/asset-policy.md](docs/asset-policy.md) for the single binary table exception).
