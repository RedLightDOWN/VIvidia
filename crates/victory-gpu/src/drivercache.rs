//! Post-warmup working-set trim for mapped NVIDIA shader-cache views
//! (`%LOCALAPPDATA%\NVIDIA\DXCache\*.nvph`, `NV_Cache`), gated behind
//! `VICTORY_DRIVER_CACHE_TRIM` (defaults to `once`).
//!
//! With `DXCache` set to Unlimited, NVIDIA maps multi-gigabyte `.nvph` files as
//! `MEM_MAPPED` views (including `PAGE_READWRITE` mappings missed by read-only
//! scanners) into `victory.exe`'s working set. Calling `VirtualUnlock` in 64 MiB
//! slices once per mapped view during warmup moves stale clean file pages to the
//! Windows Standby List with zero disk writes, reclaiming 10-18 GB of working set
//! on 32 GB systems.
//!
//! Modes:
//! - `0` / `off` / `false` / `no`: disabled (no trimmer thread spawned).
//! - Unset / `1` / `on` / `true` / `yes` / `once`: **one-shot safe mode** — waits until
//!   `!pipeline::make::busy()` (per-look defer counter), trims populated NVIDIA
//!   `\DXCache\` / `\NV_Cache\` views once before `VICTORY_DXCACHE_MAX_AGE_S`
//!   (default `95s`), then exits the trimmer thread permanently so zero
//!   `VirtualQuery`/`VirtualUnlock` calls ever land inside scored gameplay windows.
//! - `<secs>` (`5..=300`): periodic bounded mode (`POST_WARMUP_LOOKS = 6`),
//!   still respecting per-look busy deferral and `VICTORY_DXCACHE_MAX_AGE_S`.

use std::sync::{Condvar, Mutex, OnceLock};
use std::time::{Duration, Instant};

const DEFAULT_ONCE_POLL_SECS: u64 = 5;
const ONCE_EMPTY_RETRY_SECS: u64 = 10;
const BUSY_DEFER_POLL_SECS: u64 = 5;
const MAX_BUSY_DEFERS_PER_LOOK: u32 = 12;
const POST_WARMUP_LOOKS: u32 = 6;
const DEFAULT_MAX_AGE_SECS: f64 = 95.0;
const COMPILE_TRIM_EVERY: Duration = Duration::from_secs(10);
const PIECE: usize = 64 << 20;
const PAGE: usize = 4096;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum TrimMode {
    Once,
    Periodic,
}

#[derive(Debug, Clone, Copy, PartialEq)]
struct TrimConfig {
    mode: TrimMode,
    every_secs: u64,
    max_age_secs: Option<f64>,
}

fn parse_max_age_secs(raw: Option<&str>, default_cutoff: Option<f64>) -> Option<f64> {
    let Some(raw) = raw else {
        return default_cutoff;
    };
    let v = raw.trim();
    if v.is_empty() {
        return default_cutoff;
    }
    if v == "0"
        || v.eq_ignore_ascii_case("off")
        || v.eq_ignore_ascii_case("false")
        || v.eq_ignore_ascii_case("no")
        || v.eq_ignore_ascii_case("none")
    {
        return None;
    }
    match v.parse::<f64>() {
        Ok(s) if s.is_finite() && s > 0.0 => Some(s),
        Ok(s) if s.is_finite() && s <= 0.0 => None,
        _ => default_cutoff,
    }
}

fn parse_interval(raw: Option<&str>) -> Option<(TrimMode, u64)> {
    let v = raw.unwrap_or("once").trim();
    if v.is_empty()
        || v == "0"
        || v.eq_ignore_ascii_case("off")
        || v.eq_ignore_ascii_case("false")
        || v.eq_ignore_ascii_case("no")
    {
        return None;
    }
    if v == "1"
        || v.eq_ignore_ascii_case("on")
        || v.eq_ignore_ascii_case("true")
        || v.eq_ignore_ascii_case("yes")
        || v.eq_ignore_ascii_case("once")
    {
        return Some((TrimMode::Once, DEFAULT_ONCE_POLL_SECS));
    }
    v.parse::<u64>()
        .ok()
        .filter(|&s| s >= 5)
        .map(|s| (TrimMode::Periodic, s.min(300)))
}

fn parse_config(raw: Option<&str>, max_age_raw: Option<&str>) -> Option<TrimConfig> {
    let (mode, every_secs) = parse_interval(raw)?;
    let default_cutoff = match mode {
        TrimMode::Once => Some(DEFAULT_MAX_AGE_SECS),
        TrimMode::Periodic => None,
    };
    Some(TrimConfig {
        mode,
        every_secs,
        max_age_secs: parse_max_age_secs(max_age_raw, default_cutoff),
    })
}

