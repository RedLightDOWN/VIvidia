//! A twin of the title's graphics heap in the card's own memory, mapped
//! for the CPU (`D3D12_HEAP_TYPE_GPU_UPLOAD`).
//!
//! Enabled by default (`VICTORY_HEAP_TWIN=0` to disable): `xmem` reserves the
//! title's graphics heap as ordinary private memory the kernel watches for
//! writes (`WRITE_WATCH`), and shaders read its bytes directly from a
//! GPU-upload buffer instead of maintaining separate per-shadow host copies.
//! Before submissions run, `sync` copies only the 4 KiB parts written since
//! the previous sync into the mapped GPU-upload buffer.

use std::sync::atomic::Ordering::{AcqRel, Acquire, Relaxed, Release, SeqCst};
use std::sync::atomic::{AtomicBool, AtomicU64};
use std::sync::{Mutex, OnceLock, RwLock};
use std::time::Instant;
use windows::Win32::Graphics::Direct3D12::{
    D3D12_HEAP_FLAG_NONE, D3D12_HEAP_PROPERTIES, D3D12_HEAP_TYPE_GPU_UPLOAD, D3D12_RESOURCE_DESC,
    D3D12_RESOURCE_DIMENSION_BUFFER, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COMMON,
    D3D12_TEXTURE_LAYOUT_ROW_MAJOR, ID3D12Device, ID3D12Heap, ID3D12Resource,
};

/// One piece of the twin: 64 KiB (the granularity of D3D12 buffer placement).
const CHUNK: u64 = 64 << 10;

/// How many chunks are joined in one kernel write-watch asking when
/// scanning the twin in parallel (`sync`).
const PIECE: usize = 64;

/// Title graphics heap layout: `total` bytes reserved, `prefix` bytes at the
/// front kept off the twin, `kind` passed to `XMemVirtualAlloc`.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Layout {
    pub(crate) total: usize,
    pub(crate) prefix: usize,
    pub(crate) kind: u32,
}

/// Default Series S/X graphics heap layout (185 MiB total, 11 MiB prefix,
/// leaving 174 MiB `0xae0_0000` twinned).
const DEFAULT_LAYOUT: Layout = Layout {
    total: 0xb90_0000,
    prefix: 0xb0_0000,
    kind: 0x4_2000,
};

static LAYOUT: Mutex<Option<Layout>> = Mutex::new(Some(DEFAULT_LAYOUT));

#[allow(dead_code)]
pub(crate) fn set_layout(layout: Layout) {
    *LAYOUT.lock().unwrap_or_else(|e| e.into_inner()) = Some(layout);
}

fn layout() -> Option<Layout> {
    *LAYOUT.lock().unwrap_or_else(|e| e.into_inner())
}

/// Whether `VICTORY_HEAP_TWIN` is enabled (on by default; `VICTORY_HEAP_TWIN=0`
/// disables it).
pub(crate) fn on() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("VICTORY_HEAP_TWIN").is_none_or(|v| v != "0"))
}

/// What `xmem` should reserve as private write-watched memory when
/// `VICTORY_HEAP_TWIN` is enabled.
pub(crate) fn wanted() -> Option<Layout> {
    on().then(layout).flatten()
}

/// Range of the private graphics heap recorded by `xmem`: `[start, end)`.
static PRIVATE: [AtomicU64; 2] = [AtomicU64::new(0), AtomicU64::new(0)];
/// Whether `make()` has been attempted for `PRIVATE`.
static MADE: AtomicBool = AtomicBool::new(false);

