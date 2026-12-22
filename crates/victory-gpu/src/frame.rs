//! Frame pacing: the title sets a frame interval and waits for each frame
//! to begin. Ours is a clock started by the first interval set, ticking
//! once per interval; the token is the frame number. Each event kind
//! (origin, vblank, flip) happens once per tick, so two waits for the same
//! kind never end on the same tick: the title polls the origin
//! with "token on time-out" (starting its next frame at once) and is paced
//! by a blocking wait for the flip before each present.
//!
//! shortcut: event offsets are ignored (every event is at the tick); tie
//! the clock to presentation if a title paces by them.
#![allow(clippy::not_unsafe_ptr_arg_deref)]

use std::sync::{Arc, Mutex, OnceLock};
use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};
use std::time::{Duration, Instant};

use crate::object::{HRESULT, S_FALSE, S_OK, This};

mod framepace;

/// What a wait returns when its time is up first.
const TIMEOUT: HRESULT = S_FALSE;
/// The frame-origin event: the one that starts frames and makes tokens.
const ORIGIN: u32 = 0;
/// Only this event is the blocking flip before Present.
const FLIP: u32 = 2;
/// Make the frame's token even if the wait times out (the title starts the
/// frame early).
const TOKEN_ON_TIMEOUT: u32 = 2;
const SIXTIETH: Duration = Duration::from_micros(16_667);
/// Final spin-wait margin before a frame-wait deadline (`1.5 ms`), absorbing
/// Windows `sleep()` timer overshoot (~0.5–1.5 ms) for smooth 30/40/60 FPS cap
/// frame pacing.
const SPIN_MARGIN: Duration = Duration::from_micros(1500);
/// Final spin when reusing a Windows high-resolution waitable timer.
const TIMER_MARGIN: Duration = Duration::from_micros(600);

#[cfg(any(windows, test))]
fn timer_request(coarse: Duration) -> Option<(i64, u32)> {
    let ticks = i64::try_from(coarse.as_nanos().div_ceil(100)).ok()?;
    let timeout = u32::try_from(coarse.as_millis()).ok()?.checked_add(50)?;
    (ticks != 0 && timeout != u32::MAX).then_some((-ticks, timeout))
}

#[cfg(windows)]
mod waitable {
    use super::*;
    use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
    use windows_sys::Win32::Foundation::{WAIT_FAILED, WAIT_OBJECT_0, WAIT_TIMEOUT};
    use windows_sys::Win32::System::Threading::{
        CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, CreateWaitableTimerExW, SYNCHRONIZATION_SYNCHRONIZE,
        SetWaitableTimer, TIMER_MODIFY_STATE, WaitForSingleObject,
    };

    thread_local! {
        static TIMER: Option<OwnedHandle> = open();
    }

    pub(super) fn enabled() -> bool {
        static ENABLED: OnceLock<bool> = OnceLock::new();
        *ENABLED.get_or_init(|| {
            let on = !std::env::var("VICTORY_FRAME_WAITABLE_TIMER").ok().is_some_and(|v| {
                matches!(v.trim().to_ascii_lowercase().as_str(), "0" | "off" | "false" | "no")
            });
            tracing::info!(
                on,
                spin_us = TIMER_MARGIN.as_micros() as u64,
                "frame pacing: per-thread high-res waitable timers (VICTORY_FRAME_WAITABLE_TIMER)"
            );
            on
        })
    }

    fn open() -> Option<OwnedHandle> {
        // SAFETY: unnamed, auto-reset timer with default security attributes.
        let raw = unsafe {
            CreateWaitableTimerExW(
                std::ptr::null(),
                std::ptr::null(),
                CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,
                TIMER_MODIFY_STATE | SYNCHRONIZATION_SYNCHRONIZE,
            )
        };
        if raw.is_null() {
            return None;
        }
        // SAFETY: this fresh handle has a single owner and closes at TLS teardown.
        Some(unsafe { OwnedHandle::from_raw_handle(raw) })
    }