fn is_driver_cache(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    lower.contains("\\dxcache\\") || lower.contains("\\nv_cache\\")
}

struct Gate {
    open: Mutex<bool>,
    opened_at: OnceLock<Instant>,
    wake: Condvar,
    taken: std::sync::atomic::AtomicBool,
}

impl Gate {
    const fn new() -> Self {
        Self {
            open: Mutex::new(false),
            opened_at: OnceLock::new(),
            wake: Condvar::new(),
            taken: std::sync::atomic::AtomicBool::new(false),
        }
    }

    fn open(&self) {
        let mut open = self.open.lock().unwrap_or_else(|e| e.into_inner());
        if !*open {
            self.mark();
            *open = true;
            self.wake.notify_all();
        }
    }

    fn mark(&self) {
        self.opened_at.get_or_init(Instant::now);
    }

    fn open_for(&self, now: Instant) -> Option<Duration> {
        self.opened_at.get().map(|&at| now.saturating_duration_since(at))
    }

    fn opened(&self) -> bool {
        self.opened_at.get().is_some()
    }

    fn nap(&self, wake_on_open: bool, period: Duration) -> bool {
        if !wake_on_open || self.taken.load(std::sync::atomic::Ordering::Relaxed) {
            std::thread::sleep(period);
            return false;
        }
        let open = self.open.lock().unwrap_or_else(|e| e.into_inner());
        let (open, _) = self
            .wake
            .wait_timeout_while(open, period, |open| !*open)
            .unwrap_or_else(|e| e.into_inner());
        if *open {
            self.taken.store(true, std::sync::atomic::Ordering::Relaxed);
        }
        *open
    }
}

static GAMEPLAY: Gate = Gate::new();

pub(crate) fn gameplay_entered() {
    GAMEPLAY.open();
}

pub(crate) fn gameplay_entered_unheld() {
    GAMEPLAY.mark();
}

fn config() -> Option<TrimConfig> {
    static CONFIG: OnceLock<Option<TrimConfig>> = OnceLock::new();
    *CONFIG.get_or_init(|| {
        let raw = std::env::var("VICTORY_DRIVER_CACHE_TRIM").ok();
        let max_age_raw = std::env::var("VICTORY_DXCACHE_MAX_AGE_S").ok();
        parse_config(raw.as_deref(), max_age_raw.as_deref())
    })
}

struct Spaced {
    last: Mutex<Option<Instant>>,
    every: Duration,
}

impl Spaced {
    const fn new(every: Duration) -> Self {
        Self { last: Mutex::new(None), every }
    }

    fn run<T>(
        &self,
        now: impl Fn() -> Instant,
        held_off: impl Fn() -> bool,
        work: impl FnOnce() -> T,
    ) -> Option<T> {
        let arrived = now();
        let mut last = self.last.lock().unwrap_or_else(|e| e.into_inner());
        if held_off() {
            return None;
        }
        let at = now();
        let waited = last.is_some_and(|last| arrived <= last);
        if waited || last.is_some_and(|last| at.saturating_duration_since(last) < self.every) {
            return None;
        }
        let out = work();
        *last = Some(now());
        Some(out)
    }
}

static COMPILE_TRIM: Spaced = Spaced::new(COMPILE_TRIM_EVERY);

const LOW_RAM_SETTLE: Duration = Duration::from_secs(15);
const LOW_RAM_SETTLE_PRESENTS: u64 = 120;

fn defer_for_startup(ram_gib: Option<u64>, holding: bool, gameplay: Option<Duration>, presented: u64) -> bool {
    ram_gib.is_some_and(|ram| ram <= 16)
        && (holding || gameplay.is_none_or(|age| age < LOW_RAM_SETTLE) || presented < LOW_RAM_SETTLE_PRESENTS)
}

fn startup_deferred() -> bool {
    let ram = crate::pipeline::make::total_ram_gib();
    ram.is_some_and(|ram| ram <= 16)
        && defer_for_startup(
            ram,
            crate::pipeline::make::is_startup_held(),
            GAMEPLAY.open_for(Instant::now()),
            crate::queue::presented(),
        )
}