struct Twin {
    /// Start and end of the twinned region (title virtual addresses, 64 KiB aligned).
    start: u64,
    end: u64,
    /// Mapped `D3D12_HEAP_TYPE_GPU_UPLOAD` buffer covering `[start, end)`.
    #[allow(dead_code)]
    buffer: ID3D12Resource,
    /// CPU-mapped write-combined pointer to `buffer`.
    data: *mut u8,
    /// Base GPU virtual address of `buffer`.
    gpu: u64,
    /// Backing heap for placed buffers in `port.rs`.
    heap: ID3D12Heap,
    /// Last write-watch asking number per 64 KiB chunk.
    after: Mutex<Vec<u64>>,
    /// Per-chunk flag: whether shaders have ever placed/read from this chunk.
    used: Vec<AtomicBool>,
    /// Last `stamp` value guaranteed synced into `buffer`.
    synced: AtomicU64,
    /// Forces the next `sync` to re-ask even if `covered` would skip it
    /// (e.g. after `ours` wrote to title memory).
    dirty: AtomicBool,
}

// SAFETY: `buffer` and `heap` are COM objects (`Send + Sync`); `data` points
// to a persistent CPU-mapped GPU-upload buffer that lives for the process
// lifetime once created, and writes to distinct 4 KiB parts are serialized by
// `SYNC` or disjointness.
unsafe impl Send for Twin {}
unsafe impl Sync for Twin {}

static TWIN: OnceLock<RwLock<Option<Twin>>> = OnceLock::new();
static SYNC: Mutex<()> = Mutex::new(());

fn state() -> &'static RwLock<Option<Twin>> {
    TWIN.get_or_init(|| RwLock::new(None))
}

/// Called by `xmem` once the private graphics heap `[at, at + len)` is
/// reserved.
pub(crate) fn heap_private(at: usize, len: usize) {
    let Some(l) = layout() else {
        return;
    };
    if len <= l.prefix {
        return;
    }
    let start = (at + l.prefix) as u64;
    let end = (at + len) as u64;
    PRIVATE[0].store(start, Release);
    PRIVATE[1].store(end, Release);
    ensure_made();
}

fn ensure_made() {
    if MADE.load(Acquire) {
        return;
    }
    let start = PRIVATE[0].load(Acquire);
    let end = PRIVATE[1].load(Acquire);
    if start == 0 || end <= start {
        return;
    }
    let Some(host) = crate::host::host() else {
        return;
    };
    if MADE.swap(true, AcqRel) {
        return;
    }
    match make(&host, start, end) {
        Ok(twin) => {
            tracing::info!(
                start = format_args!("{start:#x}"),
                mb = (end - start) >> 20,
                "the title's graphics heap: a twin in the card's memory, written by the CPU before submissions (VICTORY_HEAP_TWIN)"
            );
            *state().write().unwrap_or_else(|e| e.into_inner()) = Some(twin);
        }
        Err(why) => {
            tracing::warn!(why, "no twin of the title's graphics heap: its copies are made as for other memory (VICTORY_HEAP_TWIN)");
        }
    }
}

fn make(host: &crate::host::Host, start: u64, end: u64) -> Result<Twin, String> {
    if !host.mapped_card_memory() {
        return Err("card memory is not CPU-mappable (GPUUploadHeapSupported=false)".into());
    }
    if !crate::watch::can_track(start as usize, end as usize, false) {
        return Err("the kernel does not watch writes on the heap".into());
    }
    let bytes = end - start;
    let device: &ID3D12Device = &host.device;
    let heap_desc = windows::Win32::Graphics::Direct3D12::D3D12_HEAP_DESC {
        SizeInBytes: bytes,
        Properties: D3D12_HEAP_PROPERTIES {
            Type: D3D12_HEAP_TYPE_GPU_UPLOAD,
            ..Default::default()
        },
        Alignment: 0,
        Flags: D3D12_HEAP_FLAG_NONE,
    };
    let mut heap: Option<ID3D12Heap> = None;
    // SAFETY: valid device and heap descriptor.
    unsafe { device.CreateHeap(&heap_desc, &mut heap) }
        .map_err(|e| format!("CreateHeap(GPU_UPLOAD, {} MB) failed: {e}", bytes >> 20))?;
    let heap = heap.ok_or_else(|| "CreateHeap returned null".to_string())?;

    let buffer = place_plain(device, &heap, 0, bytes)
        .map_err(|e| format!("CreatePlacedResource on GPU_UPLOAD heap failed: {e}"))?;

    let mut data = std::ptr::null_mut();
    // SAFETY: persistent CPU mapping of GPU-upload buffer; read range empty (write-only from CPU).
    let no_read = windows::Win32::Graphics::Direct3D12::D3D12_RANGE { Begin: 0, End: 0 };
    unsafe { buffer.Map(0, Some(&no_read), Some(&mut data)) }
        .map_err(|e| format!("Map(GPU_UPLOAD) failed: {e}"))?;
    let data = data.cast::<u8>();
    // SAFETY: live buffer.
    let gpu = unsafe { buffer.GetGPUVirtualAddress() };

    let chunks = bytes.div_ceil(CHUNK) as usize;
    let used = (0..chunks).map(|_| AtomicBool::new(false)).collect();
    Ok(Twin {
        start,
        end,
        buffer,
        data,
        gpu,
        heap,
        after: Mutex::new(vec![0; chunks]),
        used,
        synced: AtomicU64::new(0),
        dirty: AtomicBool::new(true),
    })
}

