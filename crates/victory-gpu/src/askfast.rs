//! The submitting thread's write-watch asking without the reset
//! (`VICTORY_ASK_FAST=0` disables; on by default).
//!
//! `GetWriteWatch(WRITE_WATCH_FLAG_RESET)` clears the dirty bit of every
//! page it finds written, broadcasting TLB shootdown IPIs across all cores
//! and spinning for answers. Asking with `GetWriteWatch(0)` on the
//! submitting thread avoids the IPIs, and hands the dirty ranges to a
//! background helper (`victory-ask-reset`) to reset asynchronously.

use std::sync::atomic::AtomicU64;
use std::sync::{Condvar, Mutex};

pub(crate) fn on() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| {
        let on = crate::asked_for!("VICTORY_ASK_FAST");
        if on {
            tracing::info!("the submitting thread asks the write watch without the reset; a helper resets behind it (VICTORY_ASK_FAST)");
        }
        on
    })
}

thread_local! {
    static SCOPE: std::cell::RefCell<Option<Vec<(usize, usize)>>> = const { std::cell::RefCell::new(None) };
}

/// A fast asking on this thread, until dropped or [`Scope::found`].
pub(crate) struct Scope(bool);

impl Scope {
    pub(crate) fn begin() -> Scope {
        if !on() {
            return Scope(false);
        }
        SCOPE.with(|s| *s.borrow_mut() = Some(Vec::new()));
        Scope(true)
    }

    /// The ranges to reset behind it.
    pub(crate) fn found(self) -> Vec<(usize, usize)> {
        if !self.0 {
            return Vec::new();
        }
        SCOPE.with(|s| s.borrow_mut().take()).unwrap_or_default()
    }
}

impl Drop for Scope {
    fn drop(&mut self) {
        if self.0 {
            SCOPE.with(|s| *s.borrow_mut() = None);
        }
    }
}

/// Whether a kernel call on this thread asks without resetting (`GetWriteWatch(0)`).
pub(crate) fn find_only() -> bool {
    on() && SCOPE.with(|s| s.borrow().is_some())
}

/// A find-only call found pages in `[first, last)` (64 KiB pages).
pub(crate) fn found_at(first: usize, last: usize) {
    SCOPE.with(|s| {
        if let Some(found) = s.borrow_mut().as_mut() {
            found.push((first, last));
        }
    });
}

static PENDING: (Mutex<Vec<(usize, usize)>>, Condvar) = (Mutex::new(Vec::new()), Condvar::new());
const MOST: usize = 1 << 15;
pub(crate) static INLINE_FALLBACKS: AtomicU64 = AtomicU64::new(0);

/// Hands `ranges` to the helper; gives them back if its queue is full.
pub(crate) fn queue(ranges: Vec<(usize, usize)>, reset: fn(Vec<(usize, usize)>)) -> Result<(), Vec<(usize, usize)>> {
    if ranges.is_empty() {
        return Ok(());
    }
    static STARTED: std::sync::Once = std::sync::Once::new();
    STARTED.call_once(|| {
        let spawned = std::thread::Builder::new().name("victory-ask-reset".into()).spawn(move || {
            crate::cores::keep_on_fast_cores("victory-ask-reset");
            loop {
                let batch = {
                    let mut pending = PENDING.0.lock().unwrap_or_else(|e| e.into_inner());
                    while pending.is_empty() {
                        pending = PENDING.1.wait(pending).unwrap_or_else(|e| e.into_inner());
                    }
                    std::mem::take(&mut *pending)
                };
                let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| reset(batch)));
            }
        });
        if let Err(error) = spawned {
            tracing::warn!(%error, "the write-watch resetter could not be started: the submitting thread resets itself");
        }
    });
    let mut pending = PENDING.0.lock().unwrap_or_else(|e| e.into_inner());
    if pending.len() + ranges.len() > MOST {
        return Err(ranges);
    }
    pending.extend(ranges);
    drop(pending);
    PENDING.1.notify_one();
    Ok(())
}

/// The longest gap (64 KiB pages) over which the helper joins two ranges: 32 MiB.
pub(crate) fn gap() -> usize {
    static GAP: std::sync::OnceLock<usize> = std::sync::OnceLock::new();
    *GAP.get_or_init(|| {
        let kb = std::env::var("VICTORY_ASK_FAST_GAP_KB").ok().and_then(|v| v.trim().parse::<usize>().ok()).unwrap_or(32 << 10);
        kb.saturating_mul(1 << 10) / (64 << 10)
    })
}

/// Coalesces `ranges` (64 KiB pages) that overlap or lie within `gap` of each other.
pub(crate) fn group(mut ranges: Vec<(usize, usize)>, gap: usize) -> Vec<(usize, usize, Vec<(usize, usize)>)> {
    ranges.retain(|r| r.0 < r.1);
    ranges.sort_unstable();
    ranges.dedup();
    let mut out: Vec<(usize, usize, Vec<(usize, usize)>)> = Vec::new();
    for (a, b) in ranges {
        match out.last_mut() {
            Some(last) if a <= last.1.saturating_add(gap) => {
                last.1 = last.1.max(b);
                last.2.push((a, b));
            }
            _ => out.push((a, b, vec![(a, b)])),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn group_coalesces_nearby_ranges() {
        let grouped = group(vec![(10, 12), (14, 16), (100, 102)], 4);
        assert_eq!(grouped.len(), 2);
        assert_eq!((grouped[0].0, grouped[0].1), (10, 16));
        assert_eq!(grouped[0].2, vec![(10, 12), (14, 16)]);
        assert_eq!((grouped[1].0, grouped[1].1), (100, 102));
    }
}
