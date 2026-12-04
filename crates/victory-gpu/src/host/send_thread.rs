//! `VICTORY_SEND_THREAD=1`: moves `ExecuteCommandLists` and `Signal` for
//! `late()` submissions off `victory-submit` onto a dedicated `victory-send`
//! thread.
//!
//! Order & lock rules:
//! 1. By the time a job is handed over, all CPU-side copies and snapshots are
//!    frozen and the command lists are closed; the send thread only calls
//!    `ExecuteCommandLists`, `Signal`, `SUBMITTED_FENCE`, `awake::sent`,
//!    `timeline::sent`, and `card_sent`.
//! 2. `*submitted` is reserved by the submitting thread before handing over, and
//!    every `Job` signals its reserved fence (even after a panic) so waiters
//!    never hang.
//! 3. Any path that submits directly on `Host::queue` (`card_before`, sync
//!    fetch, `!late` submit), presents on `SwapChain`, or waits via
//!    `SUBMITTED_FENCE` (`FastCopy`) calls [`wait_idle`] first.
//! 4. `victory-send` never acquires `QUEUE_ORDER`, submission locks, `LINE`,
//!    `FAST_COPY`, or touches title RAM (`gpu_owned`), so [`wait_idle`] cannot
//!    deadlock under any caller lock.

use std::collections::VecDeque;
use std::panic::AssertUnwindSafe;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Condvar, Mutex, OnceLock};
use std::time::Instant;

use super::*;

/// Whether `late()` submissions are handed over to [`hand_over`]'s thread
/// (`VICTORY_SEND_THREAD=1`).
pub(super) fn on() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| late() && std::env::var("VICTORY_SEND_THREAD").as_deref() == Ok("1"))
}

/// Tail of a `late()` submission: closed command lists and the fence to signal.
pub(super) struct Job {
    lists: Vec<Option<ID3D12CommandList>>,
    cuts: Vec<usize>,
    fence: u64,
    sent_as: u64,
    twin_needed: u64,
    signalled: bool,
    #[cfg(feature = "diagnostics")]
    timeline: Option<(u64, Option<usize>, bool)>,
}

// SAFETY: closed D3D12 command lists are free-threaded once closed.
unsafe impl Send for Job {}

impl Job {
    pub(super) fn new(
        lists: Vec<Option<ID3D12CommandList>>,
        cuts: Vec<usize>,
        fence: u64,
        sent_as: u64,
        twin_needed: u64,
    ) -> Job {
        Job {
            lists,
            cuts,
            fence,
            sent_as,
            twin_needed,
            signalled: false,
            #[cfg(feature = "diagnostics")]
            timeline: None,
        }
    }

    #[cfg(feature = "diagnostics")]
    pub(super) fn timed(mut self, ticks: u64, stamp: Option<usize>, compute: bool) -> Job {
        self.timeline = Some((ticks, stamp, compute));
        self
    }

    /// Executes the closed lists in `cuts` order and signals `self.fence`.
    pub(super) fn run(&mut self, host: &Host) -> windows::core::Result<()> {
        crate::heap_twin::sync(self.twin_needed);
        // SAFETY: closed lists; `self.fence` was reserved for this submission.
        let signal = unsafe {
            let mut from = 0;
            for to in self.cuts.iter().copied().chain([self.lists.len()]) {
                host.queue.ExecuteCommandLists(&self.lists[from..to]);
                from = to;
            }
            host.queue.Signal(&host.fence, self.fence)
        };
        if signal.is_ok() {
            super::SUBMITTED_FENCE.fetch_max(self.fence, Ordering::Release);
        }
        self.signalled = true;
        awake::sent(&host.device);
        #[cfg(feature = "diagnostics")]
        if let Some((ticks, stamp, compute)) = self.timeline {
            crate::timeline::sent(ticks, self.fence, stamp, compute);
        }
        host.card_sent();
        signal
    }
}

struct State {
    jobs: VecDeque<Job>,
    handed: u64,
    done: u64,
}

static STATE: Mutex<State> = Mutex::new(State {
    jobs: VecDeque::new(),
    handed: 0,
    done: 0,
});
static WORK: Condvar = Condvar::new();
static IDLE: Condvar = Condvar::new();

/// `[jobs, run_ns, waits, wait_ns, out_of_order]`
static STATS: [AtomicU64; 5] = [const { AtomicU64::new(0) }; 5];

/// Queues `job` for `victory-send`, spawning the thread on first use.
/// Returns `Err(job)` if spawning fails so the caller runs it inline.
pub(super) fn hand_over(job: Job) -> Result<(), Job> {
    static STARTED: OnceLock<bool> = OnceLock::new();
    let started = *STARTED.get_or_init(|| {
        match std::thread::Builder::new()
            .name("victory-send".into())
            .spawn(worker)
        {
            Ok(_) => {
                tracing::info!("submissions sent ahead are sent by a thread of their own (VICTORY_SEND_THREAD=1)");
                true
            }
            Err(e) => {
                tracing::warn!(
                    error = %e,
                    "no thread to send submissions with: they are sent by the submitting thread (VICTORY_SEND_THREAD=1)"
                );
                false
            }
        }
    });
    if !started {
        return Err(job);
    }
    let mut state = STATE.lock().unwrap_or_else(|e| e.into_inner());
    state.jobs.push_back(job);
    state.handed += 1;
    drop(state);
    WORK.notify_one();
    Ok(())
}

