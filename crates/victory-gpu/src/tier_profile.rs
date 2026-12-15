//! Stage 1: Region-level memory access profiling and telemetry (`VICTORY_TIER_PROFILE=1`).
//!
//! Pure observation — zero routing or behavior changes. When `VICTORY_TIER_PROFILE` is
//! unset or `0`, `enabled()` returns `false` from a `OnceLock` with zero allocation or lock
//! overhead. When enabled, tracks per-region sliding-window counts of:
//! - `cpu_writes` (dirty CPU writes uploaded to the host copy)
//! - `gpu_reads` (GPU read binds, total bytes read, and per-frame reuse ratio)
//! - `gpu_writes` (GPU shader writes declared on the region)
//! - `cpu_reads_after_gpu_write` (CPU read-backs / syncs following a GPU write)
//! - `subpage_cowrite` (whether any 4 KiB page saw both CPU writes and GPU writes)
//!
//! Periodically logs class byte-share summaries (A / B / C / D / Idle) and top hotspots.

use std::collections::{HashMap, VecDeque};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};

const PAGE_SIZE: u64 = 4096;
const DEFAULT_WINDOW_FRAMES: u64 = 60;
const REPORT_INTERVAL_FRAMES: u64 = 300;
const BIT_CPU_WRITE: u8 = 1;
const BIT_GPU_WRITE: u8 = 2;

fn parse_enabled(raw: Option<&str>) -> bool {
    raw.is_some_and(|v| {
        matches!(
            v.trim().to_ascii_lowercase().as_str(),
            "1" | "on" | "true" | "yes"
        )
    })
}

fn parse_window_frames(raw: Option<&str>) -> u64 {
    raw.and_then(|v| v.trim().parse::<u64>().ok())
        .filter(|&n| n > 0)
        .unwrap_or(DEFAULT_WINDOW_FRAMES)
}

/// Whether Stage 1 region access profiling is enabled (`VICTORY_TIER_PROFILE=1`).
#[inline]
pub(crate) fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = parse_enabled(std::env::var("VICTORY_TIER_PROFILE").ok().as_deref());
        if on {
            tracing::info!(
                window = window_frames(),
                "tier_profile: Stage 1 observation enabled (no routing changes)"
            );
        }
        on
    })
}

