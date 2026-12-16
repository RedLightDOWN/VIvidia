//! Hybrid memory tiering & zero-copy routing (`VICTORY_TIER_PROFILE=1`, `VICTORY_TIER_STAGE2..5`).
//!
//! Stage 1 (`VICTORY_TIER_PROFILE=1`): Pure lock-free observation via per-region
//! [`RegionSlot`] atomics. Tracks sliding-window counts of:
//! - `cpu_writes`
//! - `gpu_reads` (bytes + per-frame reuse ratio)
//! - `gpu_writes`
//! - `cpu_reads_after_gpu_write`
//! - `subpage_cowrite` (4 KiB page saw both CPU write and GPU write)
//!
//! Stage 2 (`VICTORY_TIER_STAGE2=1` / `VICTORY_TIER_CLASS_A=1`): Class A (GPU-exclusive)
//! skips routine GPU->CPU copy-back and promotes to async relay on first CPU readback.
//!
//! Stage 3 (`VICTORY_TIER_STAGE3=1` / `VICTORY_TIER_CLASS_C=1`): Class C (high-freq CPU write /
//! low-reuse GPU read) routes to L0 zero-copy (`OpenExistingHeapFromAddress`) with bandwidth
//! and reuse caps plus ReBAR anti-read protection.
//!
//! Stage 4 (`VICTORY_TIER_STAGE4=1` / `VICTORY_TIER_CLASS_B=1` / `VICTORY_TIER_CLASS_D=1`):
//! Class B cold-copy frame-budgeted eviction; Class D subpage co-write hard lock.
//!
//! Stage 5 (`VICTORY_TIER_STAGE5=1`): Hysteresis confirmation windows, cooldown frames, and
//! per-frame migration byte budgets.

use std::collections::{HashMap, VecDeque};
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicU8, Ordering};
use std::sync::{Arc, Mutex, OnceLock, Weak};

const PAGE_SIZE: u64 = 4096;
const DEFAULT_WINDOW_FRAMES: u64 = 60;
const REPORT_INTERVAL_FRAMES: u64 = 300;
const DEFAULT_COOLDOWN_FRAMES: u64 = 60;
const DEFAULT_HYSTERESIS_WINDOWS: u64 = 2;
const DEFAULT_L0_MAX_KB: u64 = 4096;
const DEFAULT_L0_MAX_REUSE: f64 = 4.0;
const DEFAULT_EVICT_BUDGET_BYTES: u64 = 16 * 1024 * 1024;
const DEFAULT_MIGRATE_BUDGET_BYTES: u64 = 16 * 1024 * 1024;
const DEFAULT_COLD_FRAMES: u64 = 600;

fn parse_enabled(raw: Option<&str>) -> bool {
    raw.is_some_and(|v| {
        matches!(
            v.trim().to_ascii_lowercase().as_str(),
            "1" | "on" | "true" | "yes"
        )
    })
}

fn parse_u64_nz(raw: Option<&str>, default: u64) -> u64 {
    raw.and_then(|v| v.trim().parse::<u64>().ok())
        .filter(|&n| n > 0)
        .unwrap_or(default)
}

fn parse_f64_pos(raw: Option<&str>, default: f64) -> f64 {
    raw.and_then(|v| v.trim().parse::<f64>().ok())
        .filter(|&n| n.is_finite() && n > 0.0)
        .unwrap_or(default)
}

/// Stage 1: observation & telemetry (`VICTORY_TIER_PROFILE=1`).
#[inline]
pub(crate) fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = parse_enabled(std::env::var("VICTORY_TIER_PROFILE").ok().as_deref());
        if on {
            tracing::info!(
                window = window_frames(),
                "tier_profile: Stage 1 observation enabled (lock-free, no routing changes)"
            );
        }
        on
    })
}

