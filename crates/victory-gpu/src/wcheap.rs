//! Write-combined heap write windows (`tex_lock`, `tex_unlock`,
//! `gbuf_create_resource`, `gbuf_release_parts`): marks unlocked WC-heap
//! buffers as final (`crate::finals`, [`Class::WcHeap`]) so immutable or
//! once-uploaded buffers skip WriteWatch scans and redundant refreshes.

use std::cell::Cell;
use std::collections::{BTreeMap, BTreeSet};
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::sync::{Mutex, OnceLock, RwLock};

use crate::finals::{Class, Ended};

/// How the title reserves its write-combined heap:
/// `XMemVirtualAlloc(0, size, MEM_COMMIT | MEM_RESERVE | 2 MiB pages, 0x283, 0x2404)`.
const WC_HEAP: (u32, u64, u32) = (0x2000_3000, 0x283, 0x2404);

pub(crate) fn is_wc_heap(kind: u32, flags: u64, protect: u32) -> bool {
    (kind, flags, protect) == WC_HEAP
}

static WC_HEAPS: RwLock<Vec<(usize, usize)>> = RwLock::new(Vec::new());
static ANY_WC_HEAP: AtomicBool = AtomicBool::new(false);

/// Notes an `XMemVirtualAlloc` reservation when it matches the title's WC heap.
pub fn note_reservation(base: usize, len: usize, kind: u32, flags: u64, protect: u32) {
    if (kind, flags, protect) != WC_HEAP || base == 0 || len == 0 {
        return;
    }
    let mut heaps = WC_HEAPS.write().unwrap_or_else(|e| e.into_inner());
    if heaps.iter().any(|&(b, n)| b <= base && base + len <= b + n) {
        return;
    }
    heaps.push((base, len));
    ANY_WC_HEAP.store(true, Relaxed);
    tracing::debug!(
        base = format_args!("{base:#x}"),
        len = format_args!("{len:#x}"),
        "write-combined heap: reservation noted for final-range tracking"
    );
}

#[inline]
fn in_wc_heap(at: usize, len: usize) -> bool {
    if !ANY_WC_HEAP.load(Relaxed) {
        return false;
    }
    let end = at.saturating_add(len.max(1));
    WC_HEAPS
        .read()
        .unwrap_or_else(|e| e.into_inner())
        .iter()
        .any(|&(base, n)| base <= at && end <= base + n)
}

#[inline]
fn meets_wc_heap(at: usize, len: usize) -> bool {
    if !ANY_WC_HEAP.load(Relaxed) {
        return false;
    }
    let end = at.saturating_add(len.max(1));
    WC_HEAPS
        .read()
        .unwrap_or_else(|e| e.into_inner())
        .iter()
        .any(|&(base, n)| base < end && at < base + n)
}

#[derive(Clone, Copy)]
pub struct Resource {
    pub mem_flags: u16,
    pub bind: u16,
    pub memory: usize,
    pub len: usize,
}

impl Resource {
    fn cpu_kind(self) -> u8 {
        (self.mem_flags & 3) as u8
    }
    fn owns_memory(self) -> bool {
        self.mem_flags & 4 != 0
    }
    fn texture(self) -> bool {
        self.mem_flags & 0x1F80 == 0x980
    }
    fn owned_here(self) -> bool {
        self.owns_memory() && self.cpu_kind() <= 1
    }
}

#[derive(Clone, Copy)]
pub struct Lock {
    pub ptr: usize,
    pub size: usize,
    pub mode: u8,
    pub resource: Option<Resource>,
}

struct Open {
    end: usize,
    openers: usize,
}

fn open() -> std::sync::MutexGuard<'static, BTreeMap<usize, Open>> {
    static OPEN: OnceLock<Mutex<BTreeMap<usize, Open>>> = OnceLock::new();
    OPEN.get_or_init(|| Mutex::new(BTreeMap::new()))
        .lock()
        .unwrap_or_else(|e| e.into_inner())
}

fn taken_mems() -> &'static RwLock<BTreeSet<usize>> {
    static TAKEN: OnceLock<RwLock<BTreeSet<usize>>> = OnceLock::new();
    TAKEN.get_or_init(|| RwLock::new(BTreeSet::new()))
}

