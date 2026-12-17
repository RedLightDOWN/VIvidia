//! Thread-local direct-mapped cache for decoded transient descriptor table layouts.

use std::cell::RefCell;

use super::CLASS_SHIFT;

const LIMIT: usize = 64;
const SLOTS: usize = 16;

type Runs = [(u32, u32); 3];

struct Plan {
    count: u32,
    runs: Runs,
    words: [u8; LIMIT * 4],
    slots: [u32; LIMIT],
}

impl Plan {
    const EMPTY: Self = Self {
        count: 0,
        runs: [(0, 0); 3],
        words: [0; LIMIT * 4],
        slots: [0; LIMIT],
    };

    fn append(&mut self, count: u32, runs: Runs, raw: &[u8], out: &mut Vec<u32>) -> bool {
        let n = raw.len() / 4;
        if self.count != count || self.runs != runs || &self.words[..raw.len()] != raw {
            let mut words = raw.chunks_exact(4);
            let mut slots = self.slots.iter_mut();
            for (class, len) in runs {
                for (slot, word) in slots.by_ref().zip(words.by_ref()).take(len as usize) {
                    let k = u32::from(u16::from_le_bytes([word[2], word[3]])) & 0x3ff;
                    if k >= count {
                        self.runs = Self::EMPTY.runs;
                        return false;
                    }
                    *slot = k | class << CLASS_SHIFT;
                }
            }
            self.words[..raw.len()].copy_from_slice(raw);
            self.count = count;
            self.runs = runs;
        }
        out.extend_from_slice(&self.slots[..n]);
        true
    }
}

thread_local! {
    static PLANS: RefCell<[Plan; SLOTS]> = const { RefCell::new([const { Plan::EMPTY }; SLOTS]) };
}

/// Decodes transient layout entries at `layout + 24` into `out` via the thread-local cache.
///
/// # Safety
/// `layout` must point to a valid live title table layout with at least `sum(runs.1)` 32-bit
/// entry descriptors starting at offset `24`.
pub(super) unsafe fn append(layout: u64, count: u32, runs: Runs, out: &mut Vec<u32>) -> bool {
    let n: usize = runs.iter().map(|r| r.1 as usize).sum();
    if n == 0 || n > LIMIT {
        return false;
    }
    // SAFETY: caller guarantees `layout + 24` covers `n` 32-bit words of static/live layout data.
    let raw = unsafe { std::slice::from_raw_parts((layout + 24) as *const u8, n * 4) };
    let slot = ((layout >> 3) ^ (layout >> 9)) as usize % SLOTS;
    PLANS.with_borrow_mut(|plans| plans[slot].append(count, runs, raw, out))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cached_plan_matches_decoded_slots() {
        let mut plan = Plan::EMPTY;
        // 3 words: SRV @ slot 2, UAV @ slot 5, CBV @ slot 1
        let words: [u32; 3] = [2 << 16, 5 << 16, 1 << 16];
        let raw: &[u8] = unsafe { std::slice::from_raw_parts(words.as_ptr().cast(), words.len() * 4) };
        let runs = [(super::super::SRV, 1), (super::super::UAV, 1), (super::super::CBV, 1)];
        let mut out1 = Vec::new();
        assert!(plan.append(8, runs, raw, &mut out1));
        let mut out2 = Vec::new();
        assert!(plan.append(8, runs, raw, &mut out2));
        assert_eq!(out1, out2);
        assert_eq!(
            out1,
            [
                2 | (super::super::SRV << CLASS_SHIFT),
                5 | (super::super::UAV << CLASS_SHIFT),
                1 | (super::super::CBV << CLASS_SHIFT),
            ]
        );
    }

    #[test]
    fn out_of_range_entry_falls_back_cleanly() {
        let mut plan = Plan::EMPTY;
        let words: [u32; 1] = [9 << 16];
        let raw: &[u8] = unsafe { std::slice::from_raw_parts(words.as_ptr().cast(), 4) };
        let runs = [(super::super::SRV, 1), (super::super::UAV, 0), (super::super::CBV, 0)];
        let mut out = Vec::new();
        assert!(!plan.append(4, runs, raw, &mut out));
        assert!(out.is_empty());
    }
}
