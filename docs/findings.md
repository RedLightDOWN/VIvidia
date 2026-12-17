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

---

## 3. Graphics-Queue Copies, Thread-Local Shadow Cache & PGO Pass (2026-12-17)

### Test Environment
- **OS**: `Microsoft Windows 11 Pro 10.0.26300 (Build 26300)`
- **CPU**: `13th Gen Intel(R) Core(TM) i9-13900K` (24 cores / 32 threads, hybrid P/E-core architecture)
- **GPU**: `NVIDIA GeForce RTX 4090` (24 GB VRAM, driver `32.0.16.1714`)
- **System Memory**: `64 GB` (`63.69 GiB` usable)
- **Toolchain**: `rustc 1.98.1 (48a229cea 2026-09-01)` (`x86_64-pc-windows-msvc`, Release + LTO + PGO)
- **Benchmark Methodology**: Automated 75-second in-world `W+A` 360° circling harness (`WM_SYSCOMMAND SC_CLOSE` clean exit) + 13.5-minute real-world city driving/exploration PGO capture (`pgo-flush`, `585,565,508,363` total execution counts across `20,747` functions).

### Verified Optimizations (`bd06895` .. `5a19f48`)
1. **`VICTORY_V2_BIND_DEDUP=1` (`bd06895`)**: Zero-allocation root parameter, output-merger, and topology deduplication in `draw.rs` / `list/v2_bind.rs`.
2. **`VICTORY_COPIES_ON_GRAPHICS=1` default (`0880203`)**: Routes host-initiated copies onto the graphics queue by default, eliminating cross-queue copy-wait stalls (`2.54 ms -> 0.000 ms`, `+3.85 FPS` at ~9,000 draws).
3. **`heapfeed::direct::SPAN` `64 KiB -> 4 KiB` (`bbd024e`)**: Finer stripe granularity raises `VICTORY_HEAP_DIRECT` in-place writes from `~84%` to `96.2%–96.5%` in circling (`81.0%–83.0%` at `23.4–24.2 MB/frame` during heavy city driving).
4. **Opt-in `pgo-flush` (`1eaab55`)**: Flushes LLVM PGO counters cleanly before process termination on window close (`victory-hle`), enabling full in-world PGO profiles (`0` `victory-gpu` hash mismatches).
5. **`shadow::KEPT_ANSWERS` Expansion (`5a19f48`)**: Expands thread-local shadow cache from `4` to `16` slots and safely caches non-`fed` buffers and `in_class` `bufobj` entries (verified against `OPENED` + `object.in_class()`), cutting per-draw `RwLock` + `BTreeMap` lookups (`508M` -> ~6x fewer per minute in 10m PGO).

### Benchmark & Telemetry Results

| Configuration / Run | World Avg FPS (`draws>=2000`) | Median FPS (p10 / p90 / Max) | Heavy Bucket (`6500–7999 draws`) | GPU Busy | `preparing` | Notes |
|---|---|---|---|---|---|---|
| **Baseline (`1eaab55`, 75s PGO, `W+A` circling)** | `39.25` | `40.40` | `38.82 @ 7216 draws` | `73.9%` | `1.96 ms` | `VICTORY_SEND_AS_PREPARED=1` (`=0` regressed to `37.48 avg`, `37.29` in `6500–7999`) |
| **`+ shadow::KEPT_ANSWERS` (`5a19f48`, Run 1, 75s)** | **`41.29`** (`+2.04`) | **`42.00`** (`40.00 / 45.60 / 49.80`) | **`40.37 @ 7457 draws`** (`+1.55`) | `73.9%` (`75.5%` heavy) | **`1.85 ms`** (`1.88 ms` heavy) | `0` errors; `objdirect 96.6%–97.7%`; `order_violations=0` |
| **`+ shadow::KEPT_ANSWERS` (`5a19f48`, Run 2, 75s)** | **`41.68`** (`+2.43`) | `40.90` (`40.10 / 49.30 / 49.30`) | **`40.59 @ 7251 draws`** (`+1.77`) | **`76.4%`** (`77.9%` heavy) | `1.87 ms` (`1.90 ms` heavy) | `times between presents` median `22.0–23.1 ms` (shortest `17.1 ms`) |
| **`5a19f48` + 10m City PGO (`merged-10m.profdata`, 75s)** | `36.21` *(new save area; steady tail `40.8–41.4`)* | `36.70` (`30.80 / 44.80 / 44.80`) | `36.65 @ 6829 draws` (`8000+`: `37.60 @ 8082`) | `69.5%` (`76.5%` in `6.5k–7.9k`) | `2.13 ms` | `sendprep` gained **`1.75–1.79 ms/frame`** (`10.50–10.63` early groups/frame); `median present 21.9–23.3 ms` |

- **13.5-Minute Real-World Driving Capture (`pgo-flush` instrumented)**: `HITCHES: 0`, `order_violations=0`, `sent_with_unsent_dependency=0`, `VICTORY_SUBMIT_THREAD` `at the present 0.000 ms`, `waits for room 0.000 ms`, `VICTORY_OBJECT_DIRECT=1` `94.2%–96.6% in place` (`17.4–17.7 MB/frame`), `VICTORY_HEAP_DIRECT` `81.0%–83.0% in place` (`23.4–24.2 MB/frame`).

### Rejected / Reverted Experiments
- **`VICTORY_CORES=fast`**: Regressed from `41.29` to `38.02 FPS` (`69.3%` busy, `2.10 ms` prep) due to P-core contention across title threads; default `free` (Windows Thread Director) retained.
- **`VICTORY_REFLEX_SLEEP=0`**: Regressed to `40.56 FPS` (`35.28 FPS @ 7473 draws`); Reflex pacing retained.
- **`table_reuse::RecordWords` cross-list staged caching**: Regressed from `36.21` to `35.28 FPS` due to a second hash lookup on misses and PGO layout mismatch on `State::stage_lists`; reverted.
- **Batching `copy_send_on_graphics` into `prologue::Holding` / mid-list submission before `ExecuteCommandLists`**: Regressed (`37.5–42.9 FPS @ ~4100 draws`) or violated D3D12 submission ordering; reverted/rejected.

### Verification
- `cargo xtask policy`: `678 files ok`
- `cargo test -p victory-gpu --locked`: `553 passed; 0 failed` (`31 ignored`)
- `cargo test -p victory-hle --locked`: `318 passed; 0 failed`
- `cargo clippy --workspace --all-targets -- -D warnings`: clean (`exit 0`)
