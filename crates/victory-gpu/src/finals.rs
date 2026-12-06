//! Final ranges of title memory: bytes the title said, through one of its
//! own calls, it will not write until a later call of its own says
//! otherwise. Host copies take them once per generation and then neither
//! ask the write watch or the guards about them nor copy them again.

use std::collections::BTreeMap;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering::Relaxed};
use std::sync::{Arc, Mutex, RwLock};

/// The classes of final ranges.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub(crate) enum Class {
    /// A streamed resource's physical chunk (`crate::streamed`).
    Streamed = 0,
    /// A buffer of the write-combined heap (`crate::wcheap`).
    WcHeap = 1,
}

/// Why final ranges stopped being final.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub(crate) enum Ended {
    Replaced,
    Released,
    ReleasedInMap,
    CopiedBack,
    Written,
    LockOpened,
    BufferReleased,
    Allocated,
}

/// A final range: title addresses `[start, end)` (for a streamed chunk the
/// address the GPU is given).
pub(crate) struct Final {
    pub(crate) start: usize,
    pub(crate) end: usize,
    pub(crate) generation: u64,
    pub(crate) class: Class,
    pub(crate) origin: usize,
}

/// Final ranges by start; they never overlap.
static FINALS: RwLock<BTreeMap<usize, Arc<Final>>> = RwLock::new(BTreeMap::new());
/// The lowest start and highest end any final range had (never narrowed):
/// most ranges asked about lie outside, and are answered without a lock.
static SPAN: [AtomicUsize; 2] = [AtomicUsize::new(usize::MAX), AtomicUsize::new(0)];
static GENERATION: AtomicU64 = AtomicU64::new(1);

fn finals() -> std::sync::RwLockReadGuard<'static, BTreeMap<usize, Arc<Final>>> {
    FINALS.read().unwrap_or_else(|e| e.into_inner())
}

fn finals_mut() -> std::sync::RwLockWriteGuard<'static, BTreeMap<usize, Arc<Final>>> {
    FINALS.write().unwrap_or_else(|e| e.into_inner())
}

/// Whether `[from, to)` may share a byte with a final range. No lock.
#[inline]
pub(crate) fn touches(from: usize, to: usize) -> bool {
    from < to && from < SPAN[1].load(Relaxed) && to > SPAN[0].load(Relaxed)
}

/// The final ranges sharing a byte with `[from, to)`, in address order.
fn overlapping(map: &BTreeMap<usize, Arc<Final>>, from: usize, to: usize) -> Vec<Arc<Final>> {
    let mut v: Vec<Arc<Final>> = map
        .range(..to)
        .rev()
        .take_while(|(_, f)| f.end > from)
        .map(|(_, f)| f.clone())
        .collect();
    v.reverse();
    v
}

/// Takes the final ranges sharing a byte with `[from, to)` out of the
/// registry.
fn end_in(map: &mut BTreeMap<usize, Arc<Final>>, from: usize, to: usize, _why: Ended) {
    let gone = overlapping(map, from, to);
    for f in &gone {
        map.remove(&f.start);
    }
}

/// Ends the final ranges sharing a byte with `[from, to)`; the write lock
/// only if there are any.
pub(crate) fn end(from: usize, to: usize, why: Ended) {
    if !touches(from, to) {
        return;
    }
    if overlapping(&finals(), from, to).is_empty() {
        return;
    }
    end_in(&mut finals_mut(), from, to, why);
}

/// Ends the final ranges of `class` whose origin is `origin`, from `origin`
/// on in address order.
pub(crate) fn end_origin(class: Class, origin: usize, _why: Ended) {
    if !touches(origin, usize::MAX) {
        return;
    }
    let mine = |map: &BTreeMap<usize, Arc<Final>>| -> Vec<usize> {
        map.range(origin..)
            .take_while(|(_, f)| f.class == class && f.origin == origin)
            .map(|(&start, _)| start)
            .collect()
    };
    if mine(&finals()).is_empty() {
        return;
    }
    let mut map = finals_mut();
    let starts = mine(&map);
    for s in starts {
        map.remove(&s);
    }
}

/// `[start, end)` is final from now on, of `class`, with a new generation,
/// in place of any final range it overlaps. Returns the range's generation.
pub(crate) fn make(class: Class, start: usize, end: usize, origin: usize) -> u64 {
    let generation = GENERATION.fetch_add(1, Relaxed);
    let mut map = finals_mut();
    end_in(&mut map, start, end, Ended::Replaced);
    map.insert(
        start,
        Arc::new(Final {
            start,
            end,
            generation,
            class,
            origin,
        }),
    );
    SPAN[0].fetch_min(start, Relaxed);
    SPAN[1].fetch_max(end, Relaxed);
    generation
}

/// A write of ours into title memory `[at, at + len)` is about to be made:
/// what is final there stops being so, and the write watch and guards cover
/// it again. Addresses in the streaming pager's window A are found at their
/// window-B address too.
pub(crate) fn written(at: usize, len: usize, copy_back: bool) {
    if len == 0 {
        return;
    }
    let why = if copy_back { Ended::CopiedBack } else { Ended::Written };
    let to = at.saturating_add(len);
    end(at, to, why);
    if let Some(bound) = crate::streamed::alias(at) {
        end(bound, bound.saturating_add(len), why);
    }
}