pub(crate) fn trim_for_compile_headroom(abandon: &dyn Fn() -> bool) -> Option<u64> {
    let cfg = config()?;
    let stop = || abandon() || past_cutoff(cfg.max_age_secs, &GAMEPLAY, Instant::now()) || startup_deferred();
    COMPILE_TRIM.run(Instant::now, stop, || take_out_all(&stop))
}

fn take_out_all(stop: &dyn Fn() -> bool) -> u64 {
    let Some(views) = find(stop) else {
        return 0;
    };
    let mut bytes_unlocked = 0u64;
    for (base, len) in views {
        let outcome = take_out_checked(base, len, Duration::ZERO, stop);
        bytes_unlocked += outcome.bytes_unlocked;
        if !outcome.completed {
            break;
        }
    }
    bytes_unlocked
}

/// Called from periodic host maintenance. Starts the post-warmup trimmer once.
pub(crate) fn start() {
    static STARTED: std::sync::Once = std::sync::Once::new();
    STARTED.call_once(|| {
        let Some(cfg) = config() else {
            return;
        };
        let mode = match cfg.mode {
            TrimMode::Once => "once",
            TrimMode::Periodic => "periodic",
        };
        tracing::info!(
            mode,
            every_secs = cfg.every_secs,
            max_age_s = ?cfg.max_age_secs,
            "driver cache trimmer started"
        );
        if let Err(error) = std::thread::Builder::new()
            .name("victory-driver-cache".into())
            .spawn(move || run(cfg))
        {
            tracing::warn!(%error, "could not start the driver cache trimmer");
        }
    });
}

fn past_cutoff(max_age_secs: Option<f64>, gate: &Gate, now: Instant) -> bool {
    max_age_secs
        .zip(gate.open_for(now))
        .is_some_and(|(max, played)| played.as_secs_f64() >= max)
}

fn past_gameplay_cutoff(max_age_secs: Option<f64>) -> bool {
    past_cutoff(max_age_secs, &GAMEPLAY, Instant::now())
}

fn skipped_look_counts(mode: TrimMode, gate: &Gate) -> bool {
    mode == TrimMode::Periodic || gate.opened()
}

fn run(cfg: TrimConfig) {
    use windows_sys::Win32::System::Threading::{
        GetCurrentThread, SetThreadPriority, THREAD_PRIORITY_LOWEST,
    };
    // SAFETY: plain priority hint on our own background trimmer thread.
    unsafe {
        let _ = SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_LOWEST);
    }
    crate::host::set_thread_eco_qos();

    let is_past_cutoff = || past_gameplay_cutoff(cfg.max_age_secs);
    let mut done = Vec::new();
    let mut look = 0u32;
    let mut total_bytes_unlocked = 0u64;
    let mut woke = false;

    while look < POST_WARMUP_LOOKS {
        if is_past_cutoff() {
            tracing::debug!(look, total_bytes_unlocked, "driver cache trimmer exited: max_age_cutoff_reached");
            return;
        }
        if !std::mem::take(&mut woke) {
            GAMEPLAY.nap(cfg.mode == TrimMode::Once, Duration::from_secs(cfg.every_secs));
        }

        if startup_deferred() {
            continue;
        }

        let mut busy_defers = 0u32;
        while crate::pipeline::make::busy()
            || (cfg.mode == TrimMode::Once && crate::pipeline::make::is_startup_held())
        {
            if is_past_cutoff() {
                return;
            }
            if busy_defers >= MAX_BUSY_DEFERS_PER_LOOK {
                break;
            }
            busy_defers += 1;
            GAMEPLAY.nap(
                cfg.mode == TrimMode::Once,
                Duration::from_secs(BUSY_DEFER_POLL_SECS),
            );
        }
        if is_past_cutoff() {
            return;
        }

        let skip_counts = skipped_look_counts(cfg.mode, &GAMEPLAY);
        if crate::pipeline::make::busy()
            || (cfg.mode == TrimMode::Once && crate::pipeline::make::is_startup_held())
        {
            if skip_counts {
                look += 1;
            }
            continue;
        }

        look += 1;
        let t0 = Instant::now();
        let Some(found) = find(&|| is_past_cutoff() || startup_deferred()) else {
            if startup_deferred() {
                look -= 1;
                continue;
            }
            return;
        };
        let views = fresh(found, &done);
        if views.is_empty() {
            if cfg.mode == TrimMode::Once && look < POST_WARMUP_LOOKS && !is_past_cutoff() {
                let extra = ONCE_EMPTY_RETRY_SECS.saturating_sub(cfg.every_secs);
                if extra > 0 {
                    woke = GAMEPLAY.nap(true, Duration::from_secs(extra));
                }
            }
            continue;
        }

        let before = working_set();
        let mut trimmed_views = Vec::with_capacity(views.len());
        let mut bytes_unlocked = 0u64;
        let mut interrupted = false;
        for &(base, len) in &views {
            let outcome = take_out_checked(base, len, Duration::from_millis(2), || {
                crate::pipeline::make::busy() || is_past_cutoff() || startup_deferred()
            });
            bytes_unlocked += outcome.bytes_unlocked;
            if outcome.completed {
                trimmed_views.push((base, len));
            } else {
                interrupted = true;
                break;
            }
        }
        let duration_ms = t0.elapsed().as_secs_f64() * 1000.0;
        total_bytes_unlocked += bytes_unlocked;

        if trimmed_views.is_empty() && bytes_unlocked == 0 {
            continue;
        }
        let after = working_set();
        done.extend(trimmed_views.iter().map(|v| v.0));
        let freed_mb = before.saturating_sub(after) >> 20;
        tracing::info!(
            look,
            views = trimmed_views.len(),
            unlocked_mb = bytes_unlocked >> 20,
            freed_mb,
            working_set_mb = after >> 20,
            duration_ms = format_args!("{duration_ms:.1}"),
            "driver cache trimmed"
        );

        if cfg.mode == TrimMode::Once && ((!interrupted && !trimmed_views.is_empty()) || is_past_cutoff()) {
            return;
        }
    }
}

