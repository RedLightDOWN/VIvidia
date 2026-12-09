# Windows Memory & Pagefile Troubleshooting

Xbox Series workloads assume a unified 16 GB address space. On Windows with a discrete GPU, VIvidia maintains both title virtual memory and host D3D12 mirror/staging allocations, which can require **24–32+ GB of Windows virtual commit headroom** during heavy world streaming.

## Symptoms of Commit Exhaustion

- The title menu loads, then the process exits or crashes during initial scene load (`ERROR_COMMITMENT_LIMIT` / `0x8007000E` / `E_OUTOFMEMORY`).
- `crashes.log` or the play log reports failed `VirtualAlloc`, failed D3D12 resource creation, or a sudden drop in available commit.

## Recommended Fixes

1. **Ensure Sufficient Pagefile Headroom**:
   - Open **System Properties → Advanced → Performance Settings → Advanced → Virtual Memory**.
   - Either leave **Automatically manage paging file size for all drives** enabled on an SSD with `>= 40 GB` free space, or set a custom pagefile of at least **16,384–32,768 MB** on your fastest NVMe drive.
2. **Close Memory-Heavy Background Applications**:
   - Web browsers, Electron apps, and IDEs can reserve several gigabytes of commit even when idle.
3. **Check VRAM Usage in Logs**:
   - Play logs periodically print:
     `card memory, the system's count: the card's own in use X MB of a budget of Y MB, the PC's shared with the card in use Z MB`
   - If dedicated VRAM approaches the adapter budget on 12–16 GB GPUs, use the launcher's **Low VRAM** preset or lower output resolution / DLSS quality tier.
4. **Verify DirectX Agility SDK**:
   - On Windows 10 or older builds, run `.\scripts\get-d3d12.ps1` so `D3D12Core.dll` sits beside `victory.exe`.
