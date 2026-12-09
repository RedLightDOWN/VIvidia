# Architecture

```text
  External PE32+ title binary (user-supplied, outside repo)
                           │
                           ▼
              ┌─────────────────────────┐
              │ apps/victory (CLI / UI) │  ← scripts/vividia_launcher.py (720p GUI)
              └────────────┬────────────┘
                           │
         ┌─────────────────┼─────────────────┐
         ▼                 ▼                 ▼
  victory-pe /       victory-hle        victory-gpu
  victory-loader     (Runtime / IO)     (D3D12.X Bridge)
  - PE32+ map        - xgameruntime     - Command list recording (draw.rs)
  - Import bind      - DirectStorage    - Async submit / relay / lander (host.rs)
  - TLS redirect     - Virtual saves    - Write-watched shadows (shadow.rs, bufobj.rs)
  - VEH (clzero)     - Opus audio       - Texture staging (texevents.rs, mips.rs)
  - PS5 hooks        - SDL3 + DualSense - Hardware DXR (rt.rs, bvh.rs) + ambient.rs
                     - DLSS / FSR 3     - Copy queue batching (copy_stream.rs)
                                               │
                                               ▼
                                    victory-shader / victory-pipeline
                                    - GFX10/RDNA2 decoder → SSA IR
                                    - Wave64 → Wave32 SM 6.6 DXIL
                                    - Content-addressed disk cache + shaders/replace/
```

## 1. Execution & Submission Pipeline (`victory-gpu`)

### Per-Draw Recording (`draw.rs`)
Title threads record D3D12.X draw and dispatch commands into host `ID3D12GraphicsCommandList` objects:
- **Shadow Lookup (`Memo::find_ref`)**: Resolves title virtual addresses to host `Shadow` buffers without per-draw `Arc::clone` / `Arc::drop` churn; `Shadow::buffer_offset()` computes offsets without COM `GetGPUVirtualAddress()` calls.
- **Root Arguments (`Sent`)**: Deduplicates root SRVs, CBVs, UAVs, descriptor tables, and 32-bit constants per bind point and root signature, emitting only changed constant spans.
- **Descriptor Tables (`tablefill.rs`, `State::stage_lists`)**: Builds per-table slot lists in host scratch memory, carrying unchanged entries across transient fills and fast-pathing empty byte-view tables.

### Asynchronous Submission & Landing (`host.rs`)
Submissions run ahead of the GPU (`late` mode) under the submission lock:
1. **Preparation (`Host::submit`)**:
   - Queries write-watched ranges once (`watch::ask_once`), runs deferred steps/preludes, and drains texture/mip uploads (`texevents` 4-thread pool `victory-textures-0..3`, background `mips` resource pre-creation).
   - Batches `pieces`, `owned_sends`, and `heapfeed` buffer uploads into unified copy-queue submissions (`small_and_heap_send` → `copy_send_refs`) using pooled `CopyCmd` objects with pre-queried `ID3D12CommandList` / `ID3D12GraphicsCommandList7` interfaces.
   - Drops released command allocator leases and held `Shadow` references outside `SMALL_LISTS` and `COPY_LISTS` locks.
2. **In-Flight Throttling (`LATE_MOST`)**:
   - Caps in-flight host command lists at `384` by default (`VICTORY_LATE_MOST`, clamped `64..=1024`), preventing heavy 10,000+ draw frames from stalling on `relay_wait(WHY_MOST)`.
3. **Landing & Reset (`victory-relay` & `lander`)**:
   - `victory-relay` waits on GPU queue fences, merges declared shader write-backs into title memory, and notifies waiters.
   - `lander` asynchronously resets completed command lists and returns dynamic descriptor slots off the submitting thread.

## 2. Shader Translation & Replacements (`victory-shader`, `shaders/replace/`)

- Console RDNA2/GFX10 shaders are lifted into SSA IR, structurized, and lowered to Wave32 Shader Model 6.6 DXIL.
- Hand-authored or specialized HLSL replacements in `shaders/replace/` override shaders requiring hardware DXR 1.1 `RayQuery` or custom Wave32 layouts.
- Compiled DXIL and host PSO blobs are cached content-addressed under `VICTORY_CACHE_DIR`.

## 3. Input & DualSense Architecture (`victory-hle`)

- `gameinput.rs` initializes `SDL3.dll` (`sdl.rs`) as the primary gamepad input backend, falling back to XInput + native HID (`playstation.rs`) if SDL3 is unavailable.
- When SDL3 detects a PlayStation DualSense / DualSense Edge (`VID 0x054C`, `PID 0x0CE6` / `0x0DF2`), `sdl.rs` activates `playstation::set_external_connected(true)` and forwards adaptive triggers via `SDL_SendGamepadEffect` (47-byte `DS5EffectsState_t`) and lightbar RGB via `SDL_SetGamepadLED` over SDL3's single HID output pipe, while `haptics.rs` streams voice-coil audio to WASAPI channels 3 & 4.

## 4. Clean-Room Separation

- All external executables, shader caches, save data, and third-party SDK DLLs live outside the repository tree (`VICTORY_DATA_DIR`, `VICTORY_CACHE_DIR`, `victory.toml`).
- `cargo xtask policy` enforces strict allowlists, file size caps, and binary bans on every commit.