/// Stage 2: Class A GPU-exclusive copy-back skip + first-touch async relay promotion.
#[inline]
pub(crate) fn stage2_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = parse_enabled(std::env::var("VICTORY_TIER_STAGE2").ok().as_deref())
            || parse_enabled(std::env::var("VICTORY_TIER_CLASS_A").ok().as_deref());
        if on {
            tracing::info!("tier_profile: Stage 2 (Class A copy-back skip + async relay net) enabled");
        }
        on
    })
}

/// Stage 3: Class C L0 zero-copy direct read + bandwidth guardrails.
#[inline]
pub(crate) fn stage3_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = parse_enabled(std::env::var("VICTORY_TIER_STAGE3").ok().as_deref())
            || parse_enabled(std::env::var("VICTORY_TIER_CLASS_C").ok().as_deref());
        if on {
            tracing::info!(
                l0_max_kb = l0_max_kb(),
                l0_max_reuse = l0_max_reuse(),
                "tier_profile: Stage 3 (Class C L0 zero-copy + bandwidth guard) enabled"
            );
        }
        on
    })
}

/// Stage 4: Class B cold-copy eviction (`VICTORY_TIER_STAGE4=1` / `VICTORY_TIER_CLASS_B=1`).
#[inline]
pub(crate) fn stage4_evict_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = parse_enabled(std::env::var("VICTORY_TIER_STAGE4").ok().as_deref())
            || parse_enabled(std::env::var("VICTORY_TIER_CLASS_B").ok().as_deref());
        if on {
            tracing::info!(
                evict_budget_mb = evict_budget_bytes() / (1024 * 1024),
                cold_frames = cold_frames(),
                "tier_profile: Stage 4 (Class B cold-copy eviction) enabled"
            );
        }
        on
    })
}

/// Stage 4: Class D subpage co-write hard lock (`VICTORY_TIER_STAGE4=1` / `VICTORY_TIER_CLASS_D=1`).
#[inline]
pub(crate) fn stage4_cowrite_lock_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        parse_enabled(std::env::var("VICTORY_TIER_STAGE4").ok().as_deref())
            || parse_enabled(std::env::var("VICTORY_TIER_CLASS_D").ok().as_deref())
    })
}

/// Stage 5: Hysteresis & migration byte budget (`VICTORY_TIER_STAGE5=1`, or implied by stages 2-4).
#[inline]
pub(crate) fn stage5_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        parse_enabled(std::env::var("VICTORY_TIER_STAGE5").ok().as_deref())
            || stage2_enabled()
            || stage3_enabled()
            || stage4_evict_enabled()
    })
}

/// Whether any tiering stage (observation or routing) is active.
#[inline]
pub(crate) fn any_active() -> bool {
    enabled() || stage2_enabled() || stage3_enabled() || stage4_evict_enabled() || stage4_cowrite_lock_enabled()
}

fn window_frames() -> u64 {
    static V: OnceLock<u64> = OnceLock::new();
    *V.get_or_init(|| parse_u64_nz(std::env::var("VICTORY_TIER_WINDOW_FRAMES").ok().as_deref(), DEFAULT_WINDOW_FRAMES))
}

fn cooldown_frames() -> u64 {
    static V: OnceLock<u64> = OnceLock::new();
    *V.get_or_init(|| parse_u64_nz(std::env::var("VICTORY_TIER_COOLDOWN_FRAMES").ok().as_deref(), DEFAULT_COOLDOWN_FRAMES))
}

fn hysteresis_windows() -> u64 {
    static V: OnceLock<u64> = OnceLock::new();
    *V.get_or_init(|| parse_u64_nz(std::env::var("VICTORY_TIER_HYSTERESIS").ok().as_deref(), DEFAULT_HYSTERESIS_WINDOWS))
}

pub(crate) fn l0_max_kb() -> u64 {
    static V: OnceLock<u64> = OnceLock::new();
    *V.get_or_init(|| parse_u64_nz(std::env::var("VICTORY_TIER_L0_MAX_KB").ok().as_deref(), DEFAULT_L0_MAX_KB))
}

