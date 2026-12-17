//! Off-thread ordered execution of D3D12 host queue calls (`ExecuteCommandLists`,
//! `Signal`, `Wait`, `UpdateTileMappings`, and card-clock tracking).
//!
//! Asynchronous submissions (`Host::submit` with `late = true`) open a [`Section`] so
//! all host queue calls within the submission are pushed in exact order onto a single
//! `victory-card-calls` worker thread without stalling the submitting thread inside the
//! GPU driver. Synchronous paths, frame presentation, mip readbacks, and tile/relay
//! operations drain the FIFO whenever queue work must be observed directly.

mod fifo;

use std::cell::Cell;
use std::sync::atomic::{AtomicU64, Ordering};

use super::*;

const MOST: usize = 4096;

fn spin() -> std::time::Duration {
    static SPIN: OnceLock<std::time::Duration> = OnceLock::new();
    *SPIN.get_or_init(|| spin_from(std::env::var("VICTORY_SUBMIT_THREAD_SPIN_US").ok().as_deref()))
}

fn spin_from(value: Option<&str>) -> std::time::Duration {
    let us = value.and_then(|v| v.trim().parse::<u64>().ok()).unwrap_or(15).min(1_000);
    std::time::Duration::from_micros(us)
}

fn asked(value: Option<&std::ffi::OsStr>) -> bool {
    let Some(v) = value.and_then(|s| s.to_str()) else {
        return true;
    };
    !matches!(v.trim().to_ascii_lowercase().as_str(), "0" | "off" | "false" | "no")
}

/// Whether asynchronous submissions enqueue D3D12 queue calls onto `victory-card-calls`.
pub(crate) fn on() -> bool {
    #[cfg(test)]
    match FORCED.load(Ordering::Relaxed) {
        1 => return true,
        2 => return false,
        _ => {}
    }
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let asked = asked(std::env::var_os("VICTORY_SUBMIT_THREAD").as_deref());
        let timed = crate::cardzones::times();
        let on = asked && !timed;
        tracing::info!(
            target: "victory_gpu::host",
            on,
            asked,
            spin_us = spin().as_micros() as u64,
            "submissions: the calls of the title's submissions to the card's queues are made on a thread of their own, \
             in order, everything they read prepared before on the title's thread (VICTORY_SUBMIT_THREAD=0: on the \
             title's thread, as before; off while lists take the card's times)"
        );
        on
    })
}

#[cfg(test)]
pub(super) static FORCED: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(0);

#[cfg(test)]
pub(super) static SLOW_US: AtomicU64 = AtomicU64::new(0);

thread_local! {
    static SECTIONS: Cell<u32> = const { Cell::new(0) };
    static RUNNER: Cell<bool> = const { Cell::new(false) };
}

static LINE: fifo::Line<Call> = fifo::Line::new(MOST);

/// Scoped guard enabling ordered queue-call offloading on the current thread.
pub(super) struct Section {
    open: bool,
}

impl Section {
    /// Opens an off-thread call section when `wanted` and [`on`] are true, or drains pending calls otherwise.
    pub(super) fn enter(wanted: bool, why: Why) -> Section {
        if wanted && on() && !RUNNER.get() {
            started();
            SECTIONS.set(SECTIONS.get() + 1);
            Section { open: true }
        } else {
            if !lining() {
                drain(why);
            }
            Section { open: false }
        }
    }
}

impl Drop for Section {
    fn drop(&mut self) {
        if self.open {
            SECTIONS.set(SECTIONS.get().saturating_sub(1));
        }
    }
}

/// Returns true when the current thread is inside an active [`Section`].
pub(super) fn lining() -> bool {
    SECTIONS.get() > 0 && !RUNNER.get()
}

/// Reason a thread drained pending off-thread queue calls.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Why {
    Present = 0,
    Submission = 1,
    ReadNow = 2,
    Own = 3,
    Relay = 4,
    #[allow(dead_code)]
    Exit = 5,
    Call = 6,
}

const WHYS: usize = 7;

static DRAINS: [[AtomicU64; 2]; WHYS] = [const { [const { AtomicU64::new(0) }; 2] }; WHYS];

/// Waits until all queue calls queued before this point have executed on the worker thread.
pub(super) fn drain(why: Why) {
    if RUNNER.get() {
        return;
    }
    if let Some(waited) = LINE.drain() {
        let slot = &DRAINS[why as usize];
        slot[0].fetch_add(1, Ordering::Relaxed);
        slot[1].fetch_add(waited.as_micros() as u64, Ordering::Relaxed);
    }
}

