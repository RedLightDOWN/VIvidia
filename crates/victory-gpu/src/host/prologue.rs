//! Holds graphics-queue prologue command lists within an asynchronous submission so
//! they travel inside the submission's `ExecuteCommandLists` call (`VICTORY_PROLOGUE_IN_CALL`).

use std::cell::RefCell;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::OnceLock;

use windows::Win32::Graphics::Direct3D12::ID3D12CommandList;

use super::*;

fn requested(value: Option<&std::ffi::OsStr>) -> bool {
    let Some(v) = value.and_then(|s| s.to_str()) else {
        return true;
    };
    !matches!(v.trim().to_ascii_lowercase().as_str(), "0" | "off" | "false" | "no")
}

/// Whether graphics prologue lists are held and prepended to their submission's `ExecuteCommandLists`.
pub(crate) fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let asked = requested(std::env::var_os("VICTORY_PROLOGUE_IN_CALL").as_deref());
        let on = asked && !crate::cardzones::times();
        tracing::info!(
            target: "victory_gpu::host",
            on,
            asked,
            "submissions: graphics prologue command lists are {} (VICTORY_PROLOGUE_IN_CALL=0: sent separately)",
            if on { "held for their submission's ExecuteCommandLists" } else { "sent separately" },
        );
        on
    })
}

thread_local! {
    static HELD: RefCell<Option<Vec<ID3D12CommandList>>> = const { RefCell::new(None) };
}

static COUNTS: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];

/// RAII scope holding graphics prologue lists during a single `Host::submit` call.
pub(super) struct Holding<'a> {
    host: &'a Host,
    on: bool,
}

impl<'a> Holding<'a> {
    /// Opens a prologue holding scope when submitting asynchronously to `GRAPHICS`.
    pub(super) fn enter(host: &'a Host, late: bool, own: bool, queue: usize) -> Self {
        let on = late
            && !own
            && queue == crate::queues::GRAPHICS
            && enabled()
            && !holding();
        if on {
            HELD.with_borrow_mut(|held| *held = Some(Vec::new()));
        }
        Self { host, on }
    }
}

impl Drop for Holding<'_> {
    fn drop(&mut self) {
        if self.on {
            self.host.flush_held_prologue();
            HELD.with_borrow_mut(|held| *held = None);
        }
    }
}

/// Returns true when the current thread has an open [`Holding`] scope.
pub(super) fn holding() -> bool {
    HELD.with_borrow(Option::is_some)
}

/// Returns true when held prologue lists are currently queued on this thread.
pub(super) fn held_pending() -> bool {
    HELD.with_borrow(|held| held.as_ref().is_some_and(|h| !h.is_empty()))
}

/// Appends a closed graphics command list to the active thread's held prologue batch.
pub(super) fn hold(list: ID3D12CommandList) {
    HELD.with_borrow_mut(|held| {
        if let Some(held) = held {
            held.push(list);
        }
    });
    COUNTS[0].fetch_add(1, Ordering::Relaxed);
}

/// Takes all held prologue lists on the current thread so they can precede a submission batch.
pub(super) fn take() -> Vec<ID3D12CommandList> {
    let taken = HELD.with_borrow_mut(|held| held.as_mut().map(std::mem::take).unwrap_or_default());
    if !taken.is_empty() {
        COUNTS[1].fetch_add(1, Ordering::Relaxed);
    }
    taken
}

/// Records explicit `COPY_DEST -> COMMON` transitions plus `UAV` and `ALIASING` barriers so
/// copied buffers remain valid inside the same `ExecuteCommandLists` without relying on state decay.
///
/// # Safety
/// `list` must be open, and every resource in `buffers` must be live and currently in `COPY_DEST`
/// or implicitly promoted by copies on `list`.
pub(super) unsafe fn end_of_call<'a>(
    list: &ID3D12GraphicsCommandList,
    buffers: impl IntoIterator<Item = &'a ID3D12Resource>,
) {
    let mut barriers: Vec<D3D12_RESOURCE_BARRIER> = buffers
        .into_iter()
        .filter(|b| decays(b))
        .map(|b| transition(b, D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_COMMON))
        .collect();
    barriers.push(D3D12_RESOURCE_BARRIER {
        Type: D3D12_RESOURCE_BARRIER_TYPE_UAV,
        ..Default::default()
    });
    barriers.push(D3D12_RESOURCE_BARRIER {
        Type: D3D12_RESOURCE_BARRIER_TYPE_ALIASING,
        ..Default::default()
    });
    // SAFETY: caller guarantees `list` is open and every barrier resource is valid and in `COPY_DEST`.
    unsafe { list.ResourceBarrier(&barriers) };
}

fn decays(buffer: &ID3D12Resource) -> bool {
    let mut heap = D3D12_HEAP_PROPERTIES::default();
    // SAFETY: plain heap-property query on a live buffer.
    match unsafe { buffer.GetHeapProperties(Some(&mut heap), None) } {
        Ok(()) => !matches!(heap.Type, D3D12_HEAP_TYPE_UPLOAD | D3D12_HEAP_TYPE_READBACK) && heap.Type.0 != 5,
        Err(_) => true,
    }
}

impl Host {
    pub(super) fn flush_held_prologue(&self) {
        let held = take();
        if held.is_empty() {
            return;
        }
        COUNTS[2].fetch_add(1, Ordering::Relaxed);
        let lists: Vec<Option<ID3D12CommandList>> = held.into_iter().map(Some).collect();
        self.execute_batch_on(crate::queues::GRAPHICS, &lists);
        self.card_sent(crate::queues::GRAPHICS);
    }
}

/// Logs per-frame prologue holding statistics.
pub(crate) fn line(frames: f64) {
    if !enabled() {
        return;
    }
    let [held, carried, flushed] = COUNTS.each_ref().map(|c| c.swap(0, Ordering::Relaxed));
    if held == 0 {
        return;
    }
    let f = frames.max(1.0);
    tracing::info!(
        target: "victory_gpu::host",
        "the prologue's lists per frame over {f:.0} frames: {:.2} held for their submission's call, carried by {:.2} \
         calls, {:.3} flushed early (VICTORY_PROLOGUE_IN_CALL)",
        held as f64 / f,
        carried as f64 / f,
        flushed as f64 / f,
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn prologue_requested_defaults_on_and_honors_off() {
        use std::ffi::OsStr;
        assert!(requested(None));
        assert!(requested(Some(OsStr::new("1"))));
        assert!(!requested(Some(OsStr::new("0"))));
        assert!(!requested(Some(OsStr::new("off"))));
        assert!(!requested(Some(OsStr::new("FALSE"))));
        assert!(!requested(Some(OsStr::new("no"))));
    }
}
