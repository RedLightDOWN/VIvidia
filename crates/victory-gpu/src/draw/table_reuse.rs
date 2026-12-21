//! Per-draw descriptor table reuse caches (`VICTORY_DESC_LIST_REUSE` and
//! `VICTORY_DESC_MEMO`) to avoid re-translating identical descriptor tables and
//! repeating record lookups within the same command list state.

use std::ffi::OsStr;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::OnceLock;

use crate::descriptor::Record;
use crate::host::{FastMap, Reuse};

const LISTS_MOST: usize = 1 << 11;
const ENTRIES_MOST: usize = 1 << 13;
const WORDS_MOST: usize = 1 << 15;
const RECORD_WORDS_MOST: usize = 1 << 14;
const NONE: u32 = u32::MAX;

/// Entry bits defining the layout shape of a table entry (`INDEX | CLASS`).
pub(super) const SHAPE: u32 = crate::tablefill::INDEX | 3 << crate::tablefill::CLASS_SHIFT;
pub(super) const WORD_TEXTURE: u64 = 1 << 32;
pub(super) const WORD_BYTES: u64 = 1 << 33;

const STAT_KEPT_LOOKED: usize = 0;
const STAT_KEPT_HITS: usize = 1;
const STAT_KEPT_STORED: usize = 2;
const STAT_RECORD_HITS: usize = 3;
const STAT_RECORD_MISSES: usize = 4;
const STAT_FLUSH_EVERY: u32 = 4096;

static STATS: [AtomicU64; 5] = [const { AtomicU64::new(0) }; 5];

std::thread_local! {
    static LOCAL_STATS: std::cell::Cell<([u64; 5], u32)> = const { std::cell::Cell::new(([0; 5], 0)) };
}

#[inline(always)]
fn add_stat(slot: usize) {
    LOCAL_STATS.with(|cell| {
        let (mut counts, mut ops) = cell.get();
        counts[slot] += 1;
        ops += 1;
        if ops >= STAT_FLUSH_EVERY {
            for i in 0..5 {
                let v = counts[i];
                if v != 0 {
                    STATS[i].fetch_add(v, Ordering::Relaxed);
                    counts[i] = 0;
                }
            }
            ops = 0;
        }
        cell.set((counts, ops));
    });
}

fn flag_on(value: Option<&OsStr>) -> bool {
    value.and_then(|s| s.to_str()).map(str::trim).is_none_or(|v| {
        !matches!(v.to_ascii_lowercase().as_str(), "0" | "off" | "false" | "no")
    })
}

fn flag_opt_in(value: Option<&OsStr>) -> bool {
    value.and_then(|s| s.to_str()).map(str::trim).is_some_and(|v| {
        matches!(v.to_ascii_lowercase().as_str(), "1" | "on" | "true" | "yes")
    })
}

/// Whether descriptor table list reuse by content (`VICTORY_DESC_LIST_REUSE=1`) is enabled.
///
/// Defaults off because in GTA6 `RecordWords` (`VICTORY_DESC_MEMO`) catches ~55% of entries
/// cheaply while full-table hashing/cloning hits only ~7% of builds.
pub(super) fn list_reuse_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = flag_opt_in(std::env::var_os("VICTORY_DESC_LIST_REUSE").as_deref());
        tracing::info!(
            target: "victory_gpu::draw",
            on,
            "table lists kept by content (VICTORY_DESC_LIST_REUSE=1 to enable)"
        );
        on
    })
}

/// Whether per-record staged word memoization (`VICTORY_DESC_MEMO`) is enabled.
pub(super) fn desc_memo_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = flag_on(std::env::var_os("VICTORY_DESC_MEMO").as_deref());
        tracing::info!(
            target: "victory_gpu::draw",
            on,
            "table lists' words by record (VICTORY_DESC_MEMO)"
        );
        on
    })
}

/// Logs per-frame `VICTORY_DESC_LIST_REUSE` and `VICTORY_DESC_MEMO` hit stats.
pub(super) fn line(frames: f64) {
    let f = frames.max(1.0);
    let looked = STATS[STAT_KEPT_LOOKED].swap(0, Ordering::Relaxed) as f64 / f;
    let hits = STATS[STAT_KEPT_HITS].swap(0, Ordering::Relaxed) as f64 / f;
    let stored = STATS[STAT_KEPT_STORED].swap(0, Ordering::Relaxed) as f64 / f;
    let rhits = STATS[STAT_RECORD_HITS].swap(0, Ordering::Relaxed) as f64 / f;
    let rmisses = STATS[STAT_RECORD_MISSES].swap(0, Ordering::Relaxed) as f64 / f;
    if looked > 0.0 || rhits + rmisses > 0.0 {
        tracing::info!(
            target: "victory_gpu::draw",
            "table reuse per frame over {f:.0} frames: lists looked {looked:.1}, kept hits {hits:.1}, stored {stored:.1}; \
             record words hits {rhits:.1}, misses {rmisses:.1}"
        );
    }
}