fn fresh(found: Vec<(usize, usize)>, done: &[usize]) -> Vec<(usize, usize)> {
    found.into_iter().filter(|v| !done.contains(&v.0)).collect()
}

fn query(at: usize) -> Option<windows_sys::Win32::System::Memory::MEMORY_BASIC_INFORMATION> {
    use windows_sys::Win32::System::Memory::{MEMORY_BASIC_INFORMATION, VirtualQuery};
    // SAFETY: plain out-buffer filled by VirtualQuery.
    let mut m: MEMORY_BASIC_INFORMATION = unsafe { std::mem::zeroed() };
    // SAFETY: valid out pointer of exact size.
    let n = unsafe { VirtualQuery(at as *const _, &mut m, size_of_val(&m)) };
    (n != 0).then_some(m)
}

fn mapped_path(at: usize) -> Option<String> {
    use windows_sys::Win32::System::ProcessStatus::K32GetMappedFileNameW;
    use windows_sys::Win32::System::Threading::GetCurrentProcess;
    let mut name = [0u16; 1024];
    // SAFETY: querying current process into fixed UTF-16 buffer.
    let n = unsafe { K32GetMappedFileNameW(GetCurrentProcess(), at as *const _, name.as_mut_ptr(), name.len() as u32) };
    (n > 0 && (n as usize) < name.len()).then(|| String::from_utf16_lossy(&name[..n as usize]))
}

fn skip_allocation(alloc_base: usize, from: usize, stop: &dyn Fn() -> bool) -> Option<usize> {
    let mut lo = from;
    let mut step = 64usize << 10;
    let mut hi: Option<usize> = None;
    while let Some(probe) = lo.checked_add(step) {
        if stop() {
            return None;
        }
        if let Some(m) = query(probe)
            && m.AllocationBase as usize == alloc_base
        {
            lo = (m.BaseAddress as usize).saturating_add(m.RegionSize);
            step = step.saturating_mul(2).min(1usize << 30);
        } else {
            hi = Some(probe);
            break;
        }
    }
    let Some(mut hi) = hi else {
        return Some(lo);
    };
    while lo < hi {
        if stop() {
            return None;
        }
        let mid = lo + ((hi - lo) / 2);
        let aligned = mid & !(PAGE - 1);
        if aligned <= lo {
            if let Some(m) = query(lo)
                && m.AllocationBase as usize == alloc_base
            {
                lo = (m.BaseAddress as usize).saturating_add(m.RegionSize);
            }
            break;
        }
        if let Some(m) = query(aligned)
            && m.AllocationBase as usize == alloc_base
        {
            lo = (m.BaseAddress as usize).saturating_add(m.RegionSize);
        } else {
            hi = aligned;
        }
    }
    Some(lo)
}

fn view_len(base: usize, stop: &dyn Fn() -> bool) -> Option<usize> {
    let m = query(base)?;
    if m.AllocationBase as usize != base {
        return Some(0);
    }
    let end = skip_allocation(base, (m.BaseAddress as usize).saturating_add(m.RegionSize), stop)?;
    Some(end.saturating_sub(base))
}