    pub(super) fn sleep_until(wake: Instant) -> bool {
        let result = TIMER
            .try_with(|timer| {
                let Some(timer) = timer else {
                    return WAIT_FAILED;
                };
                let coarse = wake.saturating_duration_since(Instant::now());
                if coarse.is_zero() {
                    return WAIT_OBJECT_0;
                }
                let Some((due, timeout)) = timer_request(coarse) else {
                    return WAIT_FAILED;
                };
                let handle = timer.as_raw_handle();
                // SAFETY: private live handle; kernel copies `due` synchronously.
                unsafe {
                    if SetWaitableTimer(handle, &due, 0, None, std::ptr::null(), 0) == 0 {
                        return WAIT_FAILED;
                    }
                    WaitForSingleObject(handle, timeout)
                }
            })
            .unwrap_or(WAIT_FAILED);
        if result == WAIT_TIMEOUT {
            static TIMEOUT_WARN: std::sync::Once = std::sync::Once::new();
            TIMEOUT_WARN.call_once(|| {
                tracing::warn!("frame pacing: waitable timer guard timed out, using fallback sleep")
            });
        } else if result != WAIT_OBJECT_0 {
            static WARN: std::sync::Once = std::sync::Once::new();
            WARN.call_once(|| {
                tracing::warn!("frame pacing: waitable timer unavailable or failed, using fallback sleep")
            });
        }
        result == WAIT_OBJECT_0
    }
}

fn sleep_spin_split(wait: Duration) -> (Duration, Duration) {
    if wait.is_zero() {
        return (Duration::ZERO, Duration::ZERO);
    }
    if wait > SPIN_MARGIN {
        (wait - SPIN_MARGIN, SPIN_MARGIN)
    } else {
        (Duration::ZERO, wait)
    }
}

fn sleep_then_spin(wait: Duration) {
    if wait.is_zero() {
        return;
    }
    let Some(deadline) = Instant::now().checked_add(wait) else {
        return;
    };
    #[cfg(windows)]
    if waitable::enabled() {
        let began = Instant::now();
        let waited_ok = deadline.saturating_duration_since(began) <= TIMER_MARGIN
            || waitable::sleep_until(deadline - TIMER_MARGIN);
        if waited_ok {
            while Instant::now() < deadline {
                std::hint::spin_loop();
            }
            return;
        }
        let rem = deadline.saturating_duration_since(Instant::now());
        let (coarse, _) = sleep_spin_split(rem);
        if !coarse.is_zero() {
            std::thread::sleep(coarse);
        }
        while Instant::now() < deadline {
            std::hint::spin_loop();
        }
        return;
    }
    let (coarse, _) = sleep_spin_split(wait);
    if !coarse.is_zero() {
        std::thread::sleep(coarse);
    }
    while Instant::now() < deadline {
        std::hint::spin_loop();
    }
}

static PACED_US: AtomicU64 = AtomicU64::new(0);
static INTERVAL_US: AtomicU32 = AtomicU32::new(0);

/// Returns and clears the frame-cap wait accumulated since the last present.
pub(crate) fn take_paced_us() -> u64 {
    PACED_US.swap(0, Ordering::Relaxed)
}

/// Effective base frame interval at the last wait (0 before the first).
#[allow(dead_code)]
pub(crate) fn interval_us() -> u32 {
    INTERVAL_US.load(Ordering::Relaxed)
}

/// Whether the adaptive blocking-flip controller is currently holding frames.
#[allow(dead_code)]
pub(crate) fn adaptive_holding() -> bool {
    framepace::ADAPTIVE_HOLDING.load(Ordering::Relaxed)
}

struct Clock {
    start: Instant,
    interval: Duration,
    /// The tick number at `start` (ticks go on across interval changes).
    first: u64,
    /// Adaptive blocking-flip controller for this interval (discarded on cap change or FG).
    pacer: Option<Arc<Mutex<framepace::Pacer>>>,
}

static CLOCK: Mutex<Option<Clock>> = Mutex::new(None);
static FRAME: AtomicU64 = AtomicU64::new(0);

fn clock() -> std::sync::MutexGuard<'static, Option<Clock>> {
    CLOCK.lock().unwrap_or_else(|e| e.into_inner())
}

