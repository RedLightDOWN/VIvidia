# Hardware & Performance Findings

## 1. Historical Baseline — AMD Radeon RX 7900 XTX (2026-11-23 ~ 2026-11-25)

**Test System**: Intel i9-12900K (8P + 8E, 24 threads), 64 GB RAM, Radeon RX 7900 XTX (24 GB VRAM), Windows 11.

Key architectural takeaways established during early bring-up:
- **Unified vs. Discrete Memory**: Polling unmapped or write-watched pages naively per draw caused multi-gigabyte/frame CPU copy overhead; moving to per-submission `watch::ask_once`, dirty-run diffing (`victory-simd`), and deferred copy-queue batching reduced transfer overhead by an order of magnitude.
- **Asynchronous Submission (`late` mode)**: Submitting command lists ahead of the GPU and landing them on `victory-relay` + `lander` eliminated most CPU/GPU bubble stalls; raising the in-flight list cap from `32 → 64 → 128 → 256` cut submission-thread stalls from >100 ms/frame down to single digits.
- **Root Argument Deduplication**: Tracking last-sent root parameters (`Sent`) avoided redundant dirty-state flushes on both native D3D12 drivers and `vkd3d-proton`.

---

## 2. Wave32 & Hardware DXR Optimization — NVIDIA GeForce RTX 4090 (2026-12-08 ~ 2026-12-09)

**Test Configuration**: RTX 4090 (24 GB VRAM), `2560x1440` (1:1 borderless), DLSS Balanced (`1488x832 → 2560x1440`), 2x DLSS Frame Generation, 60 FPS cap, Hardware DXR Ray Tracing **On** (`VICTORY_RT=1`), `VICTORY_COPY_TOP=1`.

### Optimization Progression (Heavy City Scenes, `8,000–11,955 draws/frame`)

| Stage | Native FPS (2x FG) | Frame Time | `preparing` (Avg / Peak) | `on the GPU` Peak | GPU Utilization |
|---|---|---|---|---|---|
| **Pre-optimization baseline** | `26–28 fps` (`52–56`) | `35–38 ms` | `~15 ms` / `52.8 ms` | `3.3 ms` | `69%–76%` (CPU-bound) |
| **Pass 1 (`texevents` 4-thread pool, `mips` pre-create, `cardmem` throttle, `mips_send` O(N))** | `26.2–28.8 fps` (`52–57`) | `34.8–38.2 ms` | `6.36 ms` / `11.8 ms` | `3.3 ms` | `69%–76%` (per-draw CPU-bound) |
| **Pass 2 (`draw.rs` COM/Arc/scan elimination + `small_list` lock-free drop)** | `34.1–39.7 fps` (`68–79`) | `25.2–29.3 ms` | `6.48 ms` / `11.7 ms` | `5.5 ms` (`WHY_MOST`) | `87%–94%` |
| **Pass 3 (`LATE_MOST=384`, `CopyCmd` COM cache, `ordered_copies` fast path)** | **`35.0–37.0 fps` (`70–74`)** *(41–48 fps / 82–95 FG in 4.8k–5.6k draw scenes)* | **`25.0–28.7 ms`** *(21–24 ms std)* | **`6.55 ms` / `9.8 ms`** | **`0.4 ms` (`0` breakdowns)** | **`90%–98%` (GPU-bound)** |

### Key Profiling Insights
1. **Per-Draw COM & Atomic Overhead Matters at 10,000 Draws/Frame**: Eliminating `s.buffer.GetGPUVirtualAddress()` via `Shadow::buffer_offset()`, borrowing shadows via `Memo::find_ref()` instead of `Arc::clone`/`drop`, removing `ID3D12Resource::clone()` in `upload_view()`, and short-circuiting constant `user_data` scans saved **7–9 ms/frame** of pure CPU recording time with zero behavioral change.
2. **In-Flight List Cap (`LATE_MOST`)**: On 10,000+ draw scenes, `LATE_MOST = 256` accounted for 100% of `on the GPU` wait spikes (`most = 3.25–5.52 ms`, all other reasons `0.00 ms`). Raising the default to `384` (`VICTORY_LATE_MOST`) reduced `MaxGpuWait` to `0.4 ms` and lifted RTX 4090 utilization to `90%–98%`.
3. **Remaining Copy-Queue Tail**: During rare `preparing >= 8.5 ms` frames (`2/42` samples), `copy_send_refs` averages `~8.4` copy-queue executions/frame with `3.3–4.3 ms` spent recording/closing `CopyBufferRegion` loops (`ex`). Because the GPU is already `90%–98%` saturated, further CPU reduction yields diminishing returns on RTX 4090.
