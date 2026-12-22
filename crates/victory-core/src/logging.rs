//! One tracing setup for every binary.
//!
//! Filter with `VICTORY_LOG` (falls back to `RUST_LOG`), e.g.
//! `VICTORY_LOG=victory_loader=trace,info`. A plain release build logs info
//! and above whatever the filter asks for; a build with the `diagnostics`
//! feature can log every level and by default logs the layer's own debug
//! lines too.
//!
//! # Levels
//!
//! - `error`: something failed and has consequences the layer cannot
//!   cover (the device is removed, a call with no fallback fails).
//! - `warn`: something went wrong or is not supported and the layer fell
//!   back in a way that may show (a feature refused, a file missing, a view
//!   left null). Once per kind, with a count if it repeats; never for an
//!   expected event.
//! - `info`, what a release build shows: what is running (build, console,
//!   title, device, the settings and switches in effect, the upscaler),
//!   milestones (the world is running, the title exited), and the periodic
//!   frame line with the presents' timing. A few dozen lines at the start,
//!   then a few lines each report.
//! - `debug`, what a diagnostics build shows: the periodic reports of
//!   counters, once-per-kind notes, the debugging switches' states, and
//!   events that come at most a few hundred times a run.
//! - `trace`: one line per object, call or frame beyond that; shown only
//!   when `VICTORY_LOG` asks for it.
//!
//! # Form
//!
//! - A message starts with its subject and a colon (`copy queue: ...`,
//!   `pipelines: ...`): the thing it is about, in plain words, not the
//!   module, which the target already names.
//! - Then what happened, in plain words. A report says what it counts and
//!   over what (`per frame`, `since the last line`).
//! - Every number has a label and a unit (`sent 12.3 MB/frame`,
//!   `waited 0.4 ms`); identifiers are fields (`hash=...`).
//! - No history and no commentary: no "as before", run names, or why the
//!   code is as it is. That is for comments.
//! - A count that shows a wrong premise when it is not 0 says `expected 0`.
//! - A long report continues on lines indented two spaces; no line much
//!   past 200 characters.

use std::fs::File;
use std::io::{self, BufWriter, Write};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc::{self, Receiver, SyncSender, TrySendError};
use std::sync::{Arc, Mutex, OnceLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use tracing_subscriber::EnvFilter;
use tracing_subscriber::filter::LevelFilter;
use tracing_subscriber::fmt::MakeWriter;
use tracing_subscriber::layer::SubscriberExt;
use tracing_subscriber::util::SubscriberInitExt;

/// The most verbose level this build can log.
const CAP: LevelFilter = if cfg!(feature = "diagnostics") {
    LevelFilter::TRACE
} else {
    LevelFilter::INFO
};

/// The filter without `VICTORY_LOG`: info, and in a diagnostics build the
/// debug lines of the layer's own crates (every target starting `larp`).
const DEFAULT: &str = if cfg!(feature = "diagnostics") {
    "info,larp=debug"
} else {
    "info"
};

const QUEUE_CAP: usize = 1024;
const BATCH_SIZE: usize = 64;
const FLUSH_TIMEOUT: Duration = Duration::from_millis(500);
const ERROR_TIMEOUT: Duration = Duration::from_millis(250);
const DIRECT_MODE: u64 = 1 << 63;

static ACTIVE_TX: OnceLock<Arc<Queue>> = OnceLock::new();

thread_local! {
    static DIRECT_STDERR: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

enum LogMsg {
    Line(Vec<u8>),
    Error(Arc<Mutex<Option<Vec<u8>>>>),
    Flush(SyncSender<()>),
}

struct ShutdownGuard(Option<JoinHandle<()>>);

impl Drop for ShutdownGuard {
    fn drop(&mut self) {
        if let Some(worker) = self.0.take() {
            let _ = worker.join();
        }
    }
}

struct Queue {
    tx: SyncSender<LogMsg>,
    dropped: Arc<AtomicU64>,
    submitted: AtomicU64,
    written: Arc<AtomicU64>,
    _worker: ShutdownGuard,
}

impl Queue {
    fn start(stderr: impl Write + Send + 'static, file: Option<Arc<File>>) -> io::Result<Self> {
        let (tx, rx) = mpsc::sync_channel(QUEUE_CAP);
        let dropped = Arc::new(AtomicU64::new(0));
        let count = dropped.clone();
        let written = Arc::new(AtomicU64::new(0));
        let completed = written.clone();
        let worker = thread::Builder::new()
            .name("victory-log".into())
            .spawn(move || drain(rx, &count, &completed, stderr, file.as_deref()))?;
        Ok(Self {
            tx,
            dropped,
            submitted: AtomicU64::new(0),
            written,
            _worker: ShutdownGuard(Some(worker)),
        })
    }

    fn reserve(&self) -> bool {
        self.submitted
            .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
                (n & DIRECT_MODE == 0).then_some(n + 1)
            })
            .is_ok()
    }

    fn enqueue_line(&self, buf: Vec<u8>) {
        if self.tx.try_send(LogMsg::Line(buf)).is_err() {
            self.submitted.fetch_sub(1, Ordering::Relaxed);
            self.dropped.fetch_add(1, Ordering::Relaxed);
        }
    }

    fn wait_drained(&self, timeout: Duration) -> bool {
        let mut target = self.submitted.load(Ordering::Relaxed) & !DIRECT_MODE;
        let start = Instant::now();
        while self.written.load(Ordering::Relaxed) < target {
            if start.elapsed() >= timeout {
                return false;
            }
            thread::yield_now();
            target = target.min(self.submitted.load(Ordering::Relaxed) & !DIRECT_MODE);
        }
        true
    }

    fn shutdown(&self, timeout: Duration) {
        if self.submitted.fetch_or(DIRECT_MODE, Ordering::Relaxed) & DIRECT_MODE == 0 {
            DIRECT_STDERR.set(self.wait_drained(timeout));
        }
    }

    fn flush(&self, timeout: Duration) -> bool {
        let deadline = Instant::now() + timeout;
        let (ack, done) = mpsc::sync_channel(1);
        let mut msg = LogMsg::Flush(ack);
        loop {
            match self.tx.try_send(msg) {
                Ok(()) => {
                    return done
                        .recv_timeout(deadline.saturating_duration_since(Instant::now()))
                        .is_ok();
                }
                Err(TrySendError::Full(retry)) if Instant::now() < deadline => {
                    msg = retry;
                    thread::sleep(Duration::from_millis(1));
                }
                Err(_) => return false,
            }
        }
    }
}