#[derive(Clone, Copy)]
pub(super) struct Kept {
    pub(super) layout: u64,
    pub(super) count: u32,
    next: u32,
    pub(super) words: u32,
    pub(super) entries: u32,
    pub(super) n: u32,
    pub(super) bytes: u32,
    pub(super) n_bytes: u32,
    pub(super) chunk: usize,
    pub(super) offset: u64,
}

/// Cache of built descriptor-table word lists keyed by `(layout, count, entries, raw records)`.
#[derive(Default)]
pub(super) struct KeptLists {
    under: (u64, u64, u64, usize, u64),
    heads: FastMap<u64, u32>,
    pub(super) lists: Vec<Kept>,
    pub(super) words: Vec<u32>,
    pub(super) at: Vec<u16>,
    pub(super) entries: Vec<u32>,
    pub(super) records: Vec<[u64; 4]>,
    pub(super) bytes: Vec<u16>,
    pub(super) looked: Vec<[u64; 4]>,
}

impl KeptLists {
    pub(super) fn under(&mut self, under: (u64, u64, u64, usize, u64)) {
        if self.under != under {
            self.under = under;
            self.forget();
        }
    }

    fn forget(&mut self) {
        self.heads.reuse();
        self.lists.reuse();
        self.words.reuse();
        self.at.reuse();
        self.entries.reuse();
        self.records.reuse();
        self.bytes.reuse();
    }

    pub(super) fn clear(&mut self) {
        self.under = (0, 0, 0, 0, 0);
        self.forget();
        self.looked.reuse();
    }

    /// Reads the raw 32-byte guest descriptors for `entries` in `table` and hashes their content.
    ///
    /// # Safety
    /// Every index `k = e & crate::tablefill::INDEX` in `entries` must lie within `table`'s
    /// mapped heap slots (`k < count` and `in_heap >= count`).
    pub(super) unsafe fn read(&mut self, table: u64, entries: &[u32], layout: u64, count: u32) -> u64 {
        add_stat(STAT_KEPT_LOOKED);
        self.looked.clear();
        let mut key = Key::new(layout, count, entries.len());
        for &e in entries {
            let k = e & crate::tablefill::INDEX;
            // SAFETY: caller guarantees `table + k * 32` is valid mapped heap descriptor memory.
            let record = unsafe { ((table + u64::from(k) * 32) as *const [u64; 4]).read_unaligned() };
            key.entry(e & SHAPE, &record);
            self.looked.push(record);
        }
        key.end()
    }

    #[inline]
    pub(super) fn current_record(&self, index: usize) -> [u64; 4] {
        self.looked[index]
    }

    pub(super) fn find(&self, key: u64, layout: u64, count: u32, entries: &[u32]) -> Option<u32> {
        let mut at = *self.heads.get(&key)?;
        while at != NONE {
            let kept = self.lists[at as usize];
            if kept.layout == layout && kept.count == count && kept.n as usize == entries.len() {
                let from = kept.entries as usize;
                let kept_entries = &self.entries[from..from + entries.len()];
                let shape = kept_entries.iter().zip(entries).all(|(a, b)| (a ^ b) & SHAPE == 0);
                if shape && self.records[from..from + entries.len()] == self.looked[..] {
                    add_stat(STAT_KEPT_HITS);
                    return Some(at);
                }
            }
            at = kept.next;
        }
        None
    }

    #[allow(clippy::too_many_arguments)]
    pub(super) fn insert(
        &mut self,
        key: u64,
        layout: u64,
        count: u32,
        entries: &[u32],
        words: &[u32],
        at_slots: &[u16],
        bytes: &[u16],
        chunk: usize,
        offset: u64,
        all_carries: bool,
    ) -> bool {
        let n = entries.len();
        if self.looked.len() != n
            || self.lists.len() >= LISTS_MOST
            || self.entries.len() + n > ENTRIES_MOST
            || self.words.len() + words.len() > WORDS_MOST
            || !all_carries
        {
            return false;
        }
        let at = self.lists.len() as u32;
        let next = self.heads.insert(key, at).unwrap_or(NONE);
        self.lists.push(Kept {
            layout,
            count,
            next,
            words: self.words.len() as u32,
            entries: self.entries.len() as u32,
            n: n as u32,
            bytes: self.bytes.len() as u32,
            n_bytes: bytes.len() as u32,
            chunk,
            offset,
        });
        self.words.extend_from_slice(words);
        self.at.extend_from_slice(at_slots);
        self.entries.extend_from_slice(entries);
        self.records.extend_from_slice(&self.looked);
        self.bytes.extend_from_slice(bytes);
        add_stat(STAT_KEPT_STORED);
        true
    }
}

struct Key(u64);

impl Key {
    fn new(layout: u64, count: u32, n: usize) -> Self {
        let mut key = Key(0x6C69_7374);
        key.word(layout);
        key.word(u64::from(count) << 32 | n as u64);
        key
    }

    fn entry(&mut self, shape: u32, record: &[u64; 4]) {
        self.word(u64::from(shape));
        for &w in record {
            self.word(w);
        }
    }

    fn word(&mut self, x: u64) {
        let h = (self.0 ^ x).wrapping_mul(0x9E37_79B9_7F4A_7C15);
        self.0 = h ^ (h >> 31);
    }