fn window_frames() -> u64 {
    static FRAMES: OnceLock<u64> = OnceLock::new();
    *FRAMES.get_or_init(|| {
        parse_window_frames(std::env::var("VICTORY_TIER_WINDOW_FRAMES").ok().as_deref())
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub(crate) enum TierClass {
    /// A: GPU-exclusive (`gpu_writes > 0 && cpu_reads_after_gpu_write == 0 && !subpage_cowrite`).
    A,
    /// B: Static hot-read (`cpu_writes == 0 && gpu_reads > 0 && gpu_writes == 0`).
    B,
    /// C: High-freq CPU-write / low-reuse GPU-read (`cpu_writes > 0 && gpu_writes == 0 && gpu_reads > 0`).
    C,
    /// D: Subpage CPU/GPU co-write (`subpage_cowrite == true`).
    D,
    /// Idle / Mixed / Unclassified.
    #[default]
    Other,
}

#[derive(Default, Clone, Copy)]
struct FrameBucket {
    frame: u64,
    cpu_writes: u64,
    cpu_write_bytes: u64,
    gpu_reads: u64,
    gpu_read_bytes: u64,
    gpu_writes: u64,
    gpu_write_bytes: u64,
    cpu_after_gpu: u64,
}

struct RegionProfile {
    start: u64,
    len: u64,
    buckets: VecDeque<FrameBucket>,
    /// Per-4KiB-page co-write flags (`BIT_CPU_WRITE | BIT_GPU_WRITE`).
    /// Capped at 16,384 pages (64 MiB) to bound memory in diagnostics.
    page_flags: Vec<u8>,
    cowrite_pages: u64,
    last_seen_frame: u64,
}

impl RegionProfile {
    fn new(start: u64, len: u64, frame: u64) -> Self {
        let pages = (len.div_ceil(PAGE_SIZE) as usize).min(16_384);
        Self {
            start,
            len,
            buckets: VecDeque::new(),
            page_flags: vec![0; pages],
            cowrite_pages: 0,
            last_seen_frame: frame,
        }
    }

    fn bucket_mut(&mut self, frame: u64, window: u64) -> &mut FrameBucket {
        self.last_seen_frame = frame;
        self.evict_old(frame, window);
        if self.buckets.back().is_some_and(|b| b.frame == frame) {
            return self.buckets.back_mut().expect("checked back");
        }
        self.buckets.push_back(FrameBucket { frame, ..Default::default() });
        self.buckets.back_mut().expect("just pushed")
    }

    fn evict_old(&mut self, frame: u64, window: u64) {
        let cutoff = frame.saturating_sub(window);
        while let Some(front) = self.buckets.front() {
            if front.frame > cutoff {
                break;
            }
            self.buckets.pop_front();
        }
    }

    fn mark_pages(&mut self, address: u64, bytes: u64, bit: u8) {
        if bytes == 0 || self.page_flags.is_empty() || address < self.start {
            return;
        }
        let rel_start = address - self.start;
        let rel_end = rel_start.saturating_add(bytes).min(self.len);
        if rel_start >= rel_end {
            return;
        }
        let first_page = (rel_start / PAGE_SIZE) as usize;
        let last_page = ((rel_end - 1) / PAGE_SIZE) as usize;
        let limit = self.page_flags.len().saturating_sub(1);
        for p in first_page.min(limit)..=last_page.min(limit) {
            let prev = self.page_flags[p];
            let next = prev | bit;
            if prev != next {
                self.page_flags[p] = next;
                if (prev & (BIT_CPU_WRITE | BIT_GPU_WRITE)) != (BIT_CPU_WRITE | BIT_GPU_WRITE)
                    && (next & (BIT_CPU_WRITE | BIT_GPU_WRITE)) == (BIT_CPU_WRITE | BIT_GPU_WRITE)
                {
                    self.cowrite_pages += 1;
                }
            }
        }
    }

    fn totals(&mut self, frame: u64, window: u64) -> RegionTotals {
        self.evict_old(frame, window);
        let mut t = RegionTotals::default();
        for b in &self.buckets {
            t.cpu_writes += b.cpu_writes;
            t.cpu_write_bytes += b.cpu_write_bytes;
            t.gpu_reads += b.gpu_reads;
            t.gpu_read_bytes += b.gpu_read_bytes;
            t.gpu_writes += b.gpu_writes;
            t.gpu_write_bytes += b.gpu_write_bytes;
            t.cpu_after_gpu += b.cpu_after_gpu;
        }
        t.active_frames = self.buckets.len() as u64;
        t.cowrite_pages = self.cowrite_pages;
        t.class = classify(&t, self.len);
        t
    }
}

#[derive(Default, Clone, Copy)]
struct RegionTotals {
    cpu_writes: u64,
    cpu_write_bytes: u64,
    gpu_reads: u64,
    gpu_read_bytes: u64,
    gpu_writes: u64,
    gpu_write_bytes: u64,
    cpu_after_gpu: u64,
    active_frames: u64,
    cowrite_pages: u64,
    class: TierClass,
}

fn classify(t: &RegionTotals, len: u64) -> TierClass {
    if t.cowrite_pages > 0 {
        return TierClass::D;
    }
    if t.gpu_writes > 0 && t.cpu_after_gpu == 0 {
        return TierClass::A;
    }
    if t.cpu_writes == 0 && t.gpu_reads > 0 && t.gpu_writes == 0 {
        return TierClass::B;
    }
    let avg_read_per_frame = if t.active_frames > 0 {
        t.gpu_read_bytes as f64 / t.active_frames as f64
    } else {
        0.0
    };
    let reuse_ratio = if len > 0 { avg_read_per_frame / len as f64 } else { 0.0 };
    if t.cpu_writes > 0 && t.gpu_writes == 0 && t.gpu_reads > 0 && reuse_ratio <= 4.0 {
        return TierClass::C;
    }
    TierClass::Other
}

#[derive(Default)]
struct State {
    regions: HashMap<u64, RegionProfile>,
    last_report_frame: u64,
}

static STATE: Mutex<Option<State>> = Mutex::new(None);
static FRAME: AtomicU64 = AtomicU64::new(0);

fn with_state<R>(f: impl FnOnce(&mut State) -> R) -> R {
    let mut guard = STATE.lock().unwrap_or_else(|e| e.into_inner());
    let state = guard.get_or_insert_with(State::default);
    f(state)
}

#[inline]
pub(crate) fn record_gpu_read(id: u64, start: u64, len: u64, _address: u64, bytes: u64) {
    if !enabled() {
        return;
    }
    let frame = FRAME.load(Ordering::Relaxed);
    let window = window_frames();
    with_state(|s| {
        let entry = s
            .regions
            .entry(id)
            .or_insert_with(|| RegionProfile::new(start, len, frame));
        let b = entry.bucket_mut(frame, window);
        b.gpu_reads += 1;
        b.gpu_read_bytes = b.gpu_read_bytes.saturating_add(bytes);
    });
}

#[inline]
pub(crate) fn record_cpu_write(id: u64, start: u64, len: u64, address: u64, span: u64, copied_bytes: u64) {
    if !enabled() || copied_bytes == 0 {
        return;
    }
    let frame = FRAME.load(Ordering::Relaxed);
    let window = window_frames();
    with_state(|s| {
        let entry = s
            .regions
            .entry(id)
            .or_insert_with(|| RegionProfile::new(start, len, frame));
        let b = entry.bucket_mut(frame, window);
        b.cpu_writes += 1;
        b.cpu_write_bytes = b.cpu_write_bytes.saturating_add(copied_bytes);
        entry.mark_pages(address, span, BIT_CPU_WRITE);
    });
}

#[inline]
pub(crate) fn record_gpu_write(id: u64, start: u64, len: u64, address: u64, bytes: u64) {
    if !enabled() {
        return;
    }
    let frame = FRAME.load(Ordering::Relaxed);
    let window = window_frames();
    with_state(|s| {
        let entry = s
            .regions
            .entry(id)
            .or_insert_with(|| RegionProfile::new(start, len, frame));
        let b = entry.bucket_mut(frame, window);
        b.gpu_writes += 1;
        b.gpu_write_bytes = b.gpu_write_bytes.saturating_add(bytes);
        entry.mark_pages(address, bytes, BIT_GPU_WRITE);
    });
}

#[inline]
pub(crate) fn record_cpu_read_after_gpu_write(id: u64, start: u64, len: u64, _address: u64, _bytes: u64) {
    if !enabled() {
        return;
    }
    let frame = FRAME.load(Ordering::Relaxed);
    let window = window_frames();
    with_state(|s| {
        let entry = s
            .regions
            .entry(id)
            .or_insert_with(|| RegionProfile::new(start, len, frame));
        let b = entry.bucket_mut(frame, window);
        b.cpu_after_gpu += 1;
    });
}

pub(crate) fn retire_region(id: u64) {
    if !enabled() {
        return;
    }
    with_state(|s| {
        s.regions.remove(&id);
    });
}

/// Advances the profiling frame counter and emits a class/heatmap summary every
/// `REPORT_INTERVAL_FRAMES` frames when `VICTORY_TIER_PROFILE=1`.
pub(crate) fn on_frame(_frame: u64) {
    if !enabled() {
        return;
    }
    let frame = FRAME.fetch_add(1, Ordering::Relaxed) + 1;
    let window = window_frames();
    with_state(|s| {
        if frame < s.last_report_frame.saturating_add(REPORT_INTERVAL_FRAMES) {
            return;
        }
        s.last_report_frame = frame;
        let stale_cutoff = frame.saturating_sub(window.saturating_mul(4));
        s.regions.retain(|_, r| r.last_seen_frame >= stale_cutoff);
        if s.regions.is_empty() {
            tracing::info!(frame, window, regions = 0, "tier_profile: no active regions in window");
            return;
        }

        let mut class_counts = [0u64; 5];
        let mut class_bytes = [0u64; 5];
        let mut total_bytes = 0u64;
        let mut hotspots: Vec<(u64, u64, u64, RegionTotals)> = Vec::with_capacity(s.regions.len());

        for (&id, r) in &mut s.regions {
            let t = r.totals(frame, window);
            let idx = match t.class {
                TierClass::A => 0,
                TierClass::B => 1,
                TierClass::C => 2,
                TierClass::D => 3,
                TierClass::Other => 4,
            };
            class_counts[idx] += 1;
            class_bytes[idx] = class_bytes[idx].saturating_add(r.len);
            total_bytes = total_bytes.saturating_add(r.len);
            hotspots.push((id, r.start, r.len, t));
        }

        let pct = |b: u64| {
            if total_bytes == 0 {
                0.0
            } else {
                (b as f64) * 100.0 / (total_bytes as f64)
            }
        };
        tracing::info!(
            frame,
            window,
            regions = s.regions.len(),
            total_mb = total_bytes / (1024 * 1024),
            a_cnt = class_counts[0],
            a_pct = format_args!("{:.1}%", pct(class_bytes[0])),
            b_cnt = class_counts[1],
            b_pct = format_args!("{:.1}%", pct(class_bytes[1])),
            c_cnt = class_counts[2],
            c_pct = format_args!("{:.1}%", pct(class_bytes[2])),
            d_cnt = class_counts[3],
            d_pct = format_args!("{:.1}%", pct(class_bytes[3])),
            other_cnt = class_counts[4],
            other_pct = format_args!("{:.1}%", pct(class_bytes[4])),
            "tier_profile: region class byte share"
        );

        hotspots.sort_by_key(|(_, _, len, t)| {
            std::cmp::Reverse(t.cpu_write_bytes + t.gpu_read_bytes + t.gpu_write_bytes + *len)
        });
        for (id, start, len, t) in hotspots.into_iter().take(8) {
            let reuse = if len > 0 && t.active_frames > 0 {
                (t.gpu_read_bytes as f64 / t.active_frames as f64) / len as f64
            } else {
                0.0
            };
            tracing::info!(
                id,
                start = format_args!("{start:#x}"),
                kb = len / 1024,
                class = ?t.class,
                cpu_w = t.cpu_writes,
                gpu_r = t.gpu_reads,
                reuse_x = format_args!("{reuse:.2}"),
                gpu_w = t.gpu_writes,
                cpu_after_gpu = t.cpu_after_gpu,
                cowrite_pages = t.cowrite_pages,
                "tier_profile: hotspot"
            );
        }
    });
}

#[cfg(test)]
mod tests {
    use super::{
        BIT_CPU_WRITE, BIT_GPU_WRITE, RegionProfile, TierClass, parse_enabled, parse_window_frames,
    };

    #[test]
    fn env_parsers_handle_defaults_and_overrides() {
        assert!(!parse_enabled(None));
        assert!(!parse_enabled(Some("0")));
        assert!(parse_enabled(Some("1")));
        assert!(parse_enabled(Some("on")));
        assert_eq!(parse_window_frames(None), 60);
        assert_eq!(parse_window_frames(Some("0")), 60);
        assert_eq!(parse_window_frames(Some("120")), 120);
    }

    #[test]
    fn region_classification_distinguishes_a_b_c_d_and_slides_window() {
        // Class A: GPU writes > 0, no cpu_after_gpu, no subpage cowrite.
        let mut a = RegionProfile::new(0x1000, 16384, 10);
        a.bucket_mut(10, 60).gpu_writes += 3;
        a.mark_pages(0x1000, 4096, BIT_GPU_WRITE);
        assert_eq!(a.totals(10, 60).class, TierClass::A);

        // Class B: static hot-read (cpu_writes == 0, gpu_reads > 0, gpu_writes == 0).
        let mut b = RegionProfile::new(0x10000, 65536, 10);
        let bb = b.bucket_mut(10, 60);
        bb.gpu_reads += 5;
        bb.gpu_read_bytes += 65536 * 5;
        assert_eq!(b.totals(10, 60).class, TierClass::B);

        // Class C: high-freq CPU writes, no GPU writes, low-reuse GPU reads.
        let mut c = RegionProfile::new(0x20000, 65536, 10);
        let cb = c.bucket_mut(10, 60);
        cb.cpu_writes += 1;
        cb.gpu_reads += 1;
        cb.gpu_read_bytes += 65536;
        assert_eq!(c.totals(10, 60).class, TierClass::C);

        // Class D: same 4KiB page receives both CPU write and GPU write.
        let mut d = RegionProfile::new(0x30000, 16384, 10);
        d.mark_pages(0x31000, 512, BIT_CPU_WRITE);
        d.mark_pages(0x31200, 512, BIT_GPU_WRITE);
        assert_eq!(d.totals(10, 60).cowrite_pages, 1);
        assert_eq!(d.totals(10, 60).class, TierClass::D);

        // Different 4KiB pages inside the same region do NOT trigger Class D.
        let mut split = RegionProfile::new(0x40000, 16384, 10);
        split.mark_pages(0x40000, 4096, BIT_CPU_WRITE);
        split.mark_pages(0x41000, 4096, BIT_GPU_WRITE);
        split.bucket_mut(10, 60).gpu_writes += 1;
        assert_eq!(split.totals(10, 60).cowrite_pages, 0);
        assert_eq!(split.totals(10, 60).class, TierClass::A);

        // Sliding window evicts old frame buckets past window=60.
        assert_eq!(b.totals(100, 60).gpu_reads, 0);
    }
}
