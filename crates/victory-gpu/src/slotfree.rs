//! View slots freed by the title (`desc_view_pool_free`) are held back from
//! its LIFO pool until no command list in flight can name them: [`FRAMES`]
//! frames have begun since and every submission started by then has finished.
//!
//! Clears the freed record's tag word (`*(slot as *mut u32) = 0`) so
//! `descriptor::sync_heaps` sees it as empty without racing against the pool
//! handing the slot out again while in-flight GPU work still reads it.

use std::collections::VecDeque;
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering::Relaxed};

/// Frames that must have begun since a free before its submission stamp is taken.
const FRAMES: u64 = 3;

/// Maximum slots held back at once before oldest are released early.
const LIMIT: usize = 65_536;

struct Waiting {
    slot: u64,
    frame: u64,
    stamp: u64,
}

static QUEUE: Mutex<VecDeque<Waiting>> = Mutex::new(VecDeque::new());
static PUSH: AtomicUsize = AtomicUsize::new(0);
static EARLY_SAID: AtomicU64 = AtomicU64::new(0);

/// Records the original `desc_view_pool_free` address once the detour is placed.
pub fn placed(push: usize) {
    PUSH.store(push, Relaxed);
}

/// Defers `desc_view_pool_free(slot)` until in-flight lists have completed.
pub fn defer(slot: u64) {
    if slot != 0 {
        // SAFETY: `slot` is the view record the title just freed; no thread writes it
        // until the pool hands it out again, and `push` will overwrite this word.
        unsafe { (slot as *mut u32).write_unaligned(0) };
    }
    let frame = crate::frame::current();
    {
        let mut q = QUEUE.lock().unwrap_or_else(|e| e.into_inner());
        q.push_back(Waiting { slot, frame, stamp: 0 });
    }
    send();
}

/// Pushes deferred slots whose frame + submission wait has elapsed back to the pool.
pub(crate) fn send() {
    let push = PUSH.load(Relaxed);
    if push == 0 {
        return;
    }
    let frame = crate::frame::current();
    let (started, finished) = crate::host::submissions();
    let mut ready = Vec::new();
    let mut early = 0u64;
    {
        let mut q = QUEUE.lock().unwrap_or_else(|e| e.into_inner());
        if q.is_empty() {
            return;
        }
        for w in q.iter_mut() {
            if w.stamp != 0 {
                continue;
            }
            if frame < w.frame + FRAMES {
                break;
            }
            w.stamp = started.max(1);
        }
        while let Some(w) = q.front() {
            let over = q.len() > LIMIT;
            if !over && (w.stamp == 0 || finished < w.stamp) {
                break;
            }
            if over && (w.stamp == 0 || finished < w.stamp) {
                early += 1;
            }
            ready.push(w.slot);
            q.pop_front();
        }
    }
    if early > 0 && EARLY_SAID.swap(1, Relaxed) == 0 {
        tracing::warn!("freed view slots: more than {LIMIT} waiting; releasing oldest early");
    }
    if ready.is_empty() {
        return;
    }
    // SAFETY: original `desc_view_pool_free(slot)` lock-free CAS push on the pool.
    let push: extern "system" fn(u64) -> u64 = unsafe { std::mem::transmute(push) };
    for slot in ready {
        push(slot);
    }
}