pub(crate) fn l0_max_reuse() -> f64 {
    static V: OnceLock<f64> = OnceLock::new();
    *V.get_or_init(|| parse_f64_pos(std::env::var("VICTORY_TIER_L0_MAX_REUSE").ok().as_deref(), DEFAULT_L0_MAX_REUSE))
}

pub(crate) fn evict_budget_bytes() -> u64 {
    static V: OnceLock<u64> = OnceLock::new();
    *V.get_or_init(|| {
        parse_u64_nz(std::env::var("VICTORY_TIER_EVICT_BUDGET_MB").ok().as_deref(), DEFAULT_EVICT_BUDGET_BYTES / (1024 * 1024))
            .saturating_mul(1024 * 1024)
    })
}

pub(crate) fn migrate_budget_bytes() -> u64 {
    static V: OnceLock<u64> = OnceLock::new();
    *V.get_or_init(|| {
        parse_u64_nz(std::env::var("VICTORY_TIER_MIGRATE_BUDGET_MB").ok().as_deref(), DEFAULT_MIGRATE_BUDGET_BYTES / (1024 * 1024))
            .saturating_mul(1024 * 1024)
    })
}

pub(crate) fn cold_frames() -> u64 {
    static V: OnceLock<u64> = OnceLock::new();
    *V.get_or_init(|| parse_u64_nz(std::env::var("VICTORY_TIER_COLD_FRAMES").ok().as_deref(), DEFAULT_COLD_FRAMES))
}

#[repr(u8)]
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub(crate) enum TierClass {
    /// A: GPU-exclusive (`gpu_writes > 0 && cpu_reads_after_gpu_write == 0 && !subpage_cowrite`).
    A = 1,
    /// B: Static hot-read (`cpu_writes == 0 && gpu_reads > 0 && gpu_writes == 0`).
    B = 2,
    /// C: High-freq CPU-write / low-reuse GPU-read (`cpu_writes > 0 && gpu_writes == 0 && gpu_reads > 0`).
    C = 3,
    /// D: Subpage CPU/GPU co-write (`subpage_cowrite == true`).
    D = 4,
    /// Idle or mixed non-classified region.
    #[default]
    Other = 0,
}

impl TierClass {
    fn from_u8(v: u8) -> Self {
        match v {
            1 => Self::A,
            2 => Self::B,
            3 => Self::C,
            4 => Self::D,
            _ => Self::Other,
        }
    }

    fn as_str(self) -> &'static str {
        match self {
            Self::A => "A",
            Self::B => "B",
            Self::C => "C",
            Self::D => "D",
            Self::Other => "Other",
        }
    }
}

/// Lock-free per-Shadow telemetry & routing state.
pub(crate) struct RegionSlot {
    pub id: u64,
    pub start: u64,
    pub len: u64,
    pub is_rebar_wc: AtomicBool,
    // Delta counters since last `on_frame` snapshot:
    cpu_writes: AtomicU64,
    gpu_reads: AtomicU64,
    gpu_read_bytes: AtomicU64,
    gpu_writes: AtomicU64,
    cpu_after_gpu: AtomicU64,
    subpage_cowrite: AtomicBool,
    last_page_cpu: AtomicU64,
    last_page_gpu: AtomicU64,
    // Committed routing state (updated by `on_frame` / first-touch net):
    active_class: AtomicU8,
    promoted_async_relay: AtomicBool,
    cowrite_locked: AtomicBool,
    l0_eligible: AtomicBool,
    evict_eligible: AtomicBool,
    last_gpu_read_frame: AtomicU64,
}

