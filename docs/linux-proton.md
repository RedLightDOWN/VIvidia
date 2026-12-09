# Linux & Proton (Experimental)

Windows 10/11 x64 is the primary supported platform for VIvidia. Running under Linux via **Proton / Wine + vkd3d-proton** is experimental and community-tested.

## Cross-Compiling from Linux

Install the Windows GNU or MSVC cross-target (for example `x86_64-pc-windows-gnu` or `cargo-xwin` for `x86_64-pc-windows-msvc`):

```bash
cargo build --release --target x86_64-pc-windows-msvc -p victory
```

## Runtime Notes under Proton / vkd3d-proton

- **Shader Model 6.6 & Enhanced Barriers**: Requires a recent `vkd3d-proton` build and a Vulkan driver supporting `VK_KHR_synchronization2`, `VK_EXT_descriptor_buffer` / bindless descriptors, and (for `VICTORY_RT=1`) `VK_KHR_ray_query` + `VK_KHR_acceleration_structure`.
- **Root Arguments**: VIvidia's `Sent` root-argument deduplication in `draw.rs` avoids redundant root-constant and descriptor-table updates that would otherwise trigger unnecessary dirty-descriptor flushes in `vkd3d-proton`.
- **Fallback Without RT**: If the Vulkan driver lacks full DXR 1.1 support, set `VICTORY_RT=0` to use the `ambient.rs` screen-space irradiance fallback.
- **Gamepad Input**: Place a Windows `SDL3.dll` beside `victory.exe`, or rely on Wine's XInput/hidraw mapping.
- **Known Limitations**: Windows-specific write-watch (`MEM_WRITE_WATCH`) and DXGI VRAM residency APIs may exhibit higher CPU overhead under Wine than on native Windows.