/// Device method: a frame every `length` microseconds. The period is how
/// many intervals a frame may take to reach the display (pipeline depth),
/// not part of the rate.
pub(crate) extern "system" fn set_interval(
    _: This,
    _output: This,
    length: u32,
    _period: u32,
    _flags: u32,
) -> HRESULT {
    let interval = match length {
        0 => SIXTIETH,
        us => Duration::from_micros(u64::from(us)),
    };
    tracing::info!(?interval, "frame interval: asked by the title");
    // A new interval starts from now, after the last tick handed out.
    let first = LAST
        .iter()
        .map(|t| t.load(Ordering::Relaxed))
        .max()
        .unwrap_or(0);
    framepace::ADAPTIVE_HOLDING.store(false, Ordering::Relaxed);
    *clock() = Some(Clock {
        start: Instant::now(),
        interval,
        first,
        pacer: None,
    });
    S_OK
}

/// Device method: events are scheduled at every tick.
pub(crate) extern "system" fn schedule(
    _: This,
    _kind: u32,
    _offset: u32,
    _list: *const u8,
    _flags: u32,
) -> HRESULT {
    S_OK
}

/// Frames begun so far (frame waits that ended).
pub fn current() -> u64 {
    FRAME.load(Ordering::Relaxed)
}

/// Per event kind (origin, vblank, flip and later kinds): the last tick a
/// wait for it ended on.
static LAST: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];

fn last(kind: u32) -> &'static AtomicU64 {
    &LAST[(kind as usize).min(LAST.len() - 1)]
}

fn parse_flip_rebase(value: Option<&str>) -> bool {
    !value.is_some_and(|v| {
        let v = v.trim();
        v == "0" || v.eq_ignore_ascii_case("off") || v.eq_ignore_ascii_case("false") || v.eq_ignore_ascii_case("no")
    })
}

fn flip_rebase() -> bool {
    static ENABLED: OnceLock<bool> = OnceLock::new();
    *ENABLED.get_or_init(|| parse_flip_rebase(std::env::var("VICTORY_FLIP_REBASE").ok().as_deref()))
}

fn parse_catch_up(value: Option<&str>) -> bool {
    value.is_some_and(|v| v.trim() == "1")
}

fn catch_up() -> bool {
    static ENABLED: OnceLock<bool> = OnceLock::new();
    *ENABLED.get_or_init(|| {
        let enabled = parse_catch_up(std::env::var("VICTORY_FRAME_CATCH_UP").ok().as_deref());
        if enabled {
            tracing::info!("frame pacing: VICTORY_FRAME_CATCH_UP=1, short waits can take the latest missed tick");
        }
        enabled
    })
}