/// Whether the twin is live.
pub(crate) fn active() -> bool {
    state().read().unwrap_or_else(|e| e.into_inner()).is_some()
}

/// Whether `[start, start + len)` lies inside `[twin_start, twin_end)` without overflow.
fn inside(twin_start: u64, twin_end: u64, start: u64, len: u64) -> bool {
    twin_end != 0 && len > 0 && start >= twin_start && start.checked_add(len).is_some_and(|end| end <= twin_end)
}

/// Whether `[at, at + len)` is inside the active graphics heap twin.
pub(crate) fn contains(at: u64, len: u64) -> bool {
    if !MADE.load(Acquire) && PRIVATE[1].load(Acquire) != 0 {
        ensure_made();
    }
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    guard.as_ref().is_some_and(|t| inside(t.start, t.end, at, len))
}

/// If `at` is inside the active twin, returns the twin's start address.
pub(crate) fn start_of(at: u64) -> Option<u64> {
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    guard.as_ref().filter(|t| inside(t.start, t.end, at, 1)).map(|t| t.start)
}

/// Allocation size of the twin in bytes (0 if inactive).
#[allow(dead_code)]
pub(crate) fn allocation_bytes() -> u64 {
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    guard.as_ref().map_or(0, |t| t.end - t.start)
}

static STAMP: AtomicU64 = AtomicU64::new(0);

/// Sequence stamp taken when the title submits command lists.
pub(crate) fn stamp() -> u64 {
    if !active() {
        return 0;
    }
    STAMP.fetch_add(1, SeqCst) + 1
}

/// Records `stamp()` on non-thin `HostList`s submitted directly by the title.
pub(crate) fn title_submits(lists: &[crate::object::This]) {
    let seq = stamp();
    if seq == 0 {
        return;
    }
    for &l in lists {
        if let Some(host) = crate::list::host_list(l) {
            host.twin_seq.store(seq, SeqCst);
        }
    }
}

/// Highest `twin_seq` among `runs` (0 if twin inactive or no list stamped).
pub(crate) fn needed(runs: &[&crate::host::HostList]) -> u64 {
    if !active() {
        return 0;
    }
    runs.iter().map(|r| r.twin_seq.load(SeqCst)).max().unwrap_or(0)
}

fn covered(dirty: bool, need: u64, synced: u64) -> bool {
    !dirty && need != 0 && synced >= need
}

fn chunk_span(twin_start: u64, chunks: usize, start: u64, len: u64) -> (usize, usize) {
    if len == 0 || chunks == 0 {
        return (0, 0);
    }
    let first = (start.saturating_sub(twin_start) / CHUNK) as usize;
    let last = ((start + len - 1).saturating_sub(twin_start) / CHUNK) as usize;
    (first.min(chunks - 1), last.min(chunks - 1))
}