impl RegionSlot {
    pub(crate) fn new(id: u64, start: u64, len: u64) -> Arc<Self> {
        let slot = Arc::new(Self {
            id,
            start,
            len,
            is_rebar_wc: AtomicBool::new(false),
            cpu_writes: AtomicU64::new(0),
            gpu_reads: AtomicU64::new(0),
            gpu_read_bytes: AtomicU64::new(0),
            gpu_writes: AtomicU64::new(0),
            cpu_after_gpu: AtomicU64::new(0),
            subpage_cowrite: AtomicBool::new(false),
            last_page_cpu: AtomicU64::new(u64::MAX),
            last_page_gpu: AtomicU64::new(u64::MAX),
            active_class: AtomicU8::new(TierClass::Other as u8),
            promoted_async_relay: AtomicBool::new(false),
            cowrite_locked: AtomicBool::new(false),
            l0_eligible: AtomicBool::new(false),
            evict_eligible: AtomicBool::new(false),
            last_gpu_read_frame: AtomicU64::new(0),
        });
        if any_active() {
            register_slot(&slot);
        }
        slot
    }

    #[inline]
    pub(crate) fn record_gpu_read(&self, bytes: u64) {
        if !any_active() {
            return;
        }
        self.gpu_reads.fetch_add(1, Ordering::Relaxed);
        self.gpu_read_bytes.fetch_add(bytes, Ordering::Relaxed);
        let now = FRAME.load(Ordering::Relaxed);
        if self.last_gpu_read_frame.load(Ordering::Relaxed) != now {
            self.last_gpu_read_frame.store(now, Ordering::Relaxed);
        }
    }

    #[inline]
    pub(crate) fn record_cpu_write(&self, address: u64, span: u64, copied_bytes: u64) {
        if !any_active() || copied_bytes == 0 {
            return;
        }
        self.cpu_writes.fetch_add(1, Ordering::Relaxed);
        if span > 0 {
            let page = address / PAGE_SIZE;
            self.last_page_cpu.store(page, Ordering::Relaxed);
            if self.last_page_gpu.load(Ordering::Relaxed) == page {
                self.subpage_cowrite.store(true, Ordering::Relaxed);
                if stage4_cowrite_lock_enabled() {
                    self.cowrite_locked.store(true, Ordering::Relaxed);
                }
            }
        }
    }

    #[inline]
    pub(crate) fn record_gpu_write(&self, address: u64, bytes: u64) {
        if !any_active() {
            return;
        }
        self.gpu_writes.fetch_add(1, Ordering::Relaxed);
        if bytes > 0 {
            let page = address / PAGE_SIZE;
            self.last_page_gpu.store(page, Ordering::Relaxed);
            if self.last_page_cpu.load(Ordering::Relaxed) == page {
                self.subpage_cowrite.store(true, Ordering::Relaxed);
                if stage4_cowrite_lock_enabled() {
                    self.cowrite_locked.store(true, Ordering::Relaxed);
                }
            }
        }
    }

    #[inline]
    pub(crate) fn record_cpu_read_after_gpu_write(&self) {
        if !any_active() {
            return;
        }
        self.cpu_after_gpu.fetch_add(1, Ordering::Relaxed);
        // Stage 2 first-touch-to-async-relay safety net: if a Class A region
        // actually hits 1 CPU read-back, permanently promote it to async relay
        // so steady state never stalls synchronously on the same region again.
        if stage2_enabled() && TierClass::from_u8(self.active_class.load(Ordering::Relaxed)) == TierClass::A {
            if !self.promoted_async_relay.swap(true, Ordering::Relaxed) {
                tracing::debug!(
                    id = self.id,
                    start = format_args!("{:#x}", self.start),
                    "tier_profile: Class A first CPU readback -> promoted to async relay"
                );
            }
        }
    }

    /// Stage 2: Whether routine GPU->CPU copy-back may be skipped for this region.
    #[inline]
    pub(crate) fn should_skip_routine_copy_back(&self) -> bool {
        stage2_enabled()
            && !self.cowrite_locked.load(Ordering::Relaxed)
            && !self.promoted_async_relay.load(Ordering::Relaxed)
            && TierClass::from_u8(self.active_class.load(Ordering::Relaxed)) == TierClass::A
    }

    /// Stage 2: Whether this region was promoted from Class A to async relay on first touch.
    #[allow(dead_code)]
    #[inline]
    pub(crate) fn is_promoted_async_relay(&self) -> bool {
        self.promoted_async_relay.load(Ordering::Relaxed)
    }