    fn end(self) -> u64 {
        let h = (self.0 ^ (self.0 >> 33)).wrapping_mul(0xFF51_AFD7_ED55_8CCD);
        h ^ (h >> 29)
    }
}

#[derive(Clone, Copy, Default, PartialEq, Eq, Hash)]
struct RecordKey(u64, u64, u64, u64);

impl RecordKey {
    #[inline(always)]
    fn line(self) -> usize {
        ((self.0 ^ (self.0 >> 32) ^ self.1).wrapping_mul(0x9E37_79B9_7F4A_7C15) >> 58) as usize
    }

    #[inline(always)]
    fn of(r: &Record) -> Self {
        let pair = |a: u32, b: u32| u64::from(a) | u64::from(b) << 32;
        let c = &r.carried;
        RecordKey(pair(r.i, r.generation), pair(c[0], c[1]), pair(c[2], c[3]), u64::from(c[4]))
    }
}

/// Direct-mapped + overflow cache mapping a staged `Record` to its resolved word.
#[derive(Default)]
pub(super) struct RecordWords {
    under: (u64, u64, usize, u64),
    words: FastMap<RecordKey, u64>,
    first: Vec<(RecordKey, u64)>,
    occupied: u64,
}

impl RecordWords {
    #[inline(always)]
    pub(super) fn under(&mut self, under: (u64, u64, usize, u64)) {
        if self.under != under {
            self.under = under;
            self.occupied = 0;
            self.words.reuse();
        }
    }

    #[inline(always)]
    pub(super) fn find(&self, r: &Record) -> Option<u64> {
        let key = RecordKey::of(r);
        if self.occupied != 0 {
            let line = key.line();
            if self.occupied & (1 << line) != 0 {
                let (stored, value) = self.first[line];
                if key == stored {
                    add_stat(STAT_RECORD_HITS);
                    return Some(value);
                }
            } else {
                add_stat(STAT_RECORD_MISSES);
                return None;
            }
        }
        let found = self.words.get(&key).copied();
        if found.is_some() {
            add_stat(STAT_RECORD_HITS);
        } else {
            add_stat(STAT_RECORD_MISSES);
        }
        found
    }

    pub(super) fn put(&mut self, r: &Record, value: u64) {
        if self.words.len() + self.occupied.count_ones() as usize >= RECORD_WORDS_MOST {
            return;
        }
        let key = RecordKey::of(r);
        if self.first.is_empty() {
            self.first.resize(64, Default::default());
        }
        let line = key.line();
        if self.occupied & (1 << line) == 0 || self.first[line].0 == key {
            self.occupied |= 1 << line;
            self.first[line] = (key, value);
            return;
        }
        self.words.insert(key, value);
    }

    pub(super) fn clear(&mut self) {
        self.under = (0, 0, 0, 0);
        self.occupied = 0;
        self.words.reuse();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn env_flags_honor_explicit_values() {
        assert!(flag_on(None));
        assert!(flag_on(Some(OsStr::new("1"))));
        assert!(!flag_on(Some(OsStr::new("0"))));
        assert!(!flag_on(Some(OsStr::new("off"))));
        assert!(!flag_on(Some(OsStr::new("FALSE"))));
        assert!(!flag_on(Some(OsStr::new("no"))));

        assert!(!flag_opt_in(None));
        assert!(!flag_opt_in(Some(OsStr::new("0"))));
        assert!(flag_opt_in(Some(OsStr::new("1"))));
        assert!(flag_opt_in(Some(OsStr::new("on"))));
        assert!(flag_opt_in(Some(OsStr::new("TRUE"))));
    }

    #[test]
    fn kept_lists_hash_and_invalidate_on_ground_change() {
        let mut kept = KeptLists::default();
        let raw = [[1u64, 2, 3, 4], [5, 6, 7, 8]];
        let entries = [0u32, 1u32 | (1 << crate::tablefill::CLASS_SHIFT)];
        kept.under((1, 10, 2, 3, 4));
        // SAFETY: `raw` is a live 2-slot array of `[u64; 4]` values.
        let key = unsafe { kept.read(raw.as_ptr() as u64, &entries, 0x1234, 2) };
        assert!(kept.find(key, 0x1234, 2, &entries).is_none());
        assert!(kept.insert(key, 0x1234, 2, &entries, &[11, 22], &[1, 2], &[], 7, 64, true));
        assert_eq!(kept.find(key, 0x1234, 2, &entries), Some(0));
        kept.under((1, 11, 2, 3, 4));
        assert!(kept.find(key, 0x1234, 2, &entries).is_none());
    }

    #[test]
    fn record_words_hits_direct_line_and_invalidates() {
        let mut rw = RecordWords::default();
        let r = Record { i: 42, generation: 9, carried: [1, 2, 3, 4, 5] };
        rw.under((1, 2, 3, 4));
        assert!(rw.find(&r).is_none());
        rw.put(&r, 0x1234 | WORD_TEXTURE);
        assert_eq!(rw.find(&r), Some(0x1234 | WORD_TEXTURE));
        rw.under((1, 2, 3, 5));
        assert!(rw.find(&r).is_none());
    }
}
