# Architecture

```text
 user's external files (outside repo)     VIvidia
 ─────────────────────────────────────    ─────────────────────────────────────────
 container bundles ─────────────────────► victory-pipeline + victory-game
                                          (victory-formats, victory-shader)
                                                     │
                                                     ▼
                                          cache_dir: translated artifacts
                                                     │
 title PE32+ exe ─► victory-loader ─────► native x86-64 image execution
                    prepare, map, bind      │ IAT / GetProcAddress imports
                                            ▼
                                         victory-hle ── host Windows (HostPolicy)
                                            │ D3D12.X
                                            ▼
                                         victory-gpu ─► host Direct3D 12
                                            │ runtime PSO compilation
                                            ▼
                                         victory-shader ◄─► cache_dir
```

Shaders are translated dynamically when the executing title creates a pipeline from bytecode passed in memory or executables; ahead-of-time translation (`victory shaders`, `victory translate`, `victory warm`) warms the disk cache to avoid runtime stutter.

## Crates

| Crate | Role |
|---|---|
| `victory-core` | configuration loader, logging, path containment checks |
| `victory-pe` | read-only PE32+ and import-library analysis |
| `victory-loader` | prepare, map, bind, TLS patching, and start native x86-64 PE images |
| `victory-hle` | console API implementations, virtual storage, offline stubs, and `HostPolicy` pass-through |
| `victory-gpu` | D3D12.X objects, command list bridging, GPU-CPU memory coherency, and `diagnostics` frame replay |
| `victory-shader` | GFX10/RDNA2 shader container parsing, SSA structurization, Wave64->Wave32 DXIL lowering |
| `victory-simd` | runtime CPU feature dispatch and AVX2/scalar memory diff kernels |
| `victory-formats` | RDNA2 surface tiling/detiling layouts, BCPack decompression, audio format helpers |
| `victory-pipeline` | converter traits and content-addressed disk cache |
| `victory-game` | generic container readers (e.g. `SGD5` packed shader bundles) and optional build hash registry |
| `apps/victory` | CLI front end (`inspect`, `census`, `translate`, `preload`, `warm`, `play`, `run`, `replay`, etc.) |
| `xtask` | static asset-policy verifier and `.githooks` installer |
| `tests/fixtures/hle-probe` | synthetic stand-in PE fixture compiled from our own Rust code for loader and HLE tests |

The runtime, loader, HLE, GPU translation, and shader compiler crates are platform-level and tested directly against synthetic fixtures and generic Xbox Series PE workloads.

## Import Resolution

For every `dll!function` imported by a PE binary, binding resolves in order:

1. Our HLE override in `victory-hle::modules` (always takes priority);
2. The host OS export, if `HostPolicy` permits that DLL;
3. An export from a sibling DLL distributed beside the user's executable (mapped by the loader in memory);
4. A generated stub (`--unimplemented trap` breaks/aborts with diagnostics; `--unimplemented zero` logs once and returns `0`).

`LoadLibrary*` on a HLE-implemented console DLL (such as `xgameruntime.dll`) returns a pseudo-handle whose `GetProcAddress` resolves against HLE exports. Non-overridden host requests follow `HostPolicy`. Console storage paths are rewritten onto isolated directories under `VICTORY_DATA_DIR`, and offline network/live-service queries return offline-mode responses.

Static TLS slot 0 accesses inside the main `.exe` are rewritten at load time (`victory-loader::tls`). Under `victory run --execute`, an unhandled exception reporter records `module+rva` offsets and stack unwinds (`victory-loader::crash`). Use `victory census` to inspect import resolution statically without mapping executable code.

## Memory Coherency & GPU Bridging (`victory-gpu`)

Because discrete Windows GPUs lack hardware cache coherency with host DRAM across the PCIe bus, `victory-gpu` maintains synchronized mirrors:

- **Shadow Buffers & Guards (`shadow.rs`, `watch.rs`, `titlewrite.rs`, `victory-simd`)**: Tracks CPU modifications via OS write-watch (`VICTORY_ASK_FAST=1` offloads reset IPIs to a background helper) and guarded virtual mappings (`VICTORY_SOFT_VIEWS`), diffing changed chunks using AVX2 kernels and preserving GPU-written `64 KiB` pages (`gpu_written_pages`) across host refreshes.
- **Graphics Heap Twin (`heap_twin.rs`)**: Reserves the title's graphics heap as write-watched private memory and mirrors dirty `4 KiB` spans in parallel into a `D3D12_HEAP_TYPE_GPU_UPLOAD` buffer, with optional aligned direct CBV binding (`VICTORY_CBV_ALIGN`).
- **Class 2 GPU-Resident Blocks (`gpu_owned.rs`, opt-in)**: Tracks GPU-written `64 KiB` sub-blocks in VRAM without periodic hashing/readback, protecting host mirror pages via `PAGE_NOACCESS` VEH pull-on-fault and adaptive re-promotion (`lazy_back.rs`).
- **Texture Detiling & Upload Scheduling (`gpudetile.rs`, `texture.rs`)**: Computes RDNA2 surface detiling on the GPU via compute shaders (`VICTORY_GPU_DETILE=1`) and batches upload/readback transfers asynchronously (`VICTORY_RELAY`, `VICTORY_SEND_THREAD`).

## Shaders (`victory-shader`)

`victory_shader::ir::build` decodes RDNA2/GFX10 machine instructions into SSA form. `victory_shader::structure` eliminates explicit `EXEC` mask control flow by converting wave masks to per-lane predicates and guarded vector operations. `victory_shader::resource` traces descriptor reads and raw 40-bit addresses back to root parameters, lifting divergent waterfall loops into non-uniform indexable accesses. Wave64 shaders targeting Wave32 hosts undergo safe LDS/barrier lowering in `emit::lower`, producing validated Shader Model 6.6 DXIL containers. Run `victory translate --validate --pipelines` to test shader translation offline without launching a title.