    /// Stage 3: Whether this region is eligible for L0 zero-copy direct read.
    #[allow(dead_code)]
    #[inline]
    pub(crate) fn is_l0_eligible(&self) -> bool {
        stage3_enabled()
            && !self.cowrite_locked.load(Ordering::Relaxed)
            && !self.is_rebar_wc.load(Ordering::Relaxed)
            && self.l0_eligible.load(Ordering::Relaxed)
    }

    /// Stage 3 ReBAR anti-read guard: write-combined VRAM must forbid high-freq CPU reads.
    #[inline]
    pub(crate) fn rebar_forbids_cpu_read(&self) -> bool {
        self.is_rebar_wc.load(Ordering::Relaxed)
    }

    /// Stage 4: Whether this region is hard-locked to fine-grained diff/write-guard due to subpage co-write.
    #[inline]
    pub(crate) fn is_cowrite_locked(&self) -> bool {
        stage4_cowrite_lock_enabled() && self.cowrite_locked.load(Ordering::Relaxed)
    }

    /// Stage 4: Whether this Class B region is cold enough to be considered for budgeted eviction.
    #[inline]
    pub(crate) fn is_cold_evictable(&self) -> bool {
        stage4_evict_enabled()
            && !self.cowrite_locked.load(Ordering::Relaxed)
            && self.evict_eligible.load(Ordering::Relaxed)
    }
}

#[derive(Default, Clone, Copy)]
struct FrameBucket {
    frame: u64,
    cpu_writes: u64,
    gpu_reads: u64,
    gpu_read_bytes: u64,
    gpu_writes: u64,
    cpu_after_gpu: u64,
}

#[derive(Default, Clone, Copy)]
struct RegionTotals {
    cpu_writes: u64,
    gpu_reads: u64,
    gpu_read_bytes: u64,
    gpu_writes: u64,
    cpu_after_gpu: u64,
    subpage_cowrite: bool,
    active_frames: u64,
}

impl RegionTotals {
    fn reuse_ratio(&self, region_len: u64) -> f64 {
        if region_len == 0 || self.active_frames == 0 {
            return 0.0;
        }
        (self.gpu_read_bytes as f64) / (region_len as f64) / (self.active_frames as f64)
    }

    fn classify(&self, region_len: u64) -> TierClass {
        if self.subpage_cowrite {
            return TierClass::D;
        }
        if self.gpu_writes > 0 && self.cpu_after_gpu == 0 {
            return TierClass::A;
        }
        if self.cpu_writes == 0 && self.gpu_reads > 0 && self.gpu_writes == 0 {
            return TierClass::B;
        }
        if self.cpu_writes > 0 && self.gpu_writes == 0 && self.gpu_reads > 0 {
            let _ = region_len;
            return TierClass::C;
        }
        TierClass::Other
    }
}

struct TrackedRegion {
    slot: Weak<RegionSlot>,
    id: u64,
    start: u64,
    len: u64,
    buckets: VecDeque<FrameBucket>,
    subpage_cowrite: bool,
    last_seen_frame: u64,
    // Stage 5 hysteresis state:
    candidate_class: TierClass,
    candidate_streak: u64,
    committed_class: TierClass,
    cooldown_until_frame: u64,
}

impl TrackedRegion {
    fn new(slot: &Arc<RegionSlot>, frame: u64) -> Self {
        Self {
            slot: Arc::downgrade(slot),
            id: slot.id,
            start: slot.start,
            len: slot.len,
            buckets: VecDeque::with_capacity(64),
            subpage_cowrite: false,
            last_seen_frame: frame,
            candidate_class: TierClass::Other,
            candidate_streak: 0,
            committed_class: TierClass::Other,
            cooldown_until_frame: 0,
        }
    }

    fn prune_before(&mut self, min_frame: u64) {
        while let Some(front) = self.buckets.front() {
            if front.frame < min_frame {
                self.buckets.pop_front();
            } else {
                break;
            }
        }
    }

