//! Table-constant fills executed at command list close on the recording threads.
//!
//! When a table constant view reads from a reservation labelled GPU execute-read
//! (`GPU_EXECUTE_READ`, such as the transient upload pool), the GPU never writes
//! those bytes and the recording thread finishes populating them before closing
//! the list. Copying those fills in `HostList::close` distributes the copy work
//! across recording threads instead of serializing thousands of fills per frame on
//! the single submission thread.

use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::sync::{OnceLock, RwLock};

/// Console protection bit denoting memory the GPU only reads (never writes).
const GPU_EXECUTE_READ: u32 = 0x8000;

#[derive(Clone, Copy)]
struct Reservation {
    base: usize,
    len: usize,
    protect: u32,
}

static RESERVATIONS: RwLock<Vec<Reservation>> = RwLock::new(Vec::new());
static ANY_EXEC_READ: AtomicBool = AtomicBool::new(false);

/// Whether executing transient-pool constant fills at list close is enabled
/// (`VICTORY_FILL_CLOSE`, enabled by default unless set to `"0"`).
#[inline]
pub(crate) fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("VICTORY_FILL_CLOSE").is_none_or(|v| v != "0"))
}

/// Records an `XMemVirtualAlloc` reservation `[base, base + len)` with original
/// console protection bits `protect`.
pub fn note_reservation(base: usize, len: usize, protect: u32) {
    if len == 0 || !enabled() {
        return;
    }
    let mut regions = RESERVATIONS.write().unwrap_or_else(|e| e.into_inner());
    update_reservations(&mut regions, base, len, protect);
    if protect & GPU_EXECUTE_READ != 0 {
        ANY_EXEC_READ.store(true, Relaxed);
        tracing::info!(
            base = format_args!("{base:#x}"),
            len = format_args!("{len:#x}"),
            protect = format_args!("{protect:#x}"),
            "fillclose: execute-read reservation tracked for close-time fills"
        );
    }
}

fn update_reservations(regions: &mut Vec<Reservation>, base: usize, len: usize, protect: u32) {
    if let Some(existing) = regions.iter_mut().find(|r| r.base == base && r.len == len) {
        existing.protect = protect;
        return;
    }
    regions.push(Reservation { base, len, protect });
}

fn smallest(regions: &[Reservation], at: usize) -> Option<&Reservation> {
    regions
        .iter()
        .filter(|r| r.base <= at && at - r.base < r.len)
        .min_by_key(|r| r.len)
}

fn is_execute_read(regions: &[Reservation], at: usize, len: usize) -> bool {
    let end = at.saturating_add(len.max(1));
    let Some(holder) = smallest(regions, at) else {
        return false;
    };
    holder.protect & GPU_EXECUTE_READ != 0
        && end <= holder.base.saturating_add(holder.len)
        && !regions.iter().any(|r| r.base > at && r.base < end && r.len < holder.len)
}

/// Returns whether all of `[at, at + len)` lies inside a GPU execute-read
/// reservation that is the smallest reservation holding each of its bytes.
#[inline]
pub(crate) fn in_execute_read(at: usize, len: usize) -> bool {
    if !enabled() || !ANY_EXEC_READ.load(Relaxed) {
        return false;
    }
    let regions = RESERVATIONS.read().unwrap_or_else(|e| e.into_inner());
    is_execute_read(&regions, at, len)
}

/// Table-constant fills held to run on the recording thread when its list closes.
#[derive(Default)]
pub(crate) struct AtClose {
    fills: Vec<(usize, usize, usize)>,
}

impl AtClose {
    /// Holds `(dst, src, len)` to be filled on list close if `src` lies inside a
    /// GPU execute-read reservation. Returns `false` if the fill should stay deferred
    /// to submission time.
    #[inline]
    pub(crate) fn hold(&mut self, dst: usize, src: usize, len: usize) -> bool {
        if len == 0 || !in_execute_read(src, len) {
            return false;
        }
        self.fills.push((dst, src, len));
        true
    }

    /// Executes any held table-constant fills on the calling thread.
    pub(crate) fn run(&mut self) {
        if self.fills.is_empty() {
            return;
        }
        for (dst, src, len) in self.fills.drain(..) {
            crate::host::copy_mapped(dst as *mut u8, src as *const u8, len, false);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn matches_execute_read_and_respects_nested_overrides() {
        let mut regions = Vec::new();
        update_reservations(&mut regions, 0x1000_0000, 0x1000_0000, 0x8404);
        assert!(is_execute_read(&regions, 0x1000_0000, 256));
        assert!(is_execute_read(&regions, 0x1FFF_FF00, 256));
        assert!(!is_execute_read(&regions, 0x1FFF_FF00, 512));
        assert!(!is_execute_read(&regions, 0x0FFF_F000, 0x2000));

        // Nested reservation without GPU_EXECUTE_READ excludes its span cleanly.
        update_reservations(&mut regions, 0x1200_0000, 0x0100_0000, 0x2404);
        assert!(!is_execute_read(&regions, 0x1200_0000, 256));
        assert!(!is_execute_read(&regions, 0x11FF_F000, 0x2000));
        assert!(is_execute_read(&regions, 0x1100_0000, 256));
        assert!(is_execute_read(&regions, 0x1300_0000, 256));
    }
}