/// Deferred D3D12 host queue operation executed in strict FIFO order.
pub(super) enum Call {
    Lists { queue: usize, lists: Vec<Option<ID3D12CommandList>> },
    One { on: ID3D12CommandQueue, list: ID3D12CommandList },
    Signal { on: ID3D12CommandQueue, fence: ID3D12Fence, value: u64, failed: &'static str },
    Wait { on: ID3D12CommandQueue, fence: ID3D12Fence, value: u64, failed: &'static str },
    ClockWait { queue: usize, value: u64 },
    CardSent(usize),
    Tiles(Box<dyn FnOnce(&ID3D12CommandQueue) + Send>),
}

// SAFETY: Every D3D12 object and boxed closure carried by `Call` is free-threaded or explicitly `Send`.
unsafe impl Send for Call {}

impl Call {
    fn run(self, host: &Host) {
        match self {
            Call::Lists { queue, lists } => {
                host.execute_lists_now(queue, &lists);
            }
            Call::One { on, list } => {
                let one = [Some(list)];
                // SAFETY: `on` is a valid host queue and `list` is a closed command list kept alive until fence landing.
                unsafe { on.ExecuteCommandLists(&one) };
            }
            Call::Signal { on, fence, value, failed } => {
                // SAFETY: `on` and `fence` belong to the same device and `value` is monotonically ordered.
                if let Err(e) = unsafe { on.Signal(&fence, value) } {
                    fail(format_args!("{failed} ({e})"));
                }
            }
            Call::Wait { on, fence, value, failed } => {
                // SAFETY: `on` and `fence` belong to the same device and `fence` is signalled up to `value`.
                if let Err(e) = unsafe { on.Wait(&fence, value) } {
                    fail(format_args!("{failed} ({e})"));
                }
            }
            Call::ClockWait { queue, value } => host.clock_wait(queue, value),
            Call::CardSent(queue) => host.card_sent_now(queue),
            Call::Tiles(send) => {
                crate::submitzones::host(|| send(&host.queues[crate::queues::GRAPHICS]));
            }
        }
    }
}

/// Enqueues `call` when inside a [`Section`], or drains prior work and runs it inline.
pub(super) fn put(host: &Host, call: Call) {
    if lining() {
        line_up(call);
    } else {
        drain(Why::Call);
        call.run(host);
    }
}

/// Enqueues `on.Signal(fence, value)` when inside a [`Section`], or drains prior work and signals inline.
pub(super) fn signal(
    on: &ID3D12CommandQueue,
    fence: &ID3D12Fence,
    value: u64,
    failed: &'static str,
) -> windows::core::Result<()> {
    if lining() {
        line_up(Call::Signal { on: on.clone(), fence: fence.clone(), value, failed });
        return Ok(());
    }
    drain(Why::Call);
    // SAFETY: `on` and `fence` belong to this device and previous deferred calls have drained.
    unsafe { on.Signal(fence, value) }
}

/// Enqueues `on.Wait(fence, value)` when inside a [`Section`], or drains prior work and waits inline.
pub(super) fn wait(
    host: &Host,
    on: &ID3D12CommandQueue,
    fence: &ID3D12Fence,
    value: u64,
    failed: &'static str,
) {
    put(host, Call::Wait { on: on.clone(), fence: fence.clone(), value, failed });
}

fn line_up(call: Call) {
    started();
    let waited = LINE.put(call);
    LINED.fetch_add(1, Ordering::Relaxed);
    if !waited.is_zero() {
        ROOM[0].fetch_add(1, Ordering::Relaxed);
        ROOM[1].fetch_add(waited.as_micros() as u64, Ordering::Relaxed);
    }
}

static LINED: AtomicU64 = AtomicU64::new(0);
static RUNS: [AtomicU64; 4] = [const { AtomicU64::new(0) }; 4];
static ROOM: [AtomicU64; 2] = [const { AtomicU64::new(0) }; 2];

fn started() {
    static STARTED: std::sync::Once = std::sync::Once::new();
    STARTED.call_once(|| {
        if let Err(e) = std::thread::Builder::new().name("victory-card-calls".into()).spawn(run_line) {
            fail(format_args!("no thread to make the submissions' calls to the card's queues: {e}"));
        }
    });
}

fn run_line() {
    RUNNER.set(true);
    frame_thread();
    elevate_submit_thread();
    let mut batch: Vec<(Call, std::time::Instant)> = Vec::with_capacity(64);
    loop {
        LINE.take(&mut batch, spin());
        let Some(host) = host() else {
            fail(format_args!("the submissions' calls to the card's queues have no device"));
        };
        let began = std::time::Instant::now();
        let n = batch.len();
        let (mut lag, mut longest) = (0u64, 0u64);
        for (call, at) in batch.drain(..) {
            let waited = began.saturating_duration_since(at).as_micros() as u64;
            lag += waited;
            longest = longest.max(waited);
            #[cfg(test)]
            std::thread::sleep(std::time::Duration::from_micros(SLOW_US.load(Ordering::Relaxed)));
            if let Err(panic) = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| call.run(host))) {
                let what = panic
                    .downcast_ref::<&str>()
                    .map(|s| (*s).to_owned())
                    .or_else(|| panic.downcast_ref::<String>().cloned())
                    .unwrap_or_default();
                fail(format_args!("a call to the card's queues failed on their thread: {what}"));
            }
        }
        RUNS[0].fetch_add(1, Ordering::Relaxed);
        RUNS[1].fetch_add(began.elapsed().as_micros() as u64, Ordering::Relaxed);
        RUNS[2].fetch_add(lag, Ordering::Relaxed);
        RUNS[3].fetch_max(longest, Ordering::Relaxed);
        LINE.ran(n);
    }
}

