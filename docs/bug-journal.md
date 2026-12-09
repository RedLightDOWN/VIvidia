# Engineering Bug & Root-Cause Journal

A chronological record of notable runtime, GPU, and peripheral bugs diagnosed and fixed in VIvidia.

## 2026-11-25 — GPU Residency & Write-Back Ordering
- **Symptom**: Stale or overwritten GPU-written buffers when host refreshes ran across aliased title memory pages.
- **Root Cause**: CPU write-watch refreshes could overwrite 64 KiB pages that shaders had recently modified on the GPU before readbacks merged.
- **Fix**: Tracked per-page GPU-written ranges across submissions and synchronized shader write-backs in `victory-relay` before conflicting refreshes.

## 2026-12-05 — 1440p Trailing Tile Dropouts & Non-RT Emissive Blackouts
- **Symptom 1**: 8×8 trailing screen-tile dropouts in `2560x1440` workloads on NVIDIA GPUs.
  - **Root Cause**: Wide indirect dispatches (`>65,535` X-groups) were only enabled for AMD in `indirect.rs`.
  - **Fix**: Enabled wide indirect dispatches on NVIDIA alongside AMD (`89e9f54`).
- **Symptom 2**: Dark indoor scenes and unlit emissive displays when running without hardware ray tracing (`VICTORY_RT=0`).
  - **Root Cause**: `ambient.rs` irradiance/emitter fallback roles (`LightMixer`, `LightMixEmitters`, `Miss`, `Radiance`, `Air`) were unwired after descriptor-heap refactors.
  - **Fix**: Restored `ambient.rs` role binding in `pipeline.rs`, `pipeline/make.rs`, and `draw.rs` strictly under `VICTORY_RT=0`.

## 2026-12-09 — `Host::submit` Spikes (`52.8 ms` → `9.8 ms`) & `LATE_MOST=256` Stalls
- **Symptom**: Heavy city scenes (`8,000–10,500 draws/frame`) on RTX 4090 dropped to `26–28 fps` with only `69%–76%` GPU busy, intermittent `preparing` spikes up to `52.8 ms`, and `3.25–5.52 ms` `on the GPU` sync waits.
- **Root Causes**:
  1. Single-threaded `texevents::send_late`, synchronous `CreatePlacedResource` on the main submit thread in `mips.rs`, $O(N^2)$ dedup in `mips_send`, and unthrottled DXGI `QueryVideoMemoryInfo` in `cardmem.rs`.
  2. `small_list()` dropped released command allocator leases (`allocator.Reset()`) while holding `SMALL_LISTS` lock.
  3. `draw.rs` called COM `GetGPUVirtualAddress()` 4× per root view path, cloned `Arc<Shadow>` on every `Memo` hit, cloned and discarded `ID3D12Resource` in `upload_view`, and scanned `made` on every constant `user_data` dword.
  4. `LATE_MOST = 256` forced `relay_wait(WHY_MOST)` pauses (`3.25–5.52 ms`) on 10,000+ draw frames even when `sync/value/stale/read/run/fence` were all `0.00 ms`.
- **Fix**: 4-thread texture pool, background mip creation, `cardmem` 120 ms throttle, lock-free `small_list` drop, `CopyCmd` COM interface caching, `Shadow::buffer_offset()`, `Memo::find_ref()`, zero-clone `upload_view`, and `LATE_MOST = 384` (`VICTORY_LATE_MOST`). Heavy scenes rose to `35–37` native fps (`70–74` fps 2x FG), `90%–98%` GPU busy, `MaxPrep <= 9.8 ms`, `MaxGpuWait <= 0.4 ms`.

## 2026-12-09 — DualSense Adaptive Triggers Standby & USB HID Dual-Open BSOD
- **Symptom 1**: With `SDL3.dll` active, DualSense connected cleanly for buttons/sticks, but adaptive triggers remained in standby.
  - **Root Cause**: `gameinput::host()` bypassed `host::Host` when `sdl::start()` succeeded, so `playstation.rs`'s HID scanner never ran.
- **Symptom 2**: Starting `playstation.rs`'s HID scanner alongside SDL3 on a **USB-connected DualSense** caused the composite USB device (`MI_03` HID + `MI_00` audio) to hang/disconnect within 5 seconds and triggered a Windows USB/HID BSOD on button press.
  - **Root Cause**: Two user-mode handles (`SDL3.dll` `SDL_hidapi` + `playstation.rs` `CreateFileW`) concurrently sent overlapping `ReadFile`/`WriteFile`/`HidD_GetFeature` packets to the same USB DualSense HID interface.
- **Fix**: Removed the second HID open completely. Bound SDL3's native `SDL_GetGamepadVendor`, `SDL_GetGamepadProduct`, `SDL_SendGamepadEffect` (47-byte `DS5EffectsState_t`), and `SDL_SetGamepadLED` in `sdl.rs` so all DualSense input, rumble, adaptive triggers, and lightbar traffic flows through SDL3's single HID pipe (verified stable over USB with 4-channel WASAPI haptics active).
