//! A cheaper front pass (`VICTORY_FRONT_FAST=1`; off by default):
//! - **longest first**: items likely to be long (copies >= [`LONG`] bytes,
//!   divided 256 KiB pieces, and textures likely to be read) are claimed first,
//!   longest first, one per claim so no slow tail stalls the join;
//! - **the rest in blocks**: short copies and checks are claimed up to [`BLOCK`]
//!   items at a time, adding [`Tally`] to the shared `PREPARING` counters once
//!   per claim instead of once per item.

use super::PREPARING;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::OnceLock;

/// A copy span of this many bytes or more counts as a long item.
pub(crate) const LONG: usize = 1 << 20;

/// Maximum short/remainder items per claim.
pub(crate) const BLOCK: usize = 64;

/// Whether the fast front pass is active (`VICTORY_FRONT_FAST=1`).
pub(crate) fn on() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("VICTORY_FRONT_FAST").is_some_and(|v| v == "1"))
}

/// The claims a front pass made: total claims and how many were long items.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Claims {
    pub(crate) claims: usize,
    pub(crate) long: usize,
}

/// Per-claim accumulation of `PREPARING` counters, flushed once per claim.
#[derive(Default)]
pub(crate) struct Tally {
    pub(crate) preparing: [u64; 4],
}

impl Tally {
    pub(crate) fn add(&self) {
        for (slot, &n) in PREPARING.iter().zip(&self.preparing) {
            if n > 0 {
                slot.fetch_add(n, Ordering::Relaxed);
            }
        }
    }
}

/// Longest-first + batched claiming plan over `0..n`.
#[derive(Debug)]
pub(crate) struct Plan {
    /// Item indices: long ones first in descending weight (ties preserve original
    /// order), followed by the rest in original order.
    pub(crate) order: Vec<usize>,
    /// Number of long items at the front of `order` (one item per claim).
    pub(crate) long: usize,
    /// Items per claim for the remaining short items.
    pub(crate) block: usize,
}

impl Plan {
    /// Builds a plan for `weights` (`0` = short/remainder) across `threads`.
    pub(crate) fn new(weights: impl Iterator<Item = u64>, threads: usize) -> Plan {
        let (mut long, mut rest) = (Vec::new(), Vec::new());
        for (i, w) in weights.enumerate() {
            if w > 0 {
                long.push((w, i));
            } else {
                rest.push(i);
            }
        }
        // Stable sort preserves original order on equal weights.
        long.sort_by_key(|a| std::cmp::Reverse(a.0));
        let block = block_for(rest.len(), threads);
        Plan::with_block(long.into_iter().map(|(_, i)| i).collect(), rest, block)
    }

    /// Creates a plan with explicit `long` indices, `rest` indices, and `block` size.
    pub(crate) fn with_block(long: Vec<usize>, rest: Vec<usize>, block: usize) -> Plan {
        let n = long.len();
        let mut order = long;
        order.extend(rest);
        Plan {
            order,
            long: n,
            block: block.max(1),
        }
    }

    /// Total number of claims covering all items.
    pub(crate) fn claims(&self) -> usize {
        self.long + (self.order.len() - self.long).div_ceil(self.block)
    }

    /// Item indices assigned to claim `c` (`c < self.claims()`).
    pub(crate) fn claim(&self, c: usize) -> &[usize] {
        if c < self.long {
            return &self.order[c..c + 1];
        }
        let from = self.long + (c - self.long) * self.block;
        &self.order[from..(from + self.block).min(self.order.len())]
    }
}

/// Target batch size for remaining items (~8 claims per helper thread, capped at [`BLOCK`]).
pub(crate) fn block_for(rest: usize, threads: usize) -> usize {
    (rest / (threads.max(1) * 8)).clamp(1, BLOCK)
}

/// Weight for a span `[from, to)` (`len` if `>= LONG`, else `0`).
pub(crate) fn span_weight(from: usize, to: usize) -> u64 {
    let len = to.saturating_sub(from);
    if len >= LONG { len as u64 } else { 0 }
}