/// Logs per-frame call offloading throughput, thread busy time, and drain stalls.
pub(crate) fn line(frames: f64) {
    let lined = LINED.swap(0, Ordering::Relaxed);
    let runs = RUNS.each_ref().map(|c| c.swap(0, Ordering::Relaxed));
    let room = ROOM.each_ref().map(|c| c.swap(0, Ordering::Relaxed));
    let drains: [[u64; 2]; WHYS] = std::array::from_fn(|w| DRAINS[w].each_ref().map(|c| c.swap(0, Ordering::Relaxed)));
    let deepest = LINE.deepest();
    if lined == 0 && drains.iter().all(|d| d[0] == 0) {
        return;
    }
    let f = frames.max(1.0);
    let per = |v: u64| v as f64 / f;
    let ms = |v: u64| v as f64 / 1e3 / f;
    let d = |w: Why| (per(drains[w as usize][0]), ms(drains[w as usize][1]));
    let (present, submission, read_now, own, relay, exit, call) =
        (d(Why::Present), d(Why::Submission), d(Why::ReadNow), d(Why::Own), d(Why::Relay), d(Why::Exit), d(Why::Call));
    tracing::info!(
        target: "victory_gpu::host",
        "the card's calls on a thread of their own (VICTORY_SUBMIT_THREAD) per frame over {f:.0} frames: {:.1} calls \
         lined, run in {:.1} batches, the thread busy {:.3} ms, a call run {:.3} ms after its lining on average \
         (longest {:.3} ms), the line {deepest} deep at most; drains that waited (ms): at the present {:.2} ({:.3}), \
         submissions calling the queues {:.2} ({:.3}), mip read backs {:.2} ({:.3}), own lists {:.2} ({:.3}), the \
         landing's fetches {:.2} ({:.3}), the exit {:.2} ({:.3}), other calls {:.2} ({:.3}); waits for room {:.2} \
         ({:.3})",
        per(lined),
        per(runs[0]),
        ms(runs[1]),
        if lined > 0 { runs[2] as f64 / 1e3 / lined as f64 } else { 0.0 },
        runs[3] as f64 / 1e3,
        present.0,
        present.1,
        submission.0,
        submission.1,
        read_now.0,
        read_now.1,
        own.0,
        own.1,
        relay.0,
        relay.1,
        exit.0,
        exit.1,
        call.0,
        call.1,
        per(room[0]),
        ms(room[1]),
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spin_from_parses_and_clamps_budget() {
        assert_eq!(spin_from(None), std::time::Duration::from_micros(15));
        assert_eq!(spin_from(Some("0")), std::time::Duration::ZERO);
        assert_eq!(spin_from(Some(" 42 ")), std::time::Duration::from_micros(42));
        assert_eq!(spin_from(Some("99999")), std::time::Duration::from_micros(1_000));
        assert_eq!(spin_from(Some("bad")), std::time::Duration::from_micros(15));
    }

    #[test]
    fn submit_thread_asked_defaults_on_and_honors_off() {
        use std::ffi::OsStr;
        assert!(asked(None));
        assert!(asked(Some(OsStr::new("1"))));
        assert!(!asked(Some(OsStr::new("0"))));
        assert!(!asked(Some(OsStr::new("off"))));
        assert!(!asked(Some(OsStr::new("FALSE"))));
        assert!(!asked(Some(OsStr::new("no"))));
    }

    #[test]
    fn fifo_line_preserves_order_and_drains() {
        let line: fifo::Line<usize> = fifo::Line::new(4);
        assert_eq!(line.put(10), std::time::Duration::ZERO);
        assert_eq!(line.put(20), std::time::Duration::ZERO);
        assert_eq!(line.put_count(), 2);
        assert_eq!(line.done_count(), 0);
        let mut batch = Vec::new();
        line.take(&mut batch, std::time::Duration::ZERO);
        let values: Vec<usize> = batch.drain(..).map(|(v, _)| v).collect();
        assert_eq!(values, [10, 20]);
        line.ran(2);
        assert_eq!(line.done_count(), 2);
        assert!(line.drain().is_none());
        assert_eq!(line.deepest(), 2);
    }

    #[test]
    fn forced_section_toggles_lining_reentrantly() {
        let prev = FORCED.swap(1, Ordering::Relaxed);
        assert!(!lining());
        {
            let _outer = Section { open: true };
            SECTIONS.set(SECTIONS.get() + 1);
            assert!(lining());
            {
                let _inner = Section { open: true };
                SECTIONS.set(SECTIONS.get() + 1);
                assert!(lining());
            }
            assert!(lining());
        }
        assert!(!lining());
        FORCED.store(prev, Ordering::Relaxed);
    }
}