fn drain(
    rx: Receiver<LogMsg>,
    dropped: &AtomicU64,
    written: &AtomicU64,
    stderr: impl Write,
    file: Option<&File>,
) {
    let mut stderr = BufWriter::with_capacity(64 * 1024, stderr);
    let mut file = file.map(|f| BufWriter::with_capacity(64 * 1024, f));
    let mut pending_acks: Vec<SyncSender<()>> = Vec::new();
    let write_one = |stderr: &mut BufWriter<_>, file: &mut Option<BufWriter<&File>>, buf: &[u8]| {
        let _ = stderr.write_all(buf);
        if let Some(f) = file.as_mut() {
            let _ = f.write_all(buf);
        }
    };
    let flush_all = |stderr: &mut BufWriter<_>, file: &mut Option<BufWriter<&File>>, acks: &mut Vec<SyncSender<()>>| {
        let d = dropped.swap(0, Ordering::Relaxed);
        if d > 0 {
            let msg = format!("WARN victory_core::logging: dropped {d} log line(s)\n");
            let _ = stderr.write_all(msg.as_bytes());
            if let Some(f) = file.as_mut() {
                let _ = f.write_all(msg.as_bytes());
            }
        }
        let _ = stderr.flush();
        if let Some(f) = file.as_mut() {
            let _ = f.flush();
        }
        for ack in acks.drain(..) {
            let _ = ack.try_send(());
        }
    };
    while let Ok(first) = rx.recv() {
        let mut count = 0u64;
        let mut handle = |msg: LogMsg| match msg {
            LogMsg::Line(buf) => {
                write_one(&mut stderr, &mut file, &buf);
                count += 1;
            }
            LogMsg::Error(pending) => {
                if let Some(buf) = pending.lock().unwrap_or_else(|e| e.into_inner()).take() {
                    write_one(&mut stderr, &mut file, &buf);
                    count += 1;
                }
            }
            LogMsg::Flush(ack) => {
                pending_acks.push(ack);
            }
        };
        handle(first);
        for _ in 1..BATCH_SIZE {
            match rx.try_recv() {
                Ok(msg) => handle(msg),
                Err(_) => break,
            }
        }
        drop(handle);
        flush_all(&mut stderr, &mut file, &mut pending_acks);
        if count > 0 {
            written.fetch_add(count, Ordering::Release);
        }
    }
    flush_all(&mut stderr, &mut file, &mut pending_acks);
}

struct AsyncMakeWriter {
    queue: Option<Arc<Queue>>,
    file: Option<Arc<File>>,
}