/// Refreshes `[from, to)` of a copy and returns `(microseconds, copied_bytes)`
/// without touching the shared `PREPARING` counters.
pub(crate) fn update_quiet(shadow: &crate::shadow::Shadow, from: usize, to: usize) -> (u64, usize) {
    let started = std::time::Instant::now();
    let _one = crate::timeline::span("a copy's refresh");
    let copied = shadow.update(from, to - from);
    let us = started.elapsed().as_micros() as u64;
    #[cfg(feature = "diagnostics")]
    crate::copystat::range(from, to - from, us, 0);
    (us, copied)
}

/// Passes, fast passes, items, claims, long items, nanoseconds spent.
static COUNT: [AtomicU64; 6] = [const { AtomicU64::new(0) }; 6];

/// Records metrics for a front pass.
pub(crate) fn count(fast: bool, items: usize, claims: Claims, took_ns: u64) {
    COUNT[0].fetch_add(1, Ordering::Relaxed);
    COUNT[1].fetch_add(u64::from(fast), Ordering::Relaxed);
    COUNT[2].fetch_add(items as u64, Ordering::Relaxed);
    COUNT[3].fetch_add(claims.claims as u64, Ordering::Relaxed);
    COUNT[4].fetch_add(claims.long as u64, Ordering::Relaxed);
    COUNT[5].fetch_add(took_ns, Ordering::Relaxed);
}

/// Logs per-frame front-pass statistics in `submit_split_line`.
pub(super) fn line(frames: f64) {
    let n: [u64; 6] = std::array::from_fn(|i| COUNT[i].swap(0, Ordering::Relaxed));
    if n[0] == 0 {
        return;
    }
    let frames = frames.max(1.0);
    let per = |i: usize| n[i] as f64 / frames;
    let ms = n[5] as f64 / 1e6 / frames;
    tracing::info!(
        "the front pass joined at once, per frame (VICTORY_FRONT_FAST={}): {:.1} passes ({:.1} fast), {:.0} items in {:.0} claims ({:.1} long first), {ms:.2} ms",
        if on() { "1" } else { "0" },
        per(0),
        per(1),
        per(2),
        per(3),
        per(4),
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plan_orders_long_descending_preserves_ties_and_batches_rest() {
        // Indices: 0 (short), 1 (2 MiB), 2 (short), 3 (4 MiB), 4 (2 MiB), 5 (short), 6 (short)
        let weights = [0, 2 << 20, 0, 4 << 20, 2 << 20, 0, 0];
        let plan = Plan::new(weights.into_iter(), 1);
        assert_eq!(plan.long, 3);
        // First 3 claims are long items: idx 3 (4M), idx 1 (2M), idx 4 (2M, tie preserved)
        assert_eq!(plan.claim(0), &[3]);
        assert_eq!(plan.claim(1), &[1]);
        assert_eq!(plan.claim(2), &[4]);
        // Remaining 4 short items with threads=1 => block_for(4, 1) = (4/8).clamp(1,64) = 1
        let mut seen: Vec<usize> = (0..plan.claims()).flat_map(|c| plan.claim(c).iter().copied()).collect();
        assert_eq!(seen.len(), 7);
        seen.sort_unstable();
        assert_eq!(seen, vec![0, 1, 2, 3, 4, 5, 6]);
    }

    #[test]
    fn plan_batches_large_rest_into_blocks() {
        let rest_count = 200;
        let weights = (0..rest_count).map(|i| if i == 50 { 2 << 20 } else { 0 });
        let plan = Plan::new(weights, 4);
        assert_eq!(plan.long, 1);
        assert_eq!(plan.claim(0), &[50]);
        assert_eq!(plan.block, block_for(rest_count - 1, 4));
        assert!(plan.block > 1 && plan.block <= BLOCK);
        let mut seen: Vec<usize> = (0..plan.claims()).flat_map(|c| plan.claim(c).iter().copied()).collect();
        seen.sort_unstable();
        assert_eq!(seen, (0..rest_count).collect::<Vec<_>>());
    }
}