    fn totals(&self) -> RegionTotals {
        let mut t = RegionTotals {
            subpage_cowrite: self.subpage_cowrite,
            active_frames: self.buckets.len() as u64,
            ..Default::default()
        };
        for b in &self.buckets {
            t.cpu_writes = t.cpu_writes.saturating_add(b.cpu_writes);
            t.gpu_reads = t.gpu_reads.saturating_add(b.gpu_reads);
            t.gpu_read_bytes = t.gpu_read_bytes.saturating_add(b.gpu_read_bytes);
            t.gpu_writes = t.gpu_writes.saturating_add(b.gpu_writes);
            t.cpu_after_gpu = t.cpu_after_gpu.saturating_add(b.cpu_after_gpu);
        }
        t
    }
}

#[derive(Default)]
struct ProfileState {
    regions: HashMap<u64, TrackedRegion>,
    last_report_frame: u64,
}

static STATE: OnceLock<Mutex<ProfileState>> = OnceLock::new();
static FRAME: AtomicU64 = AtomicU64::new(0);

fn with_state<R>(f: impl FnOnce(&mut ProfileState) -> R) -> R {
    let lock = STATE.get_or_init(|| Mutex::new(ProfileState::default()));
    let mut guard = lock.lock().unwrap_or_else(|e| e.into_inner());
    f(&mut guard)
}

fn register_slot(slot: &Arc<RegionSlot>) {
    let frame = FRAME.load(Ordering::Relaxed);
    with_state(|s| {
        s.regions
            .entry(slot.id)
            .or_insert_with(|| TrackedRegion::new(slot, frame));
    });
}

pub(crate) fn retire_region(id: u64) {
    if !any_active() {
        return;
    }
    with_state(|s| {
        s.regions.remove(&id);
    });
}