impl AsyncMakeWriter {
    fn new(file: Option<File>) -> Self {
        let file = file.map(Arc::new);
        let sync_mode = matches!(
            std::env::var("VICTORY_SYNC_LOG").ok().as_deref().map(str::trim),
            Some("1" | "true" | "on" | "yes")
        );
        let queue = if sync_mode {
            None
        } else {
            match Queue::start(io::stderr(), file.clone()) {
                Ok(q) => Some(Arc::new(q)),
                Err(error) => {
                    eprintln!("logging: cannot start worker: {error}, continuing synchronously");
                    None
                }
            }
        };
        Self { queue, file }
    }

    fn write_file(&self, buf: &[u8]) {
        if let Some(mut f) = self.file.as_deref() {
            let _ = f.write_all(buf);
        }
    }

    fn direct(&self, buf: &[u8]) {
        self.write_file(buf);
        let _ = io::stderr().write_all(buf);
    }

    fn submit(&self, buf: Vec<u8>, urgent: bool) {
        let Some(queue) = &self.queue else {
            return self.direct(&buf);
        };
        if !queue.reserve() {
            return if DIRECT_STDERR.get() {
                self.direct(&buf)
            } else {
                self.write_file(&buf)
            };
        }
        if !urgent {
            queue.enqueue_line(buf);
            return;
        }
        let pending = Arc::new(Mutex::new(Some(buf)));
        let queued = queue.tx.try_send(LogMsg::Error(pending.clone())).is_ok();
        if !queued || !queue.flush(ERROR_TIMEOUT) {
            let buf = pending.lock().unwrap_or_else(|e| e.into_inner()).take();
            if let Some(buf) = buf {
                self.write_file(&buf);
                queue.submitted.fetch_sub(1, Ordering::Relaxed);
            }
        }
    }
}

struct LineWriter<'a> {
    output: &'a AsyncMakeWriter,
    buf: Vec<u8>,
    urgent: bool,
}

impl Write for LineWriter<'_> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.buf.extend_from_slice(buf);
        Ok(buf.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

impl Drop for LineWriter<'_> {
    fn drop(&mut self) {
        if !self.buf.is_empty() {
            let buf = std::mem::take(&mut self.buf);
            self.output.submit(buf, self.urgent);
        }
    }
}

impl<'a> MakeWriter<'a> for AsyncMakeWriter {
    type Writer = LineWriter<'a>;

    fn make_writer(&'a self) -> Self::Writer {
        LineWriter {
            output: self,
            buf: Vec::with_capacity(256),
            urgent: false,
        }
    }

    fn make_writer_for(&'a self, meta: &tracing::Metadata<'_>) -> Self::Writer {
        let mut writer = self.make_writer();
        writer.urgent = *meta.level() == tracing::Level::ERROR;
        writer
    }
}

/// Drain queued log lines before exit or panic teardown.
pub fn flush() {
    if let Some(queue) = ACTIVE_TX.get()
        && queue.submitted.load(Ordering::Relaxed) & DIRECT_MODE == 0
    {
        queue.flush(FLUSH_TIMEOUT);
    }
}

/// Stop queueing and give the worker one flush deadline to finish.
pub fn shutdown() {
    if let Some(queue) = ACTIVE_TX.get() {
        queue.shutdown(FLUSH_TIMEOUT);
    }
}

/// Best-effort lock-free drain for crash handlers.
pub fn wait_drained_lockfree(max_ms: u64) {
    if let Some(queue) = ACTIVE_TX.get() {
        queue.wait_drained(Duration::from_millis(max_ms.min(150)));
    }
}

pub fn init() {
    let filter = std::env::var("VICTORY_LOG")
        .or_else(|_| std::env::var("RUST_LOG"))
        .ok()
        .and_then(|v| EnvFilter::try_new(v).ok())
        .unwrap_or_else(|| EnvFilter::new(DEFAULT));
    let log_file = std::env::var_os("VICTORY_LOG_FILE")
        .filter(|v| !v.is_empty())
        .and_then(|path| std::fs::OpenOptions::new().create(true).append(true).open(path).ok());
    let writer = AsyncMakeWriter::new(log_file);
    let queue = writer.queue.clone();
    if tracing_subscriber::registry()
        .with(CAP)
        .with(filter)
        .with(
            tracing_subscriber::fmt::layer()
                .with_target(true)
                .with_ansi(false)
                .with_writer(writer),
        )
        .try_init()
        .is_ok()
        && let Some(queue) = queue
    {
        let _ = ACTIVE_TX.set(queue);
    }
}
