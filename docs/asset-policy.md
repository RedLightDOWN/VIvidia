# Repository Asset Policy

This repository contains **only original source code, documentation, configuration templates, synthetic test fixtures, and minimal format constants**.

It must **never** include third-party copyrighted files, commercial software binaries, leaked or proprietary game dumps, extracted assets, shader/texture captures, screenshots of proprietary works, private keys, or vendor SDK binaries. Users who run the compatibility layer with legally obtained external executables must keep all such files outside the repository directory.

## What Is Prohibited

Never commit or attach (in source, issues, pull requests, tests, or documentation):

- Commercial executables, shared libraries, game archives, scripts, dialogue, or metadata (e.g., proprietary engine manifests, title-specific identifiers in examples/logs)
- Shaders, shader containers, pipeline dumps, texture dumps, audio/video streams, or model/map geometry extracted from third-party software
- Vendor SDK redistributables (NVIDIA Streamline/DLSS, AMD FidelityFX SDK, Microsoft DirectX Agility SDK, third-party mods) — fetch those separately at runtime using the provided scripts (`Get-NVIDIA-DLSS.cmd`, `Get-AMD-FSR.cmd`, `scripts/get-d3d12.ps1`)
- Captures, screenshots, crash dumps, or raw telemetry produced while running third-party software
- Any binary blob or large disguised encoded byte array/hex literal

## Automated Enforcement (`cargo xtask policy`)

The workspace enforces an **allowlist policy** in `xtask/src/policy.rs`, checked in CI (`cargo test --workspace --locked`) and locally on commit (`cargo xtask install-hooks` installs `.githooks/pre-commit`):

- **Allowed file extensions**: `.rs`, `.toml`, `.md`, `.txt`, `.lock`, `.yml`, `.yaml`, `.json`, `.hlsl`, `.hlsli`, `.ps1`, `.cmd`, `.sh`, `.py`
- **Allowed extensionless files**: `.gitignore`, `.gitattributes`, `.editorconfig`, `.victory-root`, `pre-commit`, `LICENSE`, `LICENSE-MIT`, `LICENSE-APACHE`
- **File size limit**: `640 KiB` maximum per file (`MAX_FILE_SIZE`)
- **Text & anti-smuggling checks**: zero NUL bytes allowed; contiguous hex/base64 runs capped at `512` characters (`MAX_ENCODED_RUN`), and escaped `\xNN` / `0xNN` byte-literal sequences capped at `512` hex digits
- **Forbidden magic numbers**: PE (`MZ`), shader containers (`DXBC`), textures (`DDS `), media (`RIFF`), LLVM bitcode (`BC\xC0\xDE`), PDBs, static archives (`!<arch>`), zips/cabinets/installers (`PK`, `7z`, `MSCF`, MSI)

### Documented Exceptions

The single binary exception in `xtask/src/policy.rs` (`EXCEPTIONS`) is:

- `crates/victory-formats/src/bcpack-tables.bin` — Standard hardware BCPack static constant tables required to decode Xbox Series texture compression blocks cleanly without external lookup data.

Any proposed exception requires explicit justification in both `xtask/src/policy.rs` and this file.

## Reporting Technical Bugs

When filing bug reports or performance notes:

- Describe issues in generic technical terms (GPU vendor/driver version, crate module, DXIL validation errors, memory/copy telemetry lines, OS commit headroom).
- Do not paste proprietary filenames, title IDs, character/scene names, or raw asset/shader payloads.
- Use self-contained synthetic tests (e.g., `tests/fixtures/hle-probe` or synthetic unit tests in `victory-shader` / `victory-gpu`) to reproduce bugs whenever possible.