thread_local! {
    static RING_DEPTH: Cell<u32> = const { Cell::new(0) };
    static TAKEN_RING_DEPTH: Cell<u32> = const { Cell::new(0) };
}

pub fn ring_filling(entering: bool) {
    RING_DEPTH.with(|d| d.set(if entering { d.get() + 1 } else { d.get().saturating_sub(1) }));
}

pub fn taken_rings_making(entering: bool) {
    TAKEN_RING_DEPTH.with(|d| d.set(if entering { d.get() + 1 } else { d.get().saturating_sub(1) }));
}

/// `tex_lock` succeeded on `lock`: a write lock ends any final range under its
/// pointer and is recorded as open.
pub fn locked(lock: Lock) {
    if lock.ptr == 0 || lock.size == 0 || lock.mode == 1 {
        return;
    }
    let Some(end) = lock.ptr.checked_add(lock.size) else { return };
    if !meets_wc_heap(lock.ptr, lock.size) {
        return;
    }
    crate::finals::end(lock.ptr, end, Ended::LockOpened);
    let mut open = open();
    let entry = open.entry(lock.ptr).or_insert(Open { end, openers: 0 });
    entry.end = entry.end.max(end);
    entry.openers += 1;
}

/// `tex_unlock` is about to run: a write-mode unlock (`mode == 2`) whose open
/// lock closes marks the locked part of an owned non-taken WC-heap buffer final.
pub fn unlocking(lock: Lock) {
    if lock.ptr == 0 || lock.size == 0 {
        return;
    }
    let Some(resource) = lock.resource else { return };
    if !meets_wc_heap(lock.ptr, lock.size) {
        return;
    }
    let seen = {
        let mut open = open();
        match open.get_mut(&lock.ptr) {
            None => None,
            Some(entry) => {
                entry.openers -= 1;
                let last = entry.openers == 0;
                if last {
                    open.remove(&lock.ptr);
                }
                Some(last)
            }
        }
    };
    if seen != Some(true) || lock.mode != 2 || resource.texture() || !resource.owned_here() {
        return;
    }
    let (start, end) = (
        lock.ptr.max(resource.memory),
        lock.ptr
            .saturating_add(lock.size)
            .min(resource.memory.saturating_add(resource.len)),
    );
    if start >= end || !in_wc_heap(start, end - start) {
        return;
    }
    if taken_mems()
        .read()
        .unwrap_or_else(|e| e.into_inner())
        .contains(&resource.memory)
        || crate::gpu_owned::any_in(start, end)
    {
        return;
    }
    crate::finals::make(Class::WcHeap, start, end, resource.memory);
}

/// `gbuf_create_resource` returned true for `resource` after allocating its own memory.
pub fn created(resource: Resource, initial_data: bool) {
    if resource.memory == 0 || resource.len == 0 || !resource.owned_here() {
        return;
    }
    let Some(end) = resource.memory.checked_add(resource.len) else { return };
    if !in_wc_heap(resource.memory, resource.len) {
        return;
    }
    let taken_ring = TAKEN_RING_DEPTH.with(Cell::get) > 0 && (resource.bind & 0x80 != 0 || resource.bind == 0x104 || resource.bind == 0x108);
    if taken_ring {
        taken_mems()
            .write()
            .unwrap_or_else(|e| e.into_inner())
            .insert(resource.memory);
        crate::finals::end(resource.memory, end, Ended::Allocated);
        return;
    }
    if initial_data && !crate::gpu_owned::any_in(resource.memory, end) {
        crate::finals::make(Class::WcHeap, resource.memory, end, resource.memory);
    } else {
        crate::finals::end(resource.memory, end, Ended::Allocated);
    }
}

/// `gbuf_release_parts` is about to return `memory` to its heap.
pub fn released(memory: usize, cpu_kind: u8) {
    if memory == 0 {
        return;
    }
    taken_mems().write().unwrap_or_else(|e| e.into_inner()).remove(&memory);
    if cpu_kind <= 1 {
        crate::finals::end_origin(Class::WcHeap, memory, Ended::BufferReleased);
    }
}