/// What a host copy holds of final ranges: per range (by start), its
/// generation and the parts of it copied at that generation, in order and
/// apart.
#[derive(Default)]
pub(crate) struct Held(Mutex<BTreeMap<usize, (u64, Vec<(usize, usize)>)>>);

impl Held {
    fn lock(&self) -> std::sync::MutexGuard<'_, BTreeMap<usize, (u64, Vec<(usize, usize)>)>> {
        self.0.lock().unwrap_or_else(|e| e.into_inner())
    }

    /// `[a, b)` of `f` is in the copy now, at `f`'s generation.
    fn mark(&self, f: &Final, a: usize, b: usize) {
        let mut held = self.lock();
        let entry = held.entry(f.start).or_insert_with(|| (f.generation, Vec::new()));
        if entry.0 != f.generation {
            return;
        }
        let parts = &mut entry.1;
        parts.push((a, b));
        parts.sort_unstable();
        let mut joined: Vec<(usize, usize)> = Vec::with_capacity(parts.len());
        for &(x, y) in parts.iter() {
            match joined.last_mut() {
                Some(last) if x <= last.1 => last.1 = last.1.max(y),
                _ => joined.push((x, y)),
            }
        }
        *parts = joined;
    }
}

/// `[a, b)` without `parts` (in order, apart).
fn missing(parts: &[(usize, usize)], a: usize, b: usize) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    let mut at = a;
    for &(x, y) in parts {
        if y <= at {
            continue;
        }
        if x >= b {
            break;
        }
        if x > at {
            out.push((at, x));
        }
        at = at.max(y);
        if at >= b {
            break;
        }
    }
    if at < b {
        out.push((at, b));
    }
    out
}

/// Whether `[from, to)` is wholly covered by current final ranges that `held`
/// already holds at their current generations.
pub(crate) fn all_held(held: &Held, from: usize, to: usize) -> bool {
    if !touches(from, to) {
        return false;
    }
    let finals = overlapping(&finals(), from, to);
    if finals.is_empty() {
        return false;
    }
    let mut at = from;
    for f in &finals {
        if f.start > at {
            return false;
        }
        at = at.max(f.end);
    }
    if at < to {
        return false;
    }
    let h = held.lock();
    for f in &finals {
        let (a, b) = (f.start.max(from), f.end.min(to));
        match h.get(&f.start) {
            Some((generation, parts)) if *generation == f.generation => {
                if !missing(parts, a, b).is_empty() {
                    return false;
                }
            }
            _ => return false,
        }
    }
    true
}

/// Brings `[from, to)` of a host copy up to date as far as final ranges go:
/// the parts of final ranges the copy does not hold at their current
/// generation are copied with `copy` (returning bytes copied) and noted in
/// `held`; held parts are left alone. Returns the intervals outside final
/// ranges, in order, and total bytes copied. `None` if no final range meets
/// `[from, to)`.
pub(crate) fn refresh(
    held: &Held,
    from: usize,
    to: usize,
    mut copy: impl FnMut(usize, usize) -> usize,
) -> Option<(Vec<(usize, usize)>, usize)> {
    if !touches(from, to) {
        return None;
    }
    let finals = overlapping(&finals(), from, to);
    if finals.is_empty() {
        return None;
    }
    let mut plain = Vec::new();
    let mut upload: Vec<(usize, usize, &Arc<Final>)> = Vec::new();
    {
        let mut h = held.lock();
        h.retain(|&start, (generation, _)| {
            !(from <= start && start < to)
                || finals.iter().any(|f| f.start == start && f.generation == *generation)
        });
        let mut at = from;
        for f in &finals {
            let (a, b) = (f.start.max(from), f.end.min(to));
            if at < a {
                plain.push((at, a));
            }
            let entry = h.entry(f.start).or_insert_with(|| (f.generation, Vec::new()));
            if entry.0 != f.generation {
                *entry = (f.generation, Vec::new());
            }
            let wanted = missing(&entry.1, a, b);
            upload.extend(wanted.into_iter().map(|(x, y)| (x, y, f)));
            at = b;
        }
        if at < to {
            plain.push((at, to));
        }
    }
    let mut copied = 0;
    for &(a, b, f) in &upload {
        copied += copy(a, b);
        held.mark(f, a, b);
    }
    Some((plain, copied))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn final_range_copies_once_until_ended_or_remade() {
        let held = Held::default();
        let base = 0x10_0000_0000usize;
        make(Class::WcHeap, base, base + 4096, base);

        let mut copies = 0usize;
        let res = refresh(&held, base, base + 4096, |a, b| {
            copies += b - a;
            b - a
        });
        assert_eq!(res, Some((Vec::new(), 4096)));
        assert_eq!(copies, 4096);
        assert!(all_held(&held, base, base + 4096));

        let res2 = refresh(&held, base, base + 4096, |a, b| b - a);
        assert_eq!(res2, Some((Vec::new(), 0)));

        // Re-making bumps generation so next check copies again.
        make(Class::WcHeap, base, base + 4096, base);
        assert!(!all_held(&held, base, base + 4096));
        let res3 = refresh(&held, base, base + 4096, |a, b| b - a);
        assert_eq!(res3, Some((Vec::new(), 4096)));

        end_origin(Class::WcHeap, base, Ended::BufferReleased);
        assert!(!all_held(&held, base, base + 4096));
        assert!(refresh(&held, base, base + 4096, |a, b| b - a).is_none());
    }
}
