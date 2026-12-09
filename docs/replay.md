# Diagnostics Frame Capture & Replay

A **diagnostics build** (`--features diagnostics`) can capture a single frame's translated D3D12 work and replay it offline for debugging rendering, barrier, or shader issues.

## Building with Diagnostics

```powershell
cargo build --profile diag -p victory --features diagnostics
```

*(Release builds omit `diagnostics` overhead from hot draw/submit paths. Normal release builds still automatically emit `prepare breakdown` when `preparing >= 8.5 ms` and `gpu wait breakdown` when `on the GPU >= 1.5 ms`, or always when `VICTORY_PREPARE_BREAKDOWN=1`.)*

## Capturing a Frame

1. Set `VICTORY_CAPTURE_DIR` to an output folder **outside** this repository (e.g. `D:\victory-captures`).
2. Launch the diagnostics build and trigger a capture from the in-app `F1` menu (or configure a target frame number via environment variable).
3. Keep all capture files strictly outside the repository tree (see [docs/asset-policy.md](asset-policy.md)).

## Replaying a Captured Frame

```powershell
target\diag\victory.exe replay D:\victory-captures\frame-0001
```

Replay re-executes recorded command lists, resource uploads, and pipeline states on the host D3D12 device so you can inspect individual passes with RenderDoc, PIX, or NVIDIA Nsight Graphics without re-running the full title.
