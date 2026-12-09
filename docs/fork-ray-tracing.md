# Ray Tracing (DXR 1.1) & Non-RT Irradiance Fallback

VIvidia supports two lighting modes controlled by `VICTORY_RT`:

1. **Hardware DXR 1.1 Ray Tracing (`VICTORY_RT=1`, default)**
   - Translates console ray-tracing acceleration structures (BLAS/TLAS) and instance arrays into host D3D12 DXR 1.1 acceleration structures (`crates/victory-gpu/src/rt.rs`, `bvh.rs`).
   - Pairs hardware TLAS binding (`SLOT_RTAS`, `SLOT_INSTANCES`) with specialized Wave32 HLSL replacement shaders in `shaders/replace/` using inline `RayQuery` for shadows, reflections, and global illumination.
   - On RTX 4090 (`1440p + DLSS Balanced + 2x FG + RT On`), heavy 9,000–11,955 draw city scenes sustain `35–37` native fps (`70–74` fps with 2x FG) at `90%–98%` GPU utilization.

2. **Non-RT Screen-Space & Irradiance Fallback (`VICTORY_RT=0`)**
   - When hardware ray tracing is disabled (`VICTORY_RT=0`), `crates/victory-gpu/src/ambient.rs` provides a lightweight irradiance and emissive-lighting fallback wired through `pipeline.rs`, `pipeline/make.rs`, and `draw.rs`:
     - `Role::LightMixer`: Supplies ambient sky/ground irradiance when ray-traced indirect lighting is skipped.
     - `Role::LightMixEmitters`: Preserves emissive light contribution (such as glowing displays, indoor fixtures, and phone screens) so non-RT scenes do not collapse to black.
     - `Role::Miss`, `Role::Radiance`, `Role::Air`: Provides bounded fallback estimates for sky miss, screen-space radiance probes, and atmospheric scattering.
   - This fallback is strictly inactive when `VICTORY_RT=1` and introduces zero overhead on the hardware DXR path.

## Tuning & Diagnostics

- **Toggle RT**: Set `VICTORY_RT=0` (or toggle Ray Tracing in the launcher / `F1` menu) to compare hardware DXR against the `ambient.rs` fallback.
- **Shader Replacements**: See [shaders/replace/README.md](../shaders/replace/README.md) for how RT replacement HLSL shaders are compiled, matched by hash, and loaded at startup.
