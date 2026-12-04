//! The once-a-second sweep ([`super::sweep`]) on a thread of its own, at a
//! priority below normal, in place of the submitting thread
//! (`VICTORY_SWEEP_OFF_THREAD=0` disables it).

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::OnceLock;

/// Whether the whole sweep goes to its thread (`VICTORY_SWEEP_OFF_THREAD=1`).
pub(crate) fn on() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = crate::asked_for!("VICTORY_SWEEP_OFF_THREAD");
        if on {
            tracing::info!("the once-a-second sweep runs on its own thread (VICTORY_SWEEP_OFF_THREAD)");
        }
        on
    })
}

pub(crate) struct Line {
    whole: AtomicU64,
    worker: OnceLock<std::thread::Thread>,
}

impl Line {
    pub(crate) const fn new() -> Self {
        Self {
            whole: AtomicU64::new(0),
            worker: OnceLock::new(),
        }
    }

    fn serve_here(&self) {
        let _ = self.worker.set(std::thread::current());
    }

    fn ask_whole(&self, now: u64) {
        self.whole.swap(now.max(1), Ordering::AcqRel);
        if let Some(worker) = self.worker.get() {
            worker.unpark();
        }
    }

    fn next(&self) -> u64 {
        loop {
            let whole = self.whole.swap(0, Ordering::AcqRel);
            if whole != 0 {
                return whole;
            }
            std::thread::park();
        }
    }
}

static LINE: Line = Line::new();
static RUNNING: AtomicBool = AtomicBool::new(false);

fn thread() -> bool {
    static MADE: OnceLock<bool> = OnceLock::new();
    *MADE.get_or_init(|| {
        let made = std::thread::Builder::new().name("victory-sweep".into()).spawn(run).is_ok();
        if !made {
            tracing::warn!("the sweep's thread was not made; the sweep stays on the submitting thread");
        }
        made
    })
}

fn run() {
    {
        use windows_sys::Win32::System::Threading::{GetCurrentThread, SetThreadPriority, THREAD_PRIORITY_BELOW_NORMAL};
        // SAFETY: this thread's own priority.
        unsafe { SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL) };
    }
    LINE.serve_here();
    loop {
        let _now = LINE.next();
        RUNNING.store(true, Ordering::Release);
        super::sweep_pass();
        RUNNING.store(false, Ordering::Release);
    }
}

/// Asks for a whole sweep at `now`; false if disabled or thread unavailable.
pub(crate) fn ask(now: u64) -> bool {
    if !on() || !thread() {
        return false;
    }
    LINE.ask_whole(now);
    true
}
