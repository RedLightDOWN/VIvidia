//! Texture detiling on the card (`VICTORY_GPU_DETILE=0` disables; on by default).
//!
//! Moves RDNA2 element-by-element detile address arithmetic into a Compute Shader
//! run in the list prelude before `CopyTextureRegion`, freeing CPU cycles on the
//! submitting and detile-ahead threads.

use std::sync::OnceLock;

use victory_formats::texture::Layout;
use windows::Win32::Graphics::Direct3D12::*;

/// `VICTORY_GPU_DETILE`: on unless `"0"`.
pub(crate) fn on() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| crate::toggled!("VICTORY_GPU_DETILE"))
}

pub(crate) const CONSTANTS: usize = 22;

pub(crate) const SOURCE: &str = r#"
#define RS "RootConstants(num32BitConstants=22, b0), SRV(t0), UAV(u0)"
cbuffer P : register(b0) {
    uint flags;       // bit 0: linear
    uint n;           // element bytes: 1, 2, 4, 8, 16
    uint width;       // elements
    uint height;
    uint depth;
    uint first;       // the array slice
    uint slab;        // depth slices a slice of the layout holds
    uint slice_size;
    uint mip_offset;
    uint pitch;       // the mip's padded width in elements
    uint bw;
    uint bh;
    uint log2;        // log2 of the block's bytes
    uint tx;          // the mip's place in the tail block
    uint ty;
    uint tables;      // byte offset of the x table (y, then z, follow)
    uint dst;         // byte offset of the subresource in the linear buffer
    uint row_pitch;
    uint depth_pitch;
    uint columns;     // threads that write a row
    uint mask_at;     // byte offset of the held levels' mask
    uint mip;
};
ByteAddressBuffer src : register(t0);
RWByteAddressBuffer out_buf : register(u0);

uint element(uint x, uint y, uint z) {
    uint s = (first + z) / slab;
    uint inner = (first + z) % slab;
    uint base = s * slice_size + mip_offset;
    if ((flags & 1u) != 0u) {
        return base + (y * pitch + x) * n;
    }
    x += tx;
    y += ty;
    uint row = ((y / bh) * (pitch / bw)) << log2;
    uint col = (x / bw) << log2;
    uint py = src.Load(tables + 4u * (bw + (y % bh)));
    uint pz = src.Load(tables + 4u * (bw + bh + inner));
    uint px = src.Load(tables + 4u * (x % bw));
    return base + row + col + (py | pz) + px;
}

[RootSignature(RS)]
[numthreads(64, 1, 1)]
void main(uint3 id : SV_DispatchThreadID) {
    if (id.x >= columns || id.y >= height || id.z >= depth) return;
    uint at = dst + id.z * depth_pitch + id.y * row_pitch + id.x * max(n, 4u);
    uint held = src.Load(mask_at);
    bool present = mip >= 32u || ((held >> mip) & 1u) != 0u;
    if (n == 16u) {
        uint4 v = 0u;
        if (present) v = src.Load4(element(id.x, id.y, id.z));
        out_buf.Store4(at, v);
        return;
    }
    if (n == 8u) {
        uint2 v = 0u;
        if (present) v = src.Load2(element(id.x, id.y, id.z));
        out_buf.Store2(at, v);
        return;
    }
    uint v = 0u;
    if (present) {
        if (n == 4u) {
            v = src.Load(element(id.x, id.y, id.z));
        } else {
            uint per = n == 1u ? 4u : 2u;
            uint keep = n == 1u ? 0xffu : 0xffffu;
            [unroll]
            for (uint k = 0u; k < 4u; k++) {
                uint x = id.x * per + k;
                if (k < per && x < width) {
                    uint a = element(x, id.y, id.z);
                    uint w = src.Load(a & ~3u);
                    v |= ((w >> ((a & 3u) * 8u)) & keep) << (k * n * 8u);
                }
            }
        }
    }
    out_buf.Store(at, v);
}
"#;

pub(crate) struct Detiler {
    pub(crate) root: ID3D12RootSignature,
    pub(crate) pso: ID3D12PipelineState,
}

unsafe impl Send for Detiler {}
unsafe impl Sync for Detiler {}