fn pieces(len: usize, used: impl Fn(usize) -> bool, max_run: Option<usize>) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    let mut i = 0;
    while i < len {
        if !used(i) {
            i += 1;
            continue;
        }
        let start = i;
        while i < len && used(i) && max_run.is_none_or(|m| i - start < m) {
            i += 1;
        }
        out.push((start, i));
    }
    out
}

fn can_join(epochs: &[u64]) -> bool {
    if epochs.len() <= PIECE {
        return false;
    }
    let first = epochs[0];
    first != 0 && epochs.iter().all(|&e| e == first)
}

fn advance(after: &mut [u64], spans: &[(usize, usize)], askings: &[u64]) -> bool {
    let mut all = true;
    for (&(a, b), &asked) in spans.iter().zip(askings.iter()) {
        if asked != 0 {
            after[a..b].fill(asked);
        } else {
            all = false;
        }
    }
    all
}

fn copy_runs(pages: &[usize], parts: &[u16], lo: usize, hi: usize) -> Vec<(usize, usize)> {
    let page = crate::watch::PAGE;
    let part = page / 16;
    let mut out: Vec<(usize, usize)> = Vec::new();
    for (&p, &mask) in pages.iter().zip(parts.iter()) {
        let mut m = mask;
        while m != 0 {
            let bit = m.trailing_zeros() as usize;
            m &= m - 1;
            let a = (p * page + bit * part).max(lo);
            let b = (p * page + (bit + 1) * part).min(hi);
            if a >= b {
                continue;
            }
            if let Some(last) = out.last_mut()
                && last.1 == a
            {
                last.1 = b;
            } else {
                out.push((a, b));
            }
        }
    }
    out
}

static STATS: [AtomicU64; 7] = [const { AtomicU64::new(0) }; 7];
// 0: syncs, 1: skipped (covered), 2: parts copied, 3: bytes copied,
// 4: sync_us, 5: watch_us, 6: unanswerable askings

/// Marks `[at, at + len)` as written by our CPU-side work (e.g. `Step::Run`),
/// ensuring the next `sync` does not skip on `covered`.
pub(crate) fn ours(at: usize, len: usize) {
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    let Some(t) = guard.as_ref() else {
        return;
    };
    let _ = (at, len);
    t.dirty.store(true, Release);
}

/// Copies `[dst, dst + len)` into the mapped GPU-upload twin buffer right
/// after a CPU copy-back wrote to title memory.
pub(crate) fn wrote_through(dst: usize, len: usize) {
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    let Some(t) = guard.as_ref() else {
        return;
    };
    if !inside(t.start, t.end, dst as u64, len as u64) {
        return;
    }
    let off = dst as u64 - t.start;
    // SAFETY: `inside` guarantees `[off, off + len)` lies within `t.buffer`;
    // `dst` is valid title memory just written by `copy_mapped`.
    unsafe {
        std::ptr::copy_nonoverlapping(dst as *const u8, t.data.add(off as usize), len);
    }
    let (first, last) = chunk_span(t.start, t.used.len(), dst as u64, len as u64);
    for c in first..=last {
        t.used[c].store(true, Relaxed);
    }
}

