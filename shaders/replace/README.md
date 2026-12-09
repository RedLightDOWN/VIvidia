# Replacement Shaders (`shaders/replace/`)

This directory holds clean-room, hand-authored HLSL replacement shaders (`.hlsl` / `.hlsli`) used by `victory-gpu` (`shader_replace.rs`) for console shader programs that require hardware DXR 1.1 `RayQuery`, custom Wave32 layouts, or specialized host resource bindings.

## How Replacement Shaders Are Loaded

1. At startup, `victory-gpu::shader_replace` searches for compiled replacement DXIL sets beside `victory.exe` (or in `VICTORY_SHADER_REPLACE` / `target/shader-replace`).
2. Each replacement is matched against the translated title shader by its **content hash** (inline `u64` hash filename format).
3. Hardware-specific policies (such as architecture-scoped workarounds) are applied automatically before PSO creation.
4. Logs report loaded replacements at startup, e.g.:
   `shader replacements: folder read usable=86 with_structure_views=64 with_interface=5 refused=0`

## Authoring Rules

- **Clean-Room Only**: Every `.hlsl` / `.hlsli` file in this directory must be original source code. Never commit decompiled/dumped third-party shader binaries or proprietary comments.
- **Shader Model 6.6 / Wave32**: Target SM 6.6 (`cs_6_6`, `ps_6_6`, `vs_6_6`, `ms_6_6`) with `Wave32` safety (avoid assuming `WaveGetLaneCount() == 64`).
- **DXR 1.1 Bindings**: Shaders using hardware ray tracing declare structure views on `SLOT_RTAS` and instance arrays on `SLOT_INSTANCES`, which `draw.rs` binds automatically via `crate::rt::structure`.
- **Policy Compliance**: All files in `shaders/replace/` are checked by `cargo xtask policy` (text-only `.hlsl`/`.hlsli`, under 640 KiB, zero binary blobs).