pub(crate) fn make(device: &ID3D12Device) -> windows::core::Result<Detiler> {
    let code = crate::host::compile(SOURCE, windows::core::s!("main"), windows::core::s!("cs_5_1"))?;
    // SAFETY: the blob's own bytes; the root signature is inside the shader.
    unsafe {
        let root: ID3D12RootSignature = device.CreateRootSignature(0, &code)?;
        let pso: ID3D12PipelineState = device.CreateComputePipelineState(&D3D12_COMPUTE_PIPELINE_STATE_DESC {
            pRootSignature: std::mem::transmute_copy(&root),
            CS: D3D12_SHADER_BYTECODE {
                pShaderBytecode: code.as_ptr().cast(),
                BytecodeLength: code.len(),
            },
            ..Default::default()
        })?;
        Ok(Detiler { root, pso })
    }
}

pub(crate) fn detiler() -> Option<&'static Detiler> {
    static MADE: OnceLock<Option<Detiler>> = OnceLock::new();
    MADE.get_or_init(|| {
        let host = crate::host::host()?;
        match make(&host.device) {
            Ok(d) => {
                tracing::info!("title textures are detiled on the card (VICTORY_GPU_DETILE)");
                Some(d)
            }
            Err(e) => {
                tracing::warn!(error = %e, "VICTORY_GPU_DETILE: the detile shader could not be made; textures are detiled on the PC");
                None
            }
        }
    })
    .as_ref()
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Raw {
    pub(crate) mask_at: u64,
    pub(crate) tables_at: u64,
    pub(crate) bytes: u64,
}

pub(crate) fn raw_layout(layout: &Layout) -> Raw {
    let mask_at = layout.size.next_multiple_of(16);
    let tables_at = mask_at + 16;
    let words: usize = layout.pattern_tables().iter().map(|t| t.len()).sum();
    Raw {
        mask_at,
        tables_at,
        bytes: tables_at + 4 * words as u64,
    }
}

/// # Safety
/// `data` is the mapping of a buffer of at least `raw.bytes` bytes.
pub(crate) unsafe fn write_tables(layout: &Layout, raw: &Raw, data: *mut u8) {
    let mut at = raw.tables_at as usize;
    // SAFETY: inside the buffer, by the caller's word.
    unsafe {
        write_mask(raw, data, u32::MAX);
        for table in layout.pattern_tables() {
            for v in table {
                data.add(at).cast::<u32>().write_unaligned(v);
                at += 4;
            }
        }
    }
}