/// Waits until every handed-over job has finished executing and signalling.
pub(super) fn wait_idle() {
    let mut state = STATE.lock().unwrap_or_else(|e| e.into_inner());
    if state.handed == state.done {
        return;
    }
    let began = Instant::now();
    while state.handed != state.done {
        state = IDLE.wait(state).unwrap_or_else(|e| e.into_inner());
    }
    drop(state);
    STATS[2].fetch_add(1, Ordering::Relaxed);
    STATS[3].fetch_add(began.elapsed().as_nanos() as u64, Ordering::Relaxed);
}

fn in_order(last: &mut (u64, u64), fence: u64, sent_as: u64) -> bool {
    let ok = fence > last.0 && (sent_as == 0 || sent_as >= last.1);
    last.0 = fence;
    last.1 = last.1.max(sent_as);
    ok
}

fn worker() {
    crate::cores::keep_on_fast_cores("victory-send");
    let Some(host) = host() else {
        fail(format_args!(
            "no host device for the thread that sends submissions (VICTORY_SEND_THREAD=1)"
        ));
    };
    let mut last = (0u64, 0u64);
    loop {
        let mut job = {
            let mut state = STATE.lock().unwrap_or_else(|e| e.into_inner());
            loop {
                if let Some(job) = state.jobs.pop_front() {
                    break job;
                }
                state = WORK.wait(state).unwrap_or_else(|e| e.into_inner());
            }
        };
        if !in_order(&mut last, job.fence, job.sent_as) {
            let seen = STATS[4].fetch_add(1, Ordering::Relaxed);
            if seen < 4 {
                tracing::warn!(
                    fence = job.fence,
                    sent_as = job.sent_as,
                    "a submission reached the thread that sends out of order (VICTORY_SEND_THREAD=1)"
                );
            }
        }
        let began = Instant::now();
        let outcome = std::panic::catch_unwind(AssertUnwindSafe(|| job.run(host)));
        let busy = began.elapsed().as_nanos() as u64;
        if outcome.is_err() && !job.signalled {
            // SAFETY: our queue and fence; `job.fence` was reserved for this job.
            if unsafe { host.queue.Signal(&host.fence, job.fence) }.is_ok() {
                super::SUBMITTED_FENCE.fetch_max(job.fence, Ordering::Release);
            }
        }
        STATS[0].fetch_add(1, Ordering::Relaxed);
        STATS[1].fetch_add(busy, Ordering::Relaxed);
        {
            let mut state = STATE.lock().unwrap_or_else(|e| e.into_inner());
            state.done += 1;
        }
        IDLE.notify_all();
        match outcome {
            Ok(Ok(())) => {}
            Ok(Err(e)) => fail(format_args!(
                "a submission sent ahead could not be followed by a signal ({e})"
            )),
            Err(_) => fail(format_args!("the thread that sends submissions panicked")),
        }
    }
}

/// Logs per-frame send-thread counters if any jobs ran.
pub(super) fn line(frames: f64) {
    let frames = frames.max(1.0);
    let s: [f64; 5] = std::array::from_fn(|i| STATS[i].swap(0, Ordering::Relaxed) as f64);
    if s[0] <= 0.0 && s[2] <= 0.0 && s[4] <= 0.0 {
        return;
    }
    tracing::info!(
        "submissions sent by a thread of their own per frame (VICTORY_SEND_THREAD=1): {:.1} jobs, {:.2} ms in the sends on it, \
         the submitting thread waited {:.2} ms in {:.1} waits before putting its next list on the queue, {:.0} sent out of order",
        s[0] / frames,
        s[1] / 1e6 / frames,
        s[3] / 1e6 / frames,
        s[2] / frames,
        s[4] / frames
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rising_fences_are_in_order() {
        let mut last = (0, 0);
        assert!(in_order(&mut last, 1, 0));
        assert!(in_order(&mut last, 2, 0));
        assert!(in_order(&mut last, 5, 0));
        assert_eq!(last.0, 5);
    }

    #[test]
    fn a_plan_number_of_zero_is_ignored() {
        let mut last = (0, 0);
        assert!(in_order(&mut last, 1, 7));
        assert!(in_order(&mut last, 2, 0));
        assert!(in_order(&mut last, 3, 7));
        assert!(in_order(&mut last, 4, 9));
    }

    #[test]
    fn a_lower_plan_number_is_flagged() {
        let mut last = (0, 0);
        assert!(in_order(&mut last, 1, 9));
        assert!(!in_order(&mut last, 2, 8));
        assert_eq!(last.1, 9);
        assert!(!in_order(&mut last, 3, 8));
    }

    #[test]
    fn a_repeated_or_lower_fence_is_flagged() {
        let mut last = (0, 0);
        assert!(in_order(&mut last, 4, 0));
        assert!(!in_order(&mut last, 4, 0));
        assert!(!in_order(&mut last, 3, 0));
        assert!(in_order(&mut last, 5, 0));
    }
}