fn find(stop: &dyn Fn() -> bool) -> Option<Vec<(usize, usize)>> {
    use windows_sys::Win32::System::Memory::MEM_MAPPED;
    const MIN_CACHE_REGION: usize = 4 << 20;
    let mut views = Vec::new();
    let mut at = 0usize;
    let mut steps = 0u32;
    while let Some(m) = query(at) {
        if stop() {
            return None;
        }
        let base = m.BaseAddress as usize;
        let mut next = base.checked_add(m.RegionSize);
        if m.Type == MEM_MAPPED {
            let alloc = m.AllocationBase as usize;
            if alloc == base {
                let len = view_len(base, stop)?;
                if len >= MIN_CACHE_REGION
                    && let Some(_path) = mapped_path(base).filter(|p| is_driver_cache(p))
                {
                    views.push((base, len));
                }
                if len > 0 {
                    next = base.checked_add(len);
                }
            } else if alloc != 0 {
                let end = skip_allocation(alloc, base.saturating_add(m.RegionSize), stop)?;
                if end > base {
                    next = Some(end);
                }
            }
        } else if !m.AllocationBase.is_null() {
            let end = skip_allocation(m.AllocationBase as usize, base.saturating_add(m.RegionSize), stop)?;
            if end > base {
                next = Some(end);
            }
        }
        steps = steps.wrapping_add(1);
        if steps.is_multiple_of(128) {
            std::thread::sleep(Duration::from_millis(1));
        }
        match next {
            Some(n) if n > at => at = n,
            _ => break,
        }
    }
    Some(views)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct TakeOutOutcome {
    completed: bool,
    bytes_unlocked: u64,
}

fn take_out_checked(
    base: usize,
    len: usize,
    pause: Duration,
    should_pause: impl Fn() -> bool,
) -> TakeOutOutcome {
    use windows_sys::Win32::System::Memory::VirtualUnlock;
    let Some(end) = base.checked_add(len) else {
        return TakeOutOutcome { completed: false, bytes_unlocked: 0 };
    };
    let mut at = base;
    let mut bytes_unlocked = 0u64;
    while at < end {
        if should_pause() {
            return TakeOutOutcome { completed: false, bytes_unlocked };
        }
        let n = PIECE.min(end - at);
        // SAFETY: unlocked mapped view of our own process; VirtualUnlock returns
        // ERROR_NOT_LOCKED while moving clean pages out of the working set.
        unsafe { VirtualUnlock(at as *const _, n) };
        at += n;
        bytes_unlocked += n as u64;
        if !pause.is_zero() {
            std::thread::sleep(pause);
        }
    }
    TakeOutOutcome { completed: true, bytes_unlocked }
}

fn working_set() -> u64 {
    use windows_sys::Win32::System::ProcessStatus::{
        K32GetProcessMemoryInfo, PROCESS_MEMORY_COUNTERS,
    };
    use windows_sys::Win32::System::Threading::GetCurrentProcess;
    let mut c = PROCESS_MEMORY_COUNTERS {
        cb: size_of::<PROCESS_MEMORY_COUNTERS>() as u32,
        ..Default::default()
    };
    // SAFETY: valid struct of its own size.
    let ok = unsafe { K32GetProcessMemoryInfo(GetCurrentProcess(), &mut c, c.cb) };
    if ok != 0 { c.WorkingSetSize as u64 } else { 0 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_defaults_to_once_with_cutoff() {
        assert_eq!(
            parse_config(None, None),
            Some(TrimConfig {
                mode: TrimMode::Once,
                every_secs: DEFAULT_ONCE_POLL_SECS,
                max_age_secs: Some(DEFAULT_MAX_AGE_SECS),
            })
        );
        assert_eq!(parse_config(Some("0"), None), None);
        assert_eq!(parse_config(Some("off"), None), None);
        assert_eq!(
            parse_config(Some("60"), None),
            Some(TrimConfig {
                mode: TrimMode::Periodic,
                every_secs: 60,
                max_age_secs: None,
            })
        );
    }

    #[test]
    fn defer_for_startup_only_on_low_ram() {
        assert!(!defer_for_startup(Some(32), true, None, 0));
        assert!(defer_for_startup(Some(16), true, None, 0));
        assert!(defer_for_startup(Some(16), false, Some(Duration::from_secs(5)), 200));
        assert!(!defer_for_startup(Some(16), false, Some(Duration::from_secs(20)), 200));
    }
}