/// The next tick after now and after the last one a wait for `kind` ended
/// on (an event happens once per tick: a wait woken a little early must not
/// let the next one end on the same tick), and how long until it.
fn next_tick(kind: u32) -> (u64, Duration, Duration, Instant, Option<Arc<Mutex<framepace::Pacer>>>) {
    let now = Instant::now();
    let mut clock = clock();
    let c = clock.get_or_insert_with(|| Clock {
        start: now,
        interval: SIXTIETH,
        first: 0,
        pacer: None,
    });
    let elapsed = now.saturating_duration_since(c.start).as_nanos();
    let interval = c.interval;
    INTERVAL_US.store(interval.as_micros().min(u32::MAX as u128) as u32, Ordering::Relaxed);
    let interval_ns = interval.as_nanos().max(1);
    let tick =
        (c.first + (elapsed / interval_ns + 1) as u64).max(last(kind).load(Ordering::Relaxed) + 1);
    let at = u128::from(tick - c.first) * interval_ns;
    // Yield adaptive flip pacing while frame generation (native or Streamline) owns presentation.
    let generating = crate::dlssfg::running().is_some()
        || (crate::slfg::live() && crate::dlssfg::asked_count() != 0);
    let pacer = if kind == FLIP && !generating && framepace::enabled() {
        Some(Arc::clone(c.pacer.get_or_insert_with(Default::default)))
    } else if kind == FLIP {
        c.pacer = None;
        framepace::ADAPTIVE_HOLDING.store(false, Ordering::Relaxed);
        None
    } else {
        None
    };
    (
        tick,
        Duration::from_nanos(at.saturating_sub(elapsed) as u64),
        interval,
        now,
        pacer,
    )
}
/// Device method: blocks until the next tick (or the time-out); an origin
/// wait then hands out the new frame's token. Other events keep the token
/// the title passes. Ticks are absolute (start plus whole intervals), so
/// lateness never accumulates.
pub(crate) extern "system" fn wait(
    _: This,
    kind: u32,
    timeout_ms: u32,
    _list: *const u8,
    flags: u32,
    token: *mut u64,
) -> HRESULT {
    victory_tracy::title_thread_name("title: waits for frame events");
    let _zones = crate::submitzones::enter(crate::submitzones::Place::FrameWait);
    let origin = kind == ORIGIN;
    let (mut tick, mut wait, interval, now, pacer) = next_tick(kind);
    let limit = Duration::from_millis(u64::from(timeout_ms));
    let poll = limit < interval;
    // A poll: its time is up before the clock's next tick can come.
    let _timed = crate::framewaits::call(if poll {
        crate::framewaits::Call::EventPoll
    } else {
        crate::framewaits::Call::EventWait
    });
    if tick > last(kind).load(Ordering::Relaxed) + 1 && (catch_up() || limit >= wait) {
        tick -= 1;
        wait = Duration::ZERO;
        if flip_rebase() && !poll {
            let mut clock = clock();
            if let Some(c) = clock.as_mut() {
                c.start = now;
                c.first = tick;
            }
        }
    }
    let adaptive_pacer = if kind == FLIP && !poll { pacer } else { None };
    if let Some(p) = &adaptive_pacer {
        let title_us = interval.as_micros().min(u32::MAX as u128) as u32;
        if let Some(extra) = p.lock().unwrap_or_else(|e| e.into_inner()).arrived(now, title_us) {
            wait = wait.max(extra);
        }
    }
    let slept_us = wait.min(limit).as_micros() as u64;
    crate::framewaits::slept(slept_us);
    PACED_US.fetch_add(slept_us, Ordering::Relaxed);
    if !origin && !poll && !wait.is_zero() {
        crate::reflex::submit_end_before_pace();
    }
    let hr = if wait > limit {
        sleep_then_spin(limit);
        TIMEOUT
    } else {
        sleep_then_spin(wait);
        last(kind).fetch_max(tick, Ordering::Relaxed);
        S_OK
    };
    if let Some(p) = &adaptive_pacer
        && hr == S_OK
    {
        let mut pacer = p.lock().unwrap_or_else(|e| e.into_inner());
        pacer.released(Instant::now());
        framepace::ADAPTIVE_HOLDING.store(pacer.holding(), Ordering::Relaxed);
    }
    #[cfg(feature = "diagnostics")]
    {
        use crate::copystat::{C, add};
        add(C::PaceWaits, 1);
        add(C::PaceUs, wait.min(limit).as_micros() as u64);
    }
    // A frame begun on a time-out takes no tick: its flip still does.
    if origin && (hr == S_OK || flags & TOKEN_ON_TIMEOUT != 0) {
        // Tokens count frames (consecutive), not ticks.
        let frame = FRAME.fetch_add(1, Ordering::Relaxed) + 1;
        // The title's frame as it begins one: the origin event's new token.
        victory_tracy::frame_mark_named!("title frame (origin event)");
        crate::host::tick();
        crate::stall::start();
        crate::reflex::submit_begin();
        if !token.is_null() {
            // SAFETY: checked non-null; the title passes its token.
            unsafe { token.write(frame) };
        }
    }
    #[cfg(feature = "diagnostics")]
    tracing::trace!(
        kind,
        timeout_ms,
        flags,
        hr,
        tick,
        wait_us = wait.as_micros() as u64,
        frame = current(),
        "frame wait: returned"
    );
    hr
}

/// Device method: no statistics are kept, so none are returned.
pub(crate) extern "system" fn statistics(
    _: This,
    _token: u64,
    _kinds: u32,
    count: *mut u32,
    _out: *mut u8,
) -> HRESULT {
    if !count.is_null() {
        // SAFETY: checked non-null.
        unsafe { count.write(0) };
    }
    S_OK
}