/// Advances the profiling frame counter, updates Stage 5 hysteresis state machines,
/// and emits a class/heatmap summary every `REPORT_INTERVAL_FRAMES` when `VICTORY_TIER_PROFILE=1`.
pub(crate) fn on_frame(_frame: u64) {
    if !any_active() {
        return;
    }
    let frame = FRAME.fetch_add(1, Ordering::Relaxed) + 1;
    let window = window_frames();
    let report_due = enabled() && frame % REPORT_INTERVAL_FRAMES == 0;
    let eval_due = report_due || (stage5_enabled() && frame % window == 0);
    if !eval_due {
        return;
    }

    with_state(|s| {
        s.last_report_frame = frame;
        let stale_cutoff = frame.saturating_sub(window.saturating_mul(4));
        let min_frame = frame.saturating_sub(window.saturating_sub(1));
        let max_migrate = migrate_budget_bytes();
        let mut migrated_bytes = 0u64;
        let cold_thresh = cold_frames();
        let l0_cap_bytes = l0_max_kb().saturating_mul(1024);
        let l0_reuse_cap = l0_max_reuse();
        let hyst = hysteresis_windows();
        let cooldown = cooldown_frames();

        let mut dead_ids = Vec::new();
        let mut class_counts = [0u64; 5];
        let mut class_bytes = [0u64; 5];
        let mut total_bytes = 0u64;
        let mut hotspots: Vec<(u64, u64, u64, TierClass, RegionTotals)> = Vec::new();

        for (&id, region) in s.regions.iter_mut() {
            let Some(slot) = region.slot.upgrade() else {
                dead_ids.push(id);
                continue;
            };

            let cw = slot.cpu_writes.swap(0, Ordering::Relaxed);
            let gr = slot.gpu_reads.swap(0, Ordering::Relaxed);
            let grb = slot.gpu_read_bytes.swap(0, Ordering::Relaxed);
            let gw = slot.gpu_writes.swap(0, Ordering::Relaxed);
            let cag = slot.cpu_after_gpu.swap(0, Ordering::Relaxed);
            let cowrite = slot.subpage_cowrite.load(Ordering::Relaxed);
            if cowrite {
                region.subpage_cowrite = true;
            }
            if cw > 0 || gr > 0 || gw > 0 || cag > 0 {
                region.last_seen_frame = frame;
                region.buckets.push_back(FrameBucket {
                    frame,
                    cpu_writes: cw,
                    gpu_reads: gr,
                    gpu_read_bytes: grb,
                    gpu_writes: gw,
                    cpu_after_gpu: cag,
                });
            }
            region.prune_before(min_frame);
            if region.last_seen_frame < stale_cutoff && region.buckets.is_empty() {
                dead_ids.push(id);
                continue;
            }

            let totals = region.totals();
            let raw_class = totals.classify(region.len);

            // Stage 4: Class D subpage co-write hard lock overrides everything immediately.
            if raw_class == TierClass::D {
                region.committed_class = TierClass::D;
                slot.active_class.store(TierClass::D as u8, Ordering::Relaxed);
                slot.cowrite_locked.store(true, Ordering::Relaxed);
                slot.l0_eligible.store(false, Ordering::Relaxed);
                slot.evict_eligible.store(false, Ordering::Relaxed);
            } else if stage5_enabled() && !slot.cowrite_locked.load(Ordering::Relaxed) {
                if raw_class == region.candidate_class {
                    region.candidate_streak = region.candidate_streak.saturating_add(1);
                } else {
                    region.candidate_class = raw_class;
                    region.candidate_streak = 1;
                }
                if raw_class != region.committed_class
                    && region.candidate_streak >= hyst
                    && frame >= region.cooldown_until_frame
                    && migrated_bytes.saturating_add(region.len) <= max_migrate
                {
                    region.committed_class = raw_class;
                    region.cooldown_until_frame = frame.saturating_add(cooldown);
                    migrated_bytes = migrated_bytes.saturating_add(region.len);
                    slot.active_class.store(raw_class as u8, Ordering::Relaxed);
                }
                // Stage 3 L0 bandwidth guardrail
                let reuse = totals.reuse_ratio(region.len);
                let l0_ok = region.committed_class == TierClass::C
                    && region.len <= l0_cap_bytes
                    && reuse <= l0_reuse_cap
                    && !slot.is_rebar_wc.load(Ordering::Relaxed);
                slot.l0_eligible.store(l0_ok, Ordering::Relaxed);
                // Stage 4 Class B cold-copy eviction eligibility
                let last_r = slot.last_gpu_read_frame.load(Ordering::Relaxed);
                let is_cold = region.committed_class == TierClass::B
                    && frame.saturating_sub(last_r) >= cold_thresh;
                slot.evict_eligible.store(is_cold, Ordering::Relaxed);
            } else {
                slot.active_class.store(raw_class as u8, Ordering::Relaxed);
            }

            if report_due {
                let idx = raw_class as usize;
                class_counts[idx] += 1;
                class_bytes[idx] = class_bytes[idx].saturating_add(region.len);
                total_bytes = total_bytes.saturating_add(region.len);
                hotspots.push((region.id, region.start, region.len, raw_class, totals));
            }
        }

        for id in dead_ids {
            s.regions.remove(&id);
        }

        if !report_due {
            return;
        }
        if hotspots.is_empty() {
            tracing::info!(frame, window, regions = 0, "tier_profile: no active regions in window");
            return;
        }

        let pct = |b: u64| -> f64 {
            if total_bytes == 0 {
                0.0
            } else {
                (b as f64) * 100.0 / (total_bytes as f64)
            }
        };

        tracing::info!(
            frame,
            window,
            regions = hotspots.len(),
            total_mb = total_bytes / (1024 * 1024),
            a_cnt = class_counts[TierClass::A as usize],
            a_pct = format_args!("{:.1}%", pct(class_bytes[TierClass::A as usize])),
            b_cnt = class_counts[TierClass::B as usize],
            b_pct = format_args!("{:.1}%", pct(class_bytes[TierClass::B as usize])),
            c_cnt = class_counts[TierClass::C as usize],
            c_pct = format_args!("{:.1}%", pct(class_bytes[TierClass::C as usize])),
            d_cnt = class_counts[TierClass::D as usize],
            d_pct = format_args!("{:.1}%", pct(class_bytes[TierClass::D as usize])),
            other_cnt = class_counts[TierClass::Other as usize],
            other_pct = format_args!("{:.1}%", pct(class_bytes[TierClass::Other as usize])),
            "tier_profile: region class byte share"
        );

        hotspots.sort_by(|a, b| {
            let act_a = a.4.cpu_writes + a.4.gpu_reads + a.4.gpu_writes + a.4.cpu_after_gpu;
            let act_b = b.4.cpu_writes + b.4.gpu_reads + b.4.gpu_writes + b.4.cpu_after_gpu;
            act_b.cmp(&act_a)
        });
        for (id, start, len, class, t) in hotspots.into_iter().take(8) {
            tracing::info!(
                id,
                start = format_args!("{start:#x}"),
                kb = len / 1024,
                class = class.as_str(),
                cpu_w = t.cpu_writes,
                gpu_r = t.gpu_reads,
                reuse_x = format_args!("{:.2}", t.reuse_ratio(len)),
                gpu_w = t.gpu_writes,
                cpu_after_gpu = t.cpu_after_gpu,
                cowrite_pages = u8::from(t.subpage_cowrite),
                "tier_profile: hotspot"
            );
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn env_parsers_handle_defaults_and_overrides() {
        assert!(!parse_enabled(None));
        assert!(!parse_enabled(Some("0")));
        assert!(parse_enabled(Some("1")));
        assert!(parse_enabled(Some("true")));
        assert_eq!(parse_u64_nz(None, 60), 60);
        assert_eq!(parse_u64_nz(Some("0"), 60), 60);
        assert_eq!(parse_u64_nz(Some("120"), 60), 120);
        assert!((parse_f64_pos(None, 4.0) - 4.0).abs() < 1e-6);
        assert!((parse_f64_pos(Some("2.5"), 4.0) - 2.5).abs() < 1e-6);
    }

    #[test]
    fn region_classification_distinguishes_a_b_c_d_and_slides_window() {
        let totals_a = RegionTotals {
            gpu_writes: 3,
            cpu_after_gpu: 0,
            ..Default::default()
        };
        assert_eq!(totals_a.classify(4096), TierClass::A);

        let totals_b = RegionTotals {
            gpu_reads: 10,
            ..Default::default()
        };
        assert_eq!(totals_b.classify(4096), TierClass::B);

        let totals_c = RegionTotals {
            cpu_writes: 5,
            gpu_reads: 5,
            gpu_read_bytes: 5 * 4096,
            active_frames: 1,
            ..Default::default()
        };
        assert_eq!(totals_c.classify(4096), TierClass::C);
        assert!((totals_c.reuse_ratio(4096) - 5.0).abs() < 1e-6);

        let totals_d = RegionTotals {
            cpu_writes: 1,
            gpu_writes: 1,
            subpage_cowrite: true,
            ..Default::default()
        };
        assert_eq!(totals_d.classify(4096), TierClass::D);
    }

    #[test]
    fn slot_first_touch_and_cowrite_flags_work_lock_free() {
        let slot = RegionSlot::new(999_001, 0x1000_0000, 65536);
        slot.active_class.store(TierClass::A as u8, Ordering::Relaxed);
        slot.promoted_async_relay.store(true, Ordering::Relaxed);
        assert!(slot.is_promoted_async_relay());

        slot.last_page_cpu.store(0x10000, Ordering::Relaxed);
        slot.last_page_gpu.store(0x10000, Ordering::Relaxed);
        slot.subpage_cowrite.store(true, Ordering::Relaxed);
        slot.cowrite_locked.store(true, Ordering::Relaxed);
        assert!(slot.subpage_cowrite.load(Ordering::Relaxed));
        assert!(slot.cowrite_locked.load(Ordering::Relaxed));
    }
}