/// Syncs all dirty 4 KiB parts of used twin chunks into the GPU-upload buffer
/// before a submission runs on the card.
pub(crate) fn sync(need: u64) {
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    let Some(t) = guard.as_ref() else {
        return;
    };
    let _lock = SYNC.lock().unwrap_or_else(|e| e.into_inner());
    STATS[0].fetch_add(1, Relaxed);
    let dirty = t.dirty.load(Acquire);
    let synced = t.synced.load(Acquire);
    if covered(dirty, need, synced) {
        STATS[1].fetch_add(1, Relaxed);
        return;
    }
    let started = Instant::now();
    let seq = STAMP.load(SeqCst);
    let mut after = t.after.lock().unwrap_or_else(|e| e.into_inner());
    let spans = pieces(t.used.len(), |c| t.used[c].load(Relaxed), Some(PIECE));
    if spans.is_empty() {
        t.dirty.store(false, Release);
        if seq > synced {
            t.synced.store(seq, Release);
        }
        return;
    }
    let watch_us = AtomicU64::new(0);
    let askings: Vec<AtomicU64> = (0..spans.len()).map(|_| AtomicU64::new(0)).collect();
    #[derive(Clone, Copy)]
    struct SyncPtr(usize);
    // SAFETY: Each span `[lo, hi)` is disjoint, so worker threads write to disjoint offsets of `t.data`.
    unsafe impl Send for SyncPtr {}
    unsafe impl Sync for SyncPtr {}
    let data_ptr = SyncPtr(t.data as usize);
    let t_start = t.start;
    let t_end = t.end;
    let sync_span = |i: usize| {
        let (a, b) = spans[i];
        let lo = (t_start + a as u64 * CHUNK) as usize;
        let hi = (t_start + b as u64 * CHUNK).min(t_end) as usize;
        let since = after[a..b].iter().copied().min().unwrap_or(0);
        let w_began = Instant::now();
        let res = crate::watch::writes_after(lo, hi, false, since);
        watch_us.fetch_add(w_began.elapsed().as_micros() as u64, Relaxed);
        match res {
            Some((asked, pages)) => {
                if !pages.is_empty() {
                    let parts_arg: Vec<(usize, u64)> = pages.iter().map(|&(p, _)| (p, since)).collect();
                    let parts = crate::watch::parts_written(&parts_arg);
                    let page_nums: Vec<usize> = pages.iter().map(|&(p, _)| p).collect();
                    let runs = copy_runs(&page_nums, &parts, lo, hi);
                    for (r_lo, r_hi) in runs {
                        let len = r_hi - r_lo;
                        let off = r_lo as u64 - t_start;
                        // SAFETY: `[r_lo, r_hi)` is inside `[t_start, t_end)` and written pages are committed.
                        unsafe {
                            std::ptr::copy_nonoverlapping(r_lo as *const u8, (data_ptr.0 as *mut u8).add(off as usize), len);
                        }
                        STATS[2].fetch_add(len.div_ceil(crate::watch::PAGE / 16) as u64, Relaxed);
                        STATS[3].fetch_add(len as u64, Relaxed);
                    }
                }
                askings[i].store(asked, Relaxed);
            }
            None => {
                STATS[6].fetch_add(1, Relaxed);
                askings[i].store(0, Relaxed);
            }
        }
    };
    if spans.len() > 1 {
        crate::land::each_view(false, spans.len(), &sync_span);
    } else {
        sync_span(0);
    }
    let watch_us = watch_us.load(Relaxed);
    let askings: Vec<u64> = askings.into_iter().map(|a| a.load(Relaxed)).collect();
    if advance(&mut after, &spans, &askings) {
        t.dirty.store(false, Release);
        if seq > synced {
            t.synced.store(seq, Release);
        }
    }
    STATS[4].fetch_add(started.elapsed().as_micros() as u64, Relaxed);
    STATS[5].fetch_add(watch_us, Relaxed);
}

fn place_plain(device: &ID3D12Device, heap: &ID3D12Heap, offset: u64, size: u64) -> windows::core::Result<ID3D12Resource> {
    let desc = D3D12_RESOURCE_DESC {
        Dimension: D3D12_RESOURCE_DIMENSION_BUFFER,
        Alignment: 0,
        Width: size,
        Height: 1,
        DepthOrArraySize: 1,
        MipLevels: 1,
        Format: windows::Win32::Graphics::Dxgi::Common::DXGI_FORMAT_UNKNOWN,
        SampleDesc: windows::Win32::Graphics::Dxgi::Common::DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
        Layout: D3D12_TEXTURE_LAYOUT_ROW_MAJOR,
        Flags: D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS,
    };
    let mut buffer: Option<ID3D12Resource> = None;
    // SAFETY: valid heap and buffer descriptor.
    unsafe { device.CreatePlacedResource(heap, offset, &desc, D3D12_RESOURCE_STATE_COMMON, None, &mut buffer)? };
    buffer.ok_or_else(windows::core::Error::empty)
}