/// # Safety
/// As [`write_tables`].
pub(crate) unsafe fn write_mask(raw: &Raw, data: *mut u8, held: u32) {
    // SAFETY: inside the buffer, by the caller's word.
    unsafe { data.add(raw.mask_at as usize).cast::<u32>().write_unaligned(held) };
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Job {
    pub(crate) constants: [u32; CONSTANTS],
    pub(crate) groups: [u32; 3],
}

pub(crate) fn jobs(
    layout: &Layout,
    footprints: &[D3D12_PLACED_SUBRESOURCE_FOOTPRINT],
    rows: &[u32],
    mips: u32,
    raw: &Raw,
) -> Option<Vec<Job>> {
    let tables_at = u32::try_from(raw.tables_at).ok()?;
    let mask_at = u32::try_from(raw.mask_at).ok()?;
    let mut out = Vec::with_capacity(footprints.len());
    for (i, (footprint, &row_count)) in footprints.iter().zip(rows).enumerate() {
        let (mip, slice) = (i as u32 % mips, i as u32 / mips);
        let p = layout.detile_params(mip, slice)?;
        let f = footprint.Footprint;
        let bytes = u64::from(p.width) * u64::from(p.element_bytes);
        let depth_pitch = u64::from(f.RowPitch) * u64::from(row_count);
        let end = footprint.Offset + depth_pitch * u64::from(f.Depth);
        if bytes > u64::from(f.RowPitch)
            || p.height > row_count
            || p.depth > f.Depth
            || end > u64::from(u32::MAX)
            || p.height > 65535
            || p.depth > 65535
        {
            return None;
        }
        let columns = if p.element_bytes >= 4 { p.width } else { bytes.div_ceil(4) as u32 };
        out.push(Job {
            constants: [
                u32::from(p.linear),
                p.element_bytes,
                p.width,
                p.height,
                p.depth,
                p.first,
                p.slab,
                p.slice_size,
                p.mip_offset,
                p.pitch,
                p.block_w,
                p.block_h,
                p.block_log2,
                p.tail_x,
                p.tail_y,
                tables_at,
                footprint.Offset as u32,
                f.RowPitch,
                depth_pitch as u32,
                columns,
                mask_at,
                mip,
            ],
            groups: [columns.div_ceil(64), p.height, p.depth],
        });
    }
    Some(out)
}

pub(crate) fn record(
    list: &ID3D12GraphicsCommandList,
    d: &Detiler,
    raw: &ID3D12Resource,
    linear: &ID3D12Resource,
    jobs: &[Job],
) {
    use crate::host::transition;
    // SAFETY: an open list; live buffers; the detiler's own root signature.
    unsafe {
        list.ResourceBarrier(&[transition(linear, D3D12_RESOURCE_STATE_COMMON, D3D12_RESOURCE_STATE_UNORDERED_ACCESS)]);
        list.SetComputeRootSignature(&d.root);
        list.SetPipelineState(&d.pso);
        list.SetComputeRootShaderResourceView(1, raw.GetGPUVirtualAddress());
        list.SetComputeRootUnorderedAccessView(2, linear.GetGPUVirtualAddress());
        for job in jobs {
            list.SetComputeRoot32BitConstants(0, CONSTANTS as u32, job.constants.as_ptr().cast(), 0);
            list.Dispatch(job.groups[0], job.groups[1], job.groups[2]);
        }
        list.ResourceBarrier(&[transition(linear, D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COMMON)]);
    }
}

pub(crate) static STATS: [std::sync::atomic::AtomicU64; 6] = [const { std::sync::atomic::AtomicU64::new(0) }; 6];

#[cfg(test)]
mod tests {
    use super::*;
    use victory_formats::texture::{Desc, Dimension, Swizzle};
    use windows::Win32::Foundation::{CloseHandle, HANDLE, WAIT_OBJECT_0};
    use windows::Win32::Graphics::Direct3D::D3D_FEATURE_LEVEL_12_0;
    use windows::Win32::System::Threading::{CreateEventW, WaitForSingleObject};

    struct Rig {
        device: ID3D12Device,
        queue: ID3D12CommandQueue,
        allocator: ID3D12CommandAllocator,
        list: ID3D12GraphicsCommandList,
        fence: ID3D12Fence,
        event: HANDLE,
        submitted: u64,
    }

    impl Drop for Rig {
        fn drop(&mut self) {
            // SAFETY: our own event.
            unsafe {
                let _ = CloseHandle(self.event);
            }
        }
    }

    impl Rig {
        fn new() -> Option<Rig> {
            // SAFETY: plain object creation on WARP.
            unsafe {
                let adapter = crate::host::warp_adapter().ok()?;
                let mut device: Option<ID3D12Device> = None;
                D3D12CreateDevice(&adapter, D3D_FEATURE_LEVEL_12_0, &mut device).ok()?;
                let device = device?;
                let queue: ID3D12CommandQueue = device
                    .CreateCommandQueue(&D3D12_COMMAND_QUEUE_DESC { Type: D3D12_COMMAND_LIST_TYPE_DIRECT, ..Default::default() })
                    .ok()?;
                let allocator: ID3D12CommandAllocator = device.CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT).ok()?;
                let list: ID3D12GraphicsCommandList =
                    device.CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, &allocator, None).ok()?;
                let fence: ID3D12Fence = device.CreateFence(0, D3D12_FENCE_FLAG_NONE).ok()?;
                let event = CreateEventW(None, false, false, None).ok()?;
                Some(Rig { device, queue, allocator, list, fence, event, submitted: 0 })
            }
        }

        fn run(&mut self, record: impl FnOnce(&ID3D12GraphicsCommandList)) {
            record(&self.list);
            self.submitted += 1;
            // SAFETY: our list, queue and fence.
            unsafe {
                self.list.Close().unwrap();
                let run: ID3D12CommandList = windows::core::Interface::cast(&self.list).unwrap();
                self.queue.ExecuteCommandLists(&[Some(run)]);
                self.queue.Signal(&self.fence, self.submitted).unwrap();
                self.fence.SetEventOnCompletion(self.submitted, self.event).unwrap();
                assert_eq!(WaitForSingleObject(self.event, 60_000), WAIT_OBJECT_0);
                self.allocator.Reset().unwrap();
                self.list.Reset(&self.allocator, None).unwrap();
            }
        }
    }

    fn buffer(device: &ID3D12Device, heap: D3D12_HEAP_TYPE, bytes: u64, flags: D3D12_RESOURCE_FLAGS) -> ID3D12Resource {
        let desc = D3D12_RESOURCE_DESC {
            Dimension: D3D12_RESOURCE_DIMENSION_BUFFER,
            Width: bytes.max(4),
            Height: 1,
            DepthOrArraySize: 1,
            MipLevels: 1,
            SampleDesc: windows::Win32::Graphics::Dxgi::Common::DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
            Layout: D3D12_TEXTURE_LAYOUT_ROW_MAJOR,
            Flags: flags,
            ..Default::default()
        };
        let props = D3D12_HEAP_PROPERTIES { Type: heap, ..Default::default() };
        let mut out: Option<ID3D12Resource> = None;
        // SAFETY: plain committed buffer.
        unsafe { device.CreateCommittedResource(&props, D3D12_HEAP_FLAG_NONE, &desc, D3D12_RESOURCE_STATE_COMMON, None, &mut out).unwrap() };
        out.unwrap()
    }

    #[test]
    fn warp_gpu_detile_matches_cpu_detile_byte_for_byte() {
        let Some(mut rig) = Rig::new() else {
            return;
        };
        let detiler = make(&rig.device).expect("detile shader compiles");
        let desc = Desc {
            dimension: Dimension::Tex2d,
            width: 37,
            height: 29,
            depth: 1,
            mips: 4,
            element_bytes: 4,
            block: 1,
            samples: 1,
            swizzle: Swizzle::SW_64KB_S,
        };
        let layout = Layout::new(&desc).unwrap();
        let raw = raw_layout(&layout);
        let tiled: Vec<u8> = (0..layout.size as usize).map(|i| (i.wrapping_mul(37) ^ (i >> 5)) as u8).collect();
        let mut footprints = Vec::new();
        let mut rows = Vec::new();
        let mut offset = 0u64;
        for m in 0..desc.mips {
            let lm = &layout.mips[m as usize];
            let row_pitch = (lm.width * desc.element_bytes).next_multiple_of(256);
            footprints.push(D3D12_PLACED_SUBRESOURCE_FOOTPRINT {
                Offset: offset,
                Footprint: D3D12_SUBRESOURCE_FOOTPRINT {
                    Format: windows::Win32::Graphics::Dxgi::Common::DXGI_FORMAT_R8G8B8A8_UNORM,
                    Width: lm.width,
                    Height: lm.height,
                    Depth: 1,
                    RowPitch: row_pitch,
                },
            });
            rows.push(lm.height);
            offset += u64::from(row_pitch) * u64::from(lm.height);
        }
        let jobs = jobs(&layout, &footprints, &rows, desc.mips, &raw).expect("jobs");

        let upload = buffer(&rig.device, D3D12_HEAP_TYPE_UPLOAD, raw.bytes, D3D12_RESOURCE_FLAG_NONE);
        let linear = buffer(&rig.device, D3D12_HEAP_TYPE_DEFAULT, offset, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
        let readback = buffer(&rig.device, D3D12_HEAP_TYPE_READBACK, offset, D3D12_RESOURCE_FLAG_NONE);
        unsafe {
            let mut ptr = std::ptr::null_mut();
            upload.Map(0, None, Some(&mut ptr)).unwrap();
            let ptr = ptr.cast::<u8>();
            std::ptr::copy_nonoverlapping(tiled.as_ptr(), ptr, tiled.len());
            write_tables(&layout, &raw, ptr);
            upload.Unmap(0, None);
        }

        rig.run(|l| {
            record(l, &detiler, &upload, &linear, &jobs);
            unsafe { l.CopyBufferRegion(&readback, 0, &linear, 0, offset) };
        });

        let mut gpu_bytes = vec![0u8; offset as usize];
        unsafe {
            let mut ptr = std::ptr::null_mut();
            readback.Map(0, None, Some(&mut ptr)).unwrap();
            std::ptr::copy_nonoverlapping(ptr.cast::<u8>(), gpu_bytes.as_mut_ptr(), gpu_bytes.len());
            readback.Unmap(0, None);
        }

        let mut cpu_bytes = vec![0u8; offset as usize];
        for (i, (fp, &r)) in footprints.iter().zip(&rows).enumerate() {
            let f = fp.Footprint;
            let len = f.RowPitch as usize * r as usize;
            layout.detile(&tiled, i as u32, 0, &mut cpu_bytes[fp.Offset as usize..][..len], f.RowPitch as usize, len).unwrap();
        }
        assert_eq!(gpu_bytes, cpu_bytes);
    }
}
