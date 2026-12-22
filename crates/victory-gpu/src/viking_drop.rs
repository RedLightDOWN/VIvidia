//! Multi-frame grace for non-lasting graphics pipelines still being compiled by
//! background workers (`VICTORY_PIPELINE_DROP_MS` / `VIKING_PIPELINE_DROP_MS`,
//! default 3000 ms, 8 distinct title frames, 10x ceiling).
//!
//! With a single-frame drop (`dropped_once`), an uncached graphics pipeline
//! that missed the per-frame budget on frame 1 forced the render thread to
//! stall and compile it synchronously on frame 2. Keeping it out of draws for
//! up to the grace window lets background workers finish compiling without
//! hitching the render thread, while lasting pipelines (compute and bake
//! draws) and `cullfirst` shaders still wait in full.

use crate::FastHashMap as HashMap;
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};

/// The switch (`0` restores single-frame drop / default wait).
pub(crate) const SWITCH: &str = "VICTORY_PIPELINE_DROP_MS";
const LEGACY_SWITCH: &str = "VIKING_PIPELINE_DROP_MS";

/// Pipelines remembered at once; past it the oldest knowledge is dropped.
const MOST: usize = 4096;

/// Default grace window when the switch is unset (0 = disabled to prevent
/// 3-second model pop-in when uncached graphics pipelines compile).
const GRACE_MS: u64 = 0;

/// Default per-frame worker wait budget when `VICTORY_PIPELINE_WAIT_MS` is unset
/// and the grace window is active.
const BUDGET_MS: &str = "1";

fn parse(raw: Option<&str>) -> Option<Duration> {
    let ms = match raw.map(str::trim) {
        Some("on" | "ON") => 3000,
        Some(v) if !v.is_empty() => v.parse::<u64>().ok().unwrap_or(GRACE_MS),
        _ => GRACE_MS,
    };
    (ms > 0).then(|| Duration::from_millis(ms))
}

pub(crate) fn budget(raw: Option<String>) -> Option<String> {
    budget_for(raw, grace().is_some())
}

fn budget_for(raw: Option<String>, grace_on: bool) -> Option<String> {
    raw.or_else(|| grace_on.then(|| BUDGET_MS.to_owned()))
}

fn grace() -> Option<Duration> {
    static GRACE: OnceLock<Option<Duration>> = OnceLock::new();
    *GRACE.get_or_init(|| {
        let raw = std::env::var(SWITCH).ok().or_else(|| std::env::var(LEGACY_SWITCH).ok());
        let grace = parse(raw.as_deref());
        if let Some(grace) = grace {
            tracing::info!(
                grace_ms = grace.as_millis() as u64,
                "pipelines: non-lasting graphics pipelines keep multi-frame compile grace ({SWITCH})"
            );
        }
        grace
    })
}

/// Distinct title frames a pipeline's draw must have been left out in before its grace can be
/// used up (with the time passed as well).
const FRAMES: u32 = 8;

/// The grace times this, in time alone, ends a pipeline's grace whatever the frames.
const CEILING: u32 = 10;

/// What is known of one pipeline that has lost draws to the budget.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Lost {
    first: Instant,
    frame: u64,
    frames: u32,
}

impl Lost {
    fn new(now: Instant, frame: u64) -> Self {
        Self { first: now, frame, frames: 1 }
    }

    fn note(&mut self, frame: u64) {
        if frame != self.frame {
            self.frame = frame;
            self.frames = self.frames.saturating_add(1);
        }
    }
}

fn used_up(lost: &Lost, now: Instant, grace: Duration) -> bool {
    let passed = now.saturating_duration_since(lost.first);
    (passed >= grace && lost.frames >= FRAMES) || passed >= grace.saturating_mul(CEILING)
}

static FIRST: Mutex<Option<HashMap<usize, Lost>>> = Mutex::new(None);

/// A pipeline, known by `key`, has just lost a draw to the frame's budget:
/// returns `true` once its grace is over so the next ask waits in full.
pub(crate) fn over(key: usize) -> bool {
    let Some(grace) = grace() else { return true };
    let now = Instant::now();
    let frame = crate::frame::current();
    let mut held = FIRST.lock().unwrap_or_else(|e| e.into_inner());
    let first = held.get_or_insert_with(HashMap::default);
    if first.len() >= MOST && !first.contains_key(&key) {
        first.clear();
    }
    let lost = first.entry(key).or_insert_with(|| Lost::new(now, frame));
    lost.note(frame);
    if used_up(lost, now, grace) {
        first.remove(&key);
        true
    } else {
        false
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_defaults_to_disabled_and_allows_explicit_grace() {
        assert_eq!(parse(None), None);
        assert_eq!(parse(Some("")), None);
        assert_eq!(parse(Some("on")), Some(Duration::from_millis(3000)));
        assert_eq!(parse(Some(" 1500 ")), Some(Duration::from_millis(1500)));
        assert_eq!(parse(Some("0")), None);
        assert_eq!(parse(Some(" 0 ")), None);
    }

    #[test]
    fn budget_defaults_to_1_ms_only_when_grace_on() {
        assert_eq!(budget_for(None, true).as_deref(), Some(BUDGET_MS));
        assert_eq!(budget_for(None, false), None);
        assert_eq!(budget_for(Some("5".to_owned()), true).as_deref(), Some("5"));
        assert_eq!(budget_for(Some("0".to_owned()), true).as_deref(), Some("0"));
    }

    #[test]
    fn grace_requires_both_duration_and_distinct_frames_or_ceiling() {
        let grace = Duration::from_millis(3000);
        let t0 = Instant::now();
        let mut lost = Lost::new(t0, 100);
        for _ in 0..20 {
            lost.note(100);
        }
        assert!(!used_up(&lost, t0 + Duration::from_millis(5000), grace));
        for f in 101..107 {
            lost.note(f);
        }
        assert!(!used_up(&lost, t0 + Duration::from_millis(5000), grace));
        lost.note(107);
        assert!(used_up(&lost, t0 + Duration::from_millis(3000), grace));
        let stuck = Lost::new(t0, 1);
        assert!(used_up(&stuck, t0 + Duration::from_millis(30_000), grace));
    }
}