/// Places a buffer for `[start, end)` (64 KiB aligned) inside the twin's
/// `D3D12_HEAP_TYPE_GPU_UPLOAD` heap, marking its chunks used.
pub(crate) fn place(device: &ID3D12Device, at: u64, end: u64, start: u64) -> Result<crate::inplace::Placed, String> {
    ensure_made();
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    let t = guard.as_ref().ok_or_else(|| "graphics heap twin is not active".to_string())?;
    if !inside(t.start, t.end, at, end - at) {
        return Err("range outside graphics heap twin".into());
    }
    let buffer = place_plain(device, &t.heap, at - t.start, end - at)
        .map_err(|e| format!("no buffer placed in graphics heap twin: {e}"))?;
    // SAFETY: live placed buffer.
    let gpu = unsafe { buffer.GetGPUVirtualAddress() } + (start - at);
    let (first, last) = chunk_span(t.start, t.used.len(), at, end - at);
    for c in first..=last {
        t.used[c].store(true, Relaxed);
    }
    t.dirty.store(true, Release);
    Ok(crate::inplace::Placed {
        buffer,
        heap: t.heap.clone(),
        gpu,
        bias: start - at,
    })
}

/// Optional `VICTORY_CBV_ALIGN` level (0..=2; default 0).
pub(crate) fn cbv_align_level() -> u8 {
    static LEVEL: OnceLock<u8> = OnceLock::new();
    *LEVEL.get_or_init(|| {
        if !on() {
            return 0;
        }
        std::env::var("VICTORY_CBV_ALIGN")
            .ok()
            .and_then(|v| v.trim().parse::<u8>().ok())
            .map_or(0, |n| n.min(2))
    })
}

pub(crate) fn cbv_direct() -> bool {
    cbv_align_level() >= 1 && active()
}

/// If `[at, at + bytes)` is inside the active twin, ensures its chunks are marked used and returns `(cpu_ptr, gpu_addr)`.
pub(crate) fn constants_at(at: u64, bytes: u64) -> Option<(*const u8, u64)> {
    let guard = state().read().unwrap_or_else(|e| e.into_inner());
    let t = guard.as_ref()?;
    if !inside(t.start, t.end, at, bytes) {
        return None;
    }
    let (first, last) = chunk_span(t.start, t.used.len(), at, bytes);
    let mut newly = false;
    for c in first..=last {
        if !t.used[c].load(Relaxed) {
            t.used[c].store(true, Relaxed);
            newly = true;
        }
    }
    if newly {
        t.dirty.store(true, Release);
    }
    let off = at - t.start;
    // SAFETY: `inside` guarantees `off` is within `t.buffer`.
    Some((unsafe { t.data.add(off as usize) }, t.gpu + off))
}

