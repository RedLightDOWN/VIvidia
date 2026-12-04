//! Auto-repromotion for transiently demoted `gpu_owned` blocks (`VICTORY_LAZY_BACK=0` disables).
//!
//! When a Class 2 GPU-owned 64 KiB block is touched by the CPU (`handle_fault` /
//! `demote_range`), it stays demoted for `VICTORY_LAZY_BACK_EAGER` frames (default 60).
//! Once that window expires, `tick` clears its `DEMOTED` bit so `promote_declared`
//! can re-arm it. If touched again soon after returning to lazy, its eager window
//! doubles up to `VICTORY_LAZY_BACK_EAGER_MAX` frames (default 3600).

use std::collections::BTreeMap;
use std::sync::{Mutex, OnceLock};

pub(crate) fn on() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| crate::toggled!("VICTORY_LAZY_BACK"))
}

fn number(name: &str, default: u64) -> u64 {
    std::env::var(name).ok().and_then(|v| v.trim().parse().ok()).unwrap_or(default)
}

fn base() -> u64 {
    static N: OnceLock<u64> = OnceLock::new();
    *N.get_or_init(|| number("VICTORY_LAZY_BACK_EAGER", 60).max(1))
}

fn most() -> u64 {
    static N: OnceLock<u64> = OnceLock::new();
    *N.get_or_init(|| number("VICTORY_LAZY_BACK_EAGER_MAX", 3600).max(base()))
}

#[derive(Clone, Debug)]
struct Promo {
    until: u64,
    window: u64,
    lazy: bool,
}

#[derive(Default)]
pub(crate) struct Book {
    blocks: BTreeMap<usize, Promo>,
}

impl Book {
    pub(crate) fn touched(&mut self, block: usize, now: u64, base: u64, most: u64) {
        let window = match self.blocks.get(&block) {
            Some(p) if now < p.until => return,
            Some(p) if now.saturating_sub(p.until) < p.window => p.window.saturating_mul(2).min(most),
            _ => base,
        };
        self.blocks.insert(block, Promo { until: now + window, window, lazy: false });
    }

    pub(crate) fn forget(&mut self, block: usize) {
        self.blocks.remove(&block);
    }

    pub(crate) fn tick(&mut self, now: u64, mut clear: impl FnMut(usize)) -> usize {
        let mut promoted = 0usize;
        self.blocks.retain(|&block, p| {
            if !p.lazy && now >= p.until {
                p.lazy = true;
                clear(block);
                promoted += 1;
            }
            // Keep history for one `window` after going lazy for exponential backoff.
            !(p.lazy && now.saturating_sub(p.until) >= p.window)
        });
        promoted
    }
}

static BOOK: Mutex<Option<Book>> = Mutex::new(None);

pub(crate) fn touched(block: usize) {
    if !on() {
        return;
    }
    let now = crate::frame::current();
    let mut guard = BOOK.lock().unwrap_or_else(|e| e.into_inner());
    guard.get_or_insert_with(Book::default).touched(block, now, base(), most());
}

pub(crate) fn forget(block: usize) {
    if !on() {
        return;
    }
    if let Some(book) = BOOK.lock().unwrap_or_else(|e| e.into_inner()).as_mut() {
        book.forget(block);
    }
}

pub(crate) fn tick(clear: impl FnMut(usize)) {
    if !on() {
        return;
    }
    let now = crate::frame::current();
    let mut guard = BOOK.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(book) = guard.as_mut() {
        book.tick(now, clear);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demoted_block_re_promotes_and_backs_off() {
        let mut book = Book::default();
        let mut cleared = Vec::new();
        book.touched(42, 10, 60, 3600);
        assert_eq!(book.tick(69, |b| cleared.push(b)), 0);
        assert_eq!(book.tick(70, |b| cleared.push(b)), 1);
        assert_eq!(cleared, vec![42]);

        // Touched again within window (60 frames after 70): window doubles to 120.
        book.touched(42, 80, 60, 3600);
        assert_eq!(book.tick(199, |b| cleared.push(b)), 0);
        assert_eq!(book.tick(200, |b| cleared.push(b)), 1);
        assert_eq!(cleared, vec![42, 42]);

        // Forget removes immediately.
        book.touched(99, 210, 60, 3600);
        book.forget(99);
        assert_eq!(book.tick(300, |b| cleared.push(b)), 0);
    }
}
