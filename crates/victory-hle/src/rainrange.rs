//! The rain collision volume's height range, taken with the view it
//! belongs to so weathering heightmap builds never sample a mismatched range.

use std::sync::atomic::{AtomicU32, AtomicUsize, Ordering::Relaxed};

static RANGE_AT: AtomicUsize = AtomicUsize::new(0);
static RANGE: [AtomicU32; 2] = [const { AtomicU32::new(0) }; 2];

pub fn hooked(range_at: usize) {
    RANGE_AT.store(range_at, Relaxed);
}

/// # Safety
/// `phase` is the live rain collision phase object whose prepare just ran.
pub unsafe fn prepared(phase: usize) {
    let range_at = RANGE_AT.load(Relaxed);
    if range_at == 0 || phase == 0 {
        return;
    }
    // SAFETY: two floats at `phase + range_at`.
    let pair = unsafe { ((phase + range_at) as *const [u32; 2]).read_unaligned() };
    RANGE[0].store(pair[0], Relaxed);
    RANGE[1].store(pair[1], Relaxed);
}

pub fn read() -> usize {
    let range_at = RANGE_AT.load(Relaxed);
    (RANGE.as_ptr() as usize).wrapping_sub(range_at)
}