/// Logs per-frame twin statistics alongside `port::log`.
pub(crate) fn log(frames: f64) {
    if !active() || frames <= 0.0 {
        return;
    }
    let s: Vec<u64> = STATS.iter().map(|c| c.swap(0, Relaxed)).collect();
    if s[0] == 0 && s[2] == 0 {
        return;
    }
    tracing::info!(
        "the twin of the title's graphics heap (VICTORY_HEAP_TWIN): per frame {:.1} syncs ({:.1} skipped covered), {:.0} parts of 4 KiB copied ({:.1} MB), {:.2} ms ({:.2} ms watch); {} unanswerable",
        s[0] as f64 / frames,
        s[1] as f64 / frames,
        s[2] as f64 / frames,
        s[3] as f64 / (1024.0 * 1024.0) / frames,
        s[4] as f64 / 1000.0 / frames,
        s[5] as f64 / 1000.0 / frames,
        s[6],
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn joining_a_large_range_requires_one_prior_epoch() {
        assert!(!can_join(&[41; PIECE]));
        let mut epochs = [41; PIECE + 1];
        assert!(can_join(&epochs));
        epochs[PIECE] = 42;
        assert!(!can_join(&epochs));
        epochs[PIECE] = 0;
        assert!(!can_join(&epochs));
    }

    #[test]
    fn off_unless_made() {
        assert!(!active());
        assert!(!contains(0x1000_0000, 0x100));
        assert_eq!(start_of(0x1000_0000), None);
        assert_eq!(stamp(), 0);
        assert_eq!(needed(&[]), 0);
        assert!(!cbv_direct());
        assert_eq!(constants_at(0x1000_0000, 256).map(|(_, gpu)| gpu), None);
    }

    #[test]
    fn ranges_inside() {
        assert!(inside(0x1000, 0x3000, 0x1000, 0x2000));
        assert!(inside(0x1000, 0x3000, 0x2fff, 1));
        assert!(!inside(0x1000, 0x3000, 0x2fff, 2));
        assert!(!inside(0x1000, 0x3000, 0xfff, 1));
        assert!(!inside(0, 0, 0, 0));
        assert!(!inside(0x1000, u64::MAX, u64::MAX - 1, 4));
    }

    #[test]
    fn chunks_of_a_range() {
        let start = 0x1000_0000;
        assert_eq!(chunk_span(start, 8, start, 0), (0, 0));
        assert_eq!(chunk_span(start, 8, start, CHUNK), (0, 0));
        assert_eq!(chunk_span(start, 8, start, CHUNK + 1), (0, 1));
        assert_eq!(chunk_span(start, 8, start + CHUNK - 1, 2), (0, 1));
        assert_eq!(chunk_span(start, 2, start + CHUNK, 4 * CHUNK), (1, 1));
    }

    #[test]
    fn runs_of_used_chunks() {
        let used = [false, true, true, true, false, true, false, false, true, true];
        let at = |c: usize| used[c];
        assert_eq!(pieces(used.len(), at, None), vec![(1, 4), (5, 6), (8, 10)]);
        assert_eq!(pieces(used.len(), at, Some(2)), vec![(1, 3), (3, 4), (5, 6), (8, 10)]);
        assert!(pieces(4, |_| false, None).is_empty());
        assert_eq!(pieces(3, |_| true, Some(1)), vec![(0, 1), (1, 2), (2, 3)]);
    }

    #[test]
    fn askings_advance_only_where_answered() {
        let mut after = vec![3; 6];
        assert!(!advance(&mut after, &[(0, 2), (3, 5)], &[9, 0]));
        assert_eq!(after, vec![9, 9, 3, 3, 3, 3]);
        assert!(advance(&mut after, &[(2, 6)], &[11]));
        assert_eq!(after, vec![9, 9, 11, 11, 11, 11]);
    }

    #[test]
    fn written_parts_become_joined_copies() {
        let page = crate::watch::PAGE;
        let part = page / 16;
        let runs = copy_runs(&[2, 3], &[0b1000_0000_0000_0011, 1], 0, usize::MAX);
        assert_eq!(runs, vec![(2 * page, 2 * page + 2 * part), (2 * page + 15 * part, 3 * page + part)]);
        let runs = copy_runs(&[2], &[u16::MAX], 2 * page + part / 2, 2 * page + part);
        assert_eq!(runs, vec![(2 * page + part / 2, 2 * page + part)]);
        assert!(copy_runs(&[2], &[1], 3 * page, 4 * page).is_empty());
        assert!(copy_runs(&[2], &[0], 0, usize::MAX).is_empty());
    }

    #[test]
    fn a_sync_is_left_out_only_when_covered() {
        assert!(covered(false, 5, 5));
        assert!(covered(false, 5, 7));
        assert!(!covered(false, 5, 4));
        assert!(!covered(true, 5, 9));
        assert!(!covered(false, 0, 9));
    }
}
