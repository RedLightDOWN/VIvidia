//! Reflex (NVIDIA's low latency mode): the driver holds the title's update
//! thread at the start of a game tick until the card can take the frame that
//! tick makes, so the frame's input is read as late as it can be and no
//! frame waits in the queue behind another.
//!
//! The driver needs two things from an application: a call in which it may
//! sleep, just before a frame's simulation reads its input, and markers that
//! say where a frame's simulation, its submission and its present begin and
//! end, each with the frame's number. The title has neither (a console has
//! no such driver), so the layer gives both from what it knows of the
//! title's frame:
//!
//! - The sleep and the simulation's markers stand around the title's
//!   in-game tick (`victory_game::hooks::Hooks::ingame_tick`), on its update
//!   thread: the tick runs the job graph that reads the pads, updates the
//!   game, then waits for the render thread and builds the frame's draws.
//! - The submission begins where the title's submit thread begins a frame
//!   (the origin event, [`crate::frame`]) and ends at its present; the
//!   present's markers stand around the layer's present of it. With frame
//!   generation that is where the frame is handed over: the driver puts the
//!   number on the swap chain's next present, whichever picture that shows.
//!
//! A frame's number is given at its tick and has to stand on its present,
//! which another thread makes a tick or two later. It goes there with the
//! frame, by the three places where the title hands a frame on:
//!
//! - The update thread flips the frame heaps once in the tick, when the
//!   render thread has finished the frame before and before it is let into
//!   this one ([`frame_built`]): the tick's number waits there for the
//!   render thread. A number still waiting from an earlier flip is of a
//!   frame the render thread never began.
//! - The render thread begins a frame by posting its token item to the
//!   submit thread ([`frame_posted`], `Hooks::post_frame_token`): the
//!   number joins a queue in the items' order, or with no number waiting
//!   (a frame no tick built: the loading screen) a new one does.
//! - The submit thread runs that item as the origin event and takes the
//!   queue's oldest number; the present that follows carries it.
//!
//! A tick that builds no frame (a change of the game's state) marks a
//! simulation whose number no present takes.
//!
//! The calls are NVAPI's (`nvapi64.dll`): the driver's own on Windows, and
//! under Proton dxvk-nvapi's, which hands them to vkd3d-proton's low latency
//! device (`VK_NV_low_latency2`). dxvk-nvapi numbers the frames anew in the
//! order it first sees each; vkd3d-proton takes the number 0 as none,
//! expects the presents' numbers to rise, and gives each submission the
//! lowest number of a simulation start above the last present's end. Numbers
//! from one counter, first marked at their ticks and presented in the ticks'
//! order, meet all of it; where frames of ticks and frames of none mix (into
//! and out of the loading screen) a present can come out of order, and
//! vkd3d-proton then leaves it without a number.
//!
//! The mode is asked for ([`set`]: off, on, or on with boost, which also
//! holds the card at its highest clock whatever the load) by the layer's
//! settings, at the start and from its menu while the title runs. What is
//! asked for is given to the driver by the title's thread that next comes
//! to a tick, an origin event or a present, so NVAPI is first called where
//! the host device is sure to be there, and is not loaded at all while the
//! mode stays off.

use std::collections::VecDeque;
use std::ffi::c_void;
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicU64, Ordering::Relaxed};
use std::sync::{Mutex, OnceLock, PoisonError};
use std::time::Instant;

use windows::core::Interface;

/// NVAPI's functions, by their numbers for `nvapi_QueryInterface`.
const INITIALIZE: u32 = 0x0150_E828;
const SET_SLEEP_MODE: u32 = 0xAC1C_A9E0;
const SLEEP: u32 = 0x852C_D1D2;
const SET_LATENCY_MARKER: u32 = 0xD998_4C05;
const GET_LATENCY: u32 = 0x1A58_7F9C;

/// `NV_LATENCY_RESULT_PARAMS_V1::FrameReport`.
#[repr(C)]
#[derive(Clone, Copy)]
struct FrameReport {
    frame: u64,
    input_sample: u64,
    simulation: [u64; 2],
    submit: [u64; 2],
    present: [u64; 2],
    driver: [u64; 2],
    os_queue: [u64; 2],
    gpu_start: u64,
    gpu_end: u64,
    gpu_active_us: u32,
    gpu_frame_us: u32,
    reserved: [u8; 120],
}

impl FrameReport {
    const ZERO: Self = Self {
        frame: 0,
        input_sample: 0,
        simulation: [0; 2],
        submit: [0; 2],
        present: [0; 2],
        driver: [0; 2],
        os_queue: [0; 2],
        gpu_start: 0,
        gpu_end: 0,
        gpu_active_us: 0,
        gpu_frame_us: 0,
        reserved: [0; 120],
    };

    fn has_gpu_times(&self) -> bool {
        self.gpu_start != 0 && self.gpu_end > self.gpu_start && self.gpu_active_us != 0
    }
}

const REPORTS: usize = 64;

#[repr(C)]
struct LatencyResults {
    version: u32,
    reports: [FrameReport; REPORTS],
    reserved: [u8; 32],
}

const _: () = {
    use std::mem::offset_of;
    assert!(size_of::<FrameReport>() == 240);
    assert!(offset_of!(FrameReport, gpu_start) == 96);
    assert!(offset_of!(FrameReport, gpu_end) == 104);
    assert!(offset_of!(FrameReport, gpu_active_us) == 112);
    assert!(offset_of!(FrameReport, gpu_frame_us) == 116);
    assert!(size_of::<LatencyResults>() == 15_400 && align_of::<LatencyResults>() == 8);
    assert!(version::<LatencyResults>() == 0x1_3C28);
};

/// One presented frame's waits, in microseconds.
#[derive(Clone, Copy, Default)]
pub(crate) struct Load {
    pub(crate) gpu_wait_us: u64,
    pub(crate) present_us: u64,
    pub(crate) paced_us: u64,
}

/// `NV_SET_SLEEP_MODE_PARAMS_V1`.
#[repr(C)]
struct SleepMode {
    version: u32,
    low_latency: u8,
    boost: u8,
    /// The shortest frame the driver's sleep allows, 0 for no limit.
    minimum_interval_us: u32,
    use_markers: u8,
    use_min_queue_time: u8,
    reserved: [u8; 30],
}

/// `NV_LATENCY_MARKER_PARAMS_V1`.
#[repr(C)]
struct Marker {
    version: u32,
    frame: u64,
    kind: u32,
    reserved0: u64,
    reserved: [u8; 56],
}

const _: () = assert!(size_of::<SleepMode>() == 44 && size_of::<Marker>() == 88);

/// A structure's version word: its size, and version 1 above it.
const fn version<T>() -> u32 {
    size_of::<T>() as u32 | 1 << 16
}

/// `NV_LATENCY_MARKER_TYPE`.
#[derive(Clone, Copy)]
#[repr(u32)]
enum Kind {
    SimulationStart = 0,
    SimulationEnd = 1,
    SubmitStart = 2,
    SubmitEnd = 3,
    PresentStart = 4,
    PresentEnd = 5,
}

struct Api {
    /// Through Streamline (`crate::slfg`, whose frame generation needs its
    /// Reflex): the NVAPI fields are not used.
    streamline: bool,
    /// The host device (it lives as long as the process), as NVAPI takes it.
    device: usize,
    set_sleep_mode: unsafe extern "C" fn(*mut c_void, *mut SleepMode) -> i32,
    sleep: unsafe extern "C" fn(*mut c_void) -> i32,
    marker: unsafe extern "C" fn(*mut c_void, *mut Marker) -> i32,
    latency: Option<unsafe extern "C" fn(*mut c_void, *mut LatencyResults) -> i32>,
}

/// What the driver's low latency mode is asked to be.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
#[repr(u8)]
pub enum Mode {
    Off = 0,
    On = 1,
    /// On, and the card held at its highest clock.
    Boost = 2,
}

/// NVAPI's calls, or why there are none; looked for when the mode is first
/// asked to be on.
static API: OnceLock<Result<Api, String>> = OnceLock::new();
/// The mode asked for, the one last given to the driver (`NONE` before the
/// first), and whether the driver has the mode on.
static WANTED: AtomicU8 = AtomicU8::new(Mode::On as u8);
static GIVEN: AtomicU8 = AtomicU8::new(NONE);
static ACTIVE: AtomicBool = AtomicBool::new(false);
const NONE: u8 = u8::MAX;

/// Asks for `mode`, from any thread at any time.
pub fn set(mode: Mode) {
    WANTED.store(mode as u8, Relaxed);
}

/// For the settings menu: how the mode stands now.
pub fn status() -> String {
    let wanted = wanted_now();
    if GIVEN.load(Relaxed) != wanted {
        return victory_core::i18n::text("status.reflex_next_frame").to_owned();
    }
    match API.get() {
        Some(Err(why)) if wanted != Mode::Off as u8 => victory_core::i18n::format("status.not_there", &[why]),
        _ if wanted != Mode::Off as u8 && !ACTIVE.load(Relaxed) => {
            victory_core::i18n::text("status.reflex_refused").to_owned()
        }
        _ => String::new(),
    }
}

/// The calls while the mode is on. A change of what is asked for is given
/// to the driver first.
/// The mode asked for; at least on while Streamline generates frames,
/// which needs Reflex.
fn wanted_now() -> u8 {
    let wanted = WANTED.load(Relaxed);
    if wanted == Mode::Off as u8 && crate::slfg::live() && crate::dlssfg::asked_count() != 0 { Mode::On as u8 } else { wanted }
}

fn api() -> Option<&'static Api> {
    let wanted = wanted_now();
    if GIVEN.load(Relaxed) != wanted {
        give(wanted);
    }
    if ACTIVE.load(Relaxed) { API.get()?.as_ref().ok() } else { None }
}

/// Gives the mode asked for to the driver: one thread at a time.
#[cold]
fn give(wanted: u8) {
    static GIVING: Mutex<()> = Mutex::new(());
    let _one = GIVING.lock().unwrap_or_else(PoisonError::into_inner);
    if GIVEN.load(Relaxed) == wanted {
        return;
    }
    let on = wanted != Mode::Off as u8;
    // Off with NVAPI never loaded: nothing to tell the driver.
    let api = if on { Some(API.get_or_init(load)) } else { API.get() };
    let active = match api {
        None => false,
        Some(Err(why)) => {
            if on {
                tracing::info!("Reflex: not available: {why}");
            }
            false
        }
        Some(Ok(api)) => {
            let boost = wanted == Mode::Boost as u8;
            let mut mode = SleepMode {
                version: version::<SleepMode>(),
                low_latency: u8::from(on),
                boost: u8::from(boost),
                minimum_interval_us: 0,
                use_markers: 1,
                use_min_queue_time: 0,
                reserved: [0; 30],
            };
            // SAFETY: the host device and a structure of the version it
            // names. The mode is the device's: a swap chain made later
            // takes it.
            let status = if api.streamline {
                crate::slfg::reflex_set(u32::from(on) + u32::from(boost))
            } else {
                unsafe { (api.set_sleep_mode)(api.device as *mut c_void, &mut mode) }
            };
            if status != 0 {
                tracing::warn!(status, "Reflex: NvAPI_D3D_SetSleepMode refused the low latency mode (status -3: the driver has none)");
                false
            } else if on {
                tracing::info!(
                    boost,
                    "Reflex: low latency mode on; the update thread sleeps before each game tick for as long as the driver says"
                );
                true
            } else {
                tracing::info!("Reflex: low latency mode off");
                false
            }
        }
    };
    ACTIVE.store(active, Relaxed);
    GIVEN.store(wanted, Relaxed);
}

fn load() -> Result<Api, String> {
    use windows_sys::Win32::System::LibraryLoader::{GetProcAddress, LoadLibraryW};
    let host = crate::host::host().ok_or("no host device")?;
    if crate::slfg::reflex_ready() {
        unsafe extern "C" fn unused_mode(_: *mut c_void, _: *mut SleepMode) -> i32 {
            -1
        }
        unsafe extern "C" fn unused_sleep(_: *mut c_void) -> i32 {
            -1
        }
        unsafe extern "C" fn unused_marker(_: *mut c_void, _: *mut Marker) -> i32 {
            -1
        }
        tracing::info!("Reflex: through Streamline (its frame generation needs Streamline's Reflex and PCL markers)");
        return Ok(Api { streamline: true, device: 0, set_sleep_mode: unused_mode, sleep: unused_sleep, marker: unused_marker, latency: None });
    }
    let name: Vec<u16> = "nvapi64.dll\0".encode_utf16().collect();
    // SAFETY: a terminated name.
    let module = unsafe { LoadLibraryW(name.as_ptr()) };
    if module.is_null() {
        return Err("no nvapi64.dll: the card's driver is not NVIDIA's".into());
    }
    // SAFETY: a loaded module and a terminated name.
    let query = unsafe { GetProcAddress(module, c"nvapi_QueryInterface".as_ptr().cast()) }
        .ok_or("nvapi64.dll has no nvapi_QueryInterface")?;
    // SAFETY: NVAPI's one export, which takes a function's number and
    // returns the function or null.
    let query: unsafe extern "C" fn(u32) -> *mut c_void = unsafe { std::mem::transmute(query) };
    let find = |id: u32, name: &str| {
        // SAFETY: as above.
        let f = unsafe { query(id) };
        if f.is_null() { Err(format!("NVAPI has no {name}")) } else { Ok(f) }
    };
    // SAFETY: each is NVAPI's function of that number, with its signature
    // from NVAPI's header.
    let (initialize, set_sleep_mode, sleep, marker) = unsafe {
        (
            std::mem::transmute::<*mut c_void, unsafe extern "C" fn() -> i32>(find(INITIALIZE, "NvAPI_Initialize")?),
            std::mem::transmute::<*mut c_void, unsafe extern "C" fn(*mut c_void, *mut SleepMode) -> i32>(find(
                SET_SLEEP_MODE,
                "NvAPI_D3D_SetSleepMode",
            )?),
            std::mem::transmute::<*mut c_void, unsafe extern "C" fn(*mut c_void) -> i32>(find(SLEEP, "NvAPI_D3D_Sleep")?),
            std::mem::transmute::<*mut c_void, unsafe extern "C" fn(*mut c_void, *mut Marker) -> i32>(find(
                SET_LATENCY_MARKER,
                "NvAPI_D3D_SetLatencyMarker",
            )?),
        )
    };
    let latency = find(GET_LATENCY, "NvAPI_D3D_GetLatency").ok().map(|f| {
        // SAFETY: NVAPI function pointer for `GET_LATENCY`.
        unsafe {
            std::mem::transmute::<*mut c_void, unsafe extern "C" fn(*mut c_void, *mut LatencyResults) -> i32>(f)
        }
    });
    // SAFETY: NVAPI's initialisation, which takes nothing.
    let status = unsafe { initialize() };
    if status != 0 {
        return Err(format!("NvAPI_Initialize: status {status}"));
    }
    Ok(Api { streamline: false, device: host.device.as_raw() as usize, set_sleep_mode, sleep, marker, latency })
}

// --- CPU-bound auto-pause (NVAPI only; Streamline FG keeps sleep & markers intact) ---

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum CpuSleep {
    Auto,
    Always,
    Never,
}

fn parse_cpu_sleep(value: &str) -> CpuSleep {
    match value.trim().to_ascii_lowercase().as_str() {
        "" | "auto" => CpuSleep::Auto,
        "always" | "1" | "on" | "true" => CpuSleep::Always,
        "never" | "0" | "off" | "false" => CpuSleep::Never,
        _ => {
            tracing::warn!(value, "Invalid VICTORY_REFLEX_CPU_SLEEP, using auto");
            CpuSleep::Auto
        }
    }
}

fn cpu_sleep_policy() -> CpuSleep {
    static POLICY: OnceLock<CpuSleep> = OnceLock::new();
    *POLICY.get_or_init(|| {
        let policy = parse_cpu_sleep(&std::env::var("VICTORY_REFLEX_CPU_SLEEP").unwrap_or_default());
        tracing::info!(
            ?policy,
            "Reflex: CPU-bound sleep policy (VICTORY_REFLEX_CPU_SLEEP; pauses raw NVAPI sleep while CPU-bound)"
        );
        policy
    })
}

const fn should_sleep(policy: CpuSleep, cpu_bound: bool, held: bool) -> bool {
    held || match policy {
        CpuSleep::Auto => !cpu_bound,
        CpuSleep::Always => true,
        CpuSleep::Never => false,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Reading {
    busy: u64,
    newest: u64,
    behind: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Unread {
    Not,
    NoFunction,
    Refused(i32),
    Few,
    Stale(u64),
    Frozen(u64),
    Disordered,
    Untimed,
}

const STALE: u64 = 32;
const WINDOW: usize = 4;
const SHARE_FRAMES: usize = 16;
const CALM_FRAMES: u32 = 32;
const BUSY_FRAMES: u32 = 3 * WINDOW as u32 + 1;
const SHORT_STRETCH: u32 = 240;
const CALM_MOST: u32 = 128;
const EASE_FRAMES: u32 = 128;
const BUSY_PERCENT: [u64; 2] = [88, 96];
const WAIT_US: [u64; 2] = [500, 2_000];
const PRESENT_US: [u64; 2] = [2_000, 5_000];

impl Reading {
    fn at(self, presented: u64) -> Result<Self, Unread> {
        let behind = presented.wrapping_sub(self.newest);
        if behind > STALE { Err(Unread::Stale(behind)) } else { Ok(Self { behind, ..self }) }
    }
}

fn gpu_busy(reports: &[FrameReport; REPORTS], presented: u64, last_issued: u64) -> Result<Reading, Unread> {
    let mut own: Vec<&FrameReport> = Vec::with_capacity(REPORTS);
    for r in reports {
        if r.frame != 0 && r.frame <= presented && r.frame <= last_issued {
            own.push(r);
        }
    }
    if own.len() < WINDOW {
        return Err(Unread::Few);
    }
    let mut from = own.len() - WINDOW;
    let newest = &own[from..];
    if newest.windows(2).any(|p| p[0].frame >= p[1].frame) {
        return Err(Unread::Disordered);
    }
    let timed = |r: &FrameReport| r.has_gpu_times() && r.gpu_frame_us != 0;
    if newest.iter().any(|r| !timed(r)) {
        return Err(Unread::Untimed);
    }
    while from > 0 && own.len() - from < SHARE_FRAMES {
        let older = own[from - 1];
        if older.frame >= own[from].frame || !timed(older) {
            break;
        }
        from -= 1;
    }
    let counted = &own[from..];
    let span: u64 = counted.iter().map(|r| u64::from(r.gpu_frame_us)).sum();
    if span == 0 {
        return Err(Unread::Untimed);
    }
    let active: u64 = counted.iter().map(|r| u64::from(r.gpu_active_us)).sum();
    let busy = (active * 100 / span).min(100);
    Reading { busy, newest: newest[WINDOW - 1].frame, behind: 0 }.at(presented)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Keeps {
    Pacing = 0,
    Unread = 1,
    GpuBusy = 2,
    GpuWait = 3,
    Present = 4,
    Cap = 5,
}

impl Keeps {
    const fn card(self) -> bool {
        !matches!(self, Self::Pacing | Self::Cap)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Change {
    Begins,
    Ends(Keeps),
}

struct CpuBound {
    presents: [u64; WINDOW],
    at: usize,
    calm: u32,
    need: u32,
    busy: u32,
    eased: u32,
    without: Option<u32>,
    kept: [u32; 6],
}

impl CpuBound {
    const fn new() -> Self {
        Self { presents: [0; WINDOW], at: 0, calm: 0, need: CALM_FRAMES, busy: 0, eased: 0, without: None, kept: [0; 6] }
    }

    fn present_us(&self) -> u64 {
        self.presents.iter().sum::<u64>() / WINDOW as u64
    }

    fn keeps(&self, load: Load, busy: Option<u64>, held: bool) -> Option<Keeps> {
        let level = usize::from(self.without.is_some());
        if held {
            return Some(Keeps::Pacing);
        }
        let Some(busy) = busy else { return Some(Keeps::Unread) };
        let waits = [
            (load.gpu_wait_us >= WAIT_US[level], Keeps::GpuWait),
            (self.present_us() >= PRESENT_US[level], Keeps::Present),
            (load.paced_us >= WAIT_US[level], Keeps::Cap),
        ]
        .into_iter()
        .find_map(|(over, why)| over.then_some(why));
        if busy < BUSY_PERCENT[level] || (waits.is_none() && level == 1 && self.busy < BUSY_FRAMES) {
            return waits;
        }
        Some(Keeps::GpuBusy)
    }

    fn ease(&mut self, keeps: Option<Keeps>) {
        match keeps {
            None => self.eased += 1,
            Some(Keeps::GpuBusy) => self.eased = self.eased.saturating_sub(1),
            Some(_) => {}
        }
        if self.eased >= EASE_FRAMES {
            self.eased = 0;
            self.need = (self.need / 2).max(CALM_FRAMES);
        }
    }

    fn frame(&mut self, load: Load, busy: Option<u64>, held: bool) -> Option<Change> {
        self.presents[self.at] = load.present_us;
        self.at = (self.at + 1) % WINDOW;
        let full = busy.is_some_and(|b| b >= BUSY_PERCENT[1]);
        self.busy = if full { self.busy.saturating_add(1) } else { 0 };
        let keeps = self.keeps(load, busy, held);
        if let Some(why) = keeps {
            self.kept[why as usize] += 1;
        }
        let Some(frames) = self.without else {
            self.calm = if keeps.is_none() { self.calm + 1 } else { 0 };
            self.ease(keeps);
            if self.calm < self.need {
                return None;
            }
            self.calm = 0;
            self.without = Some(0);
            return Some(Change::Begins);
        };
        let Some(why) = keeps else {
            let frames = frames.saturating_add(1);
            self.without = Some(frames);
            if frames >= SHORT_STRETCH {
                self.need = CALM_FRAMES;
            }
            return None;
        };
        if why.card() && frames < SHORT_STRETCH {
            self.need = (self.need * 2).min(CALM_MOST);
        }
        self.eased = 0;
        self.without = None;
        Some(Change::Ends(why))
    }
}

struct Watch {
    bound: CpuBound,
    reading: Result<Reading, Unread>,
    seen: u64,
    next: usize,
    readings: u64,
    usable: u64,
    busy_sum: u64,
    results: LatencyResults,
}

static WATCH: Mutex<Watch> = Mutex::new(Watch::new());
static CPU_BOUND: AtomicBool = AtomicBool::new(false);
static NVAPI_PAUSED: AtomicBool = AtomicBool::new(false);
static UNSLEPT: AtomicU64 = AtomicU64::new(0);

impl Watch {
    const fn new() -> Self {
        Self {
            bound: CpuBound::new(),
            reading: Err(Unread::Not),
            seen: 0,
            next: 0,
            readings: 0,
            usable: 0,
            busy_sum: 0,
            results: LatencyResults { version: 0, reports: [FrameReport::ZERO; REPORTS], reserved: [0; 32] },
        }
    }

    fn reset(&mut self) {
        self.bound = CpuBound::new();
        self.reading = Err(Unread::Not);
        self.seen = 0;
        self.next = 0;
    }

    fn read(&mut self, api: &Api, presented: u64) {
        let Some(latency) = api.latency else {
            self.reading = Err(Unread::NoFunction);
            return;
        };
        self.results.reports.fill(FrameReport::ZERO);
        self.results.version = version::<LatencyResults>();
        // SAFETY: host device and versioned `LatencyResults`.
        let status = unsafe { latency(api.device as *mut c_void, &mut self.results) };
        self.readings += 1;
        self.reading = if status == 0 {
            gpu_busy(&self.results.reports, presented, LAST.load(Relaxed).max(presented))
        } else {
            Err(Unread::Refused(status))
        };
        let Ok(reading) = self.reading else { return };
        if reading.newest <= self.seen && self.bound.without.is_none() {
            self.reading = Err(Unread::Frozen(reading.newest));
            return;
        }
        self.seen = self.seen.max(reading.newest);
        self.usable += 1;
        self.busy_sum += reading.busy;
    }
}

fn nvapi_set_paused(api: &Api, pause: bool) {
    if api.streamline {
        return;
    }
    if NVAPI_PAUSED.load(Relaxed) == pause {
        return;
    }
    let wanted = wanted_now();
    let boost = !pause && wanted == Mode::Boost as u8;
    let mut mode = SleepMode {
        version: version::<SleepMode>(),
        low_latency: u8::from(!pause),
        boost: u8::from(boost),
        minimum_interval_us: 0,
        use_markers: 1,
        use_min_queue_time: 0,
        reserved: [0; 30],
    };
    // SAFETY: host device and versioned `SleepMode`.
    if unsafe { (api.set_sleep_mode)(api.device as *mut c_void, &mut mode) } == 0 {
        NVAPI_PAUSED.store(pause, Relaxed);
    } else {
        REFUSED.fetch_add(1, Relaxed);
    }
}

fn fg_active() -> bool {
    crate::dlssfg::running().is_some()
        || (crate::slfg::live() && crate::dlssfg::asked_count() != 0)
}

pub(crate) fn frame_load(load: Load) {
    if cpu_sleep_policy() != CpuSleep::Auto {
        return;
    }
    let active = ACTIVE.load(Relaxed);
    let api = if active { API.get().and_then(|a| a.as_ref().ok()).filter(|a| !a.streamline) } else { None };
    let Some(api) = api else {
        CPU_BOUND.store(false, Relaxed);
        NVAPI_PAUSED.store(false, Relaxed);
        if let Ok(mut w) = WATCH.try_lock() {
            w.reset();
        }
        return;
    };
    let presented = PRESENTING.load(Relaxed);
    let mut watch = WATCH.lock().unwrap_or_else(PoisonError::into_inner);
    let due = watch.next == 0;
    watch.next = if due { WINDOW - 1 } else { watch.next - 1 };
    if due && presented != 0 {
        watch.read(api, presented);
    }
    watch.reading = watch.reading.and_then(|r| r.at(presented));
    let held = fg_active();
    let busy = watch.reading.ok().map(|r| r.busy);
    let Some(change) = watch.bound.frame(load, busy, held) else {
        return;
    };
    let cpu_bound = change == Change::Begins;
    CPU_BOUND.store(cpu_bound, Relaxed);
    nvapi_set_paused(api, cpu_bound);
    let reading = watch.reading;
    let present_us = watch.bound.present_us();
    let need = watch.bound.need;
    drop(watch);
    match change {
        Change::Begins => tracing::info!(
            ?reading,
            present_us,
            "Reflex: CPU-bound stretch detected; NVAPI low-latency sleep paused (markers remain active)"
        ),
        Change::Ends(why) => tracing::info!(
            ?why,
            ?reading,
            present_us,
            gpu_wait_us = load.gpu_wait_us,
            paced_us = load.paced_us,
            next = need,
            "Reflex: GPU-bound again; NVAPI low-latency sleep resumed"
        ),
    }
}

/// The counter the frames' numbers come from (the first is 1).
static LAST: AtomicU64 = AtomicU64::new(0);

fn number() -> u64 {
    LAST.fetch_add(1, Relaxed) + 1
}

/// The frame of the tick being run (only the update thread ticks), and the
/// last one whose heaps flipped.
static TICK: AtomicU64 = AtomicU64::new(0);
static FLIPPED: AtomicU64 = AtomicU64::new(0);

/// The frame the update thread has built and the render thread has not
/// begun, 0 for none.
static BUILT: AtomicU64 = AtomicU64::new(0);

/// A frame's number, and whether a tick gave it.
type Frame = (u64, bool);

/// Frames whose token item the render thread has posted and the submit
/// thread has not run, oldest first, and the frame the submit thread is in.
#[derive(Default)]
struct Submitting {
    posted: VecDeque<Frame>,
    current: Option<Frame>,
}

/// The render thread ends a frame only when the submit thread has made the
/// present before last (one present is in flight), so more posted frames
/// than this are of items that did not come to the origin event.
const POSTED: usize = 4;

fn submitting() -> std::sync::MutexGuard<'static, Submitting> {
    static SUBMITTING: OnceLock<Mutex<Submitting>> = OnceLock::new();
    SUBMITTING.get_or_init(Mutex::default).lock().unwrap_or_else(PoisonError::into_inner)
}

/// Since the last line: sleeps, their microseconds and the longest; presents
/// that carried a tick's number and those that carried their own; built
/// frames the render thread did not begin and posted ones the submit thread
/// did not; calls NVAPI refused.
static SLEEPS: AtomicU64 = AtomicU64::new(0);
static SLEPT_US: AtomicU64 = AtomicU64::new(0);
static LONGEST_US: AtomicU64 = AtomicU64::new(0);
static OF_A_TICK: AtomicU64 = AtomicU64::new(0);
static OF_THEIR_OWN: AtomicU64 = AtomicU64::new(0);
static NOT_BEGUN: AtomicU64 = AtomicU64::new(0);
static NOT_RUN: AtomicU64 = AtomicU64::new(0);
static REFUSED: AtomicU64 = AtomicU64::new(0);

fn mark(api: &Api, frame: u64, kind: Kind) {
    if api.streamline {
        if crate::slfg::pcl_marker(frame, kind as u32) != 0 {
            REFUSED.fetch_add(1, Relaxed);
        }
        return;
    }
    let mut marker = Marker { version: version::<Marker>(), frame, kind: kind as u32, reserved0: 0, reserved: [0; 56] };
    // SAFETY: the host device and a structure of the version it names.
    if unsafe { (api.marker)(api.device as *mut c_void, &mut marker) } != 0 {
        REFUSED.fetch_add(1, Relaxed);
    }
}

fn parse_sleep_enabled(value: Option<&str>) -> bool {
    !value.is_some_and(|v| matches!(v.trim().to_ascii_lowercase().as_str(), "0" | "off" | "false" | "no"))
}

/// Whether [`tick_begin`] invokes the driver's pre-tick sleep (`VICTORY_REFLEX_SLEEP`,
/// default `1`). Setting `VICTORY_REFLEX_SLEEP=0` keeps Reflex initialized and all
/// Streamline PCL frame markers active (required by DLSS Frame Generation) while
/// allowing one queued frame ahead so copy-queue work can overlap with graphics
/// work instead of waiting behind the pre-tick sleep.
fn sleep_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        let on = parse_sleep_enabled(std::env::var("VICTORY_REFLEX_SLEEP").ok().as_deref());
        if !on {
            tracing::info!(
                "Reflex: pre-tick CPU sleep disabled (VICTORY_REFLEX_SLEEP=0); Streamline Reflex & PCL markers remain active for frame generation"
            );
        }
        on
    })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum SlSleep {
    Auto,
    Always,
    Off,
}

fn parse_sl_sleep(value: &str) -> SlSleep {
    match value.trim().to_ascii_lowercase().as_str() {
        "" | "auto" => SlSleep::Auto,
        "1" | "on" | "true" | "always" => SlSleep::Always,
        "0" | "off" | "false" | "never" => SlSleep::Off,
        _ => {
            tracing::warn!(value, "Invalid VICTORY_SL_REFLEX_SLEEP, using auto");
            SlSleep::Auto
        }
    }
}

fn sl_sleep_now() -> bool {
    static POLICY: OnceLock<SlSleep> = OnceLock::new();
    let policy = *POLICY.get_or_init(|| {
        let policy = parse_sl_sleep(&std::env::var("VICTORY_SL_REFLEX_SLEEP").unwrap_or_default());
        match policy {
            SlSleep::Auto => tracing::info!(
                "reflex: Streamline sleep policy = auto (skips slReflexSleep while unlocked DLSS-FG is live)"
            ),
            SlSleep::Always => tracing::info!(
                "VICTORY_SL_REFLEX_SLEEP=1 forces slReflexSleep even while an unlocked DLSS Frame Generation stack is active"
            ),
            SlSleep::Off => tracing::info!(
                "VICTORY_SL_REFLEX_SLEEP=0 disables slReflexSleep through Streamline, keeping frame markers"
            ),
        }
        policy
    });
    match policy {
        SlSleep::Auto => !(matches!(crate::dlssfg::running(), Some(crate::dlssfg::Generator::Dlss)) && crate::slfg::live()),
        SlSleep::Always => true,
        SlSleep::Off => false,
    }
}

/// The title's update thread is about to run a game tick: the driver's
/// sleep, then the simulation of a new frame begins.
pub fn tick_begin() {
    let Some(api) = api() else { return };
    let frame = number();
    if sleep_enabled() {
        let _zone = victory_tracy::zone!("Reflex: the driver's sleep before the game tick");
        if api.streamline {
            if sl_sleep_now() {
                let before = Instant::now();
                if crate::slfg::reflex_sleep(frame) != 0 {
                    REFUSED.fetch_add(1, Relaxed);
                }
                slept(before.elapsed().as_micros() as u64);
            }
        } else if should_sleep(cpu_sleep_policy(), CPU_BOUND.load(Relaxed), fg_active()) {
            nvapi_set_paused(api, false);
            let before = Instant::now();
            // SAFETY: the host device.
            if unsafe { (api.sleep)(api.device as *mut c_void) != 0 } {
                REFUSED.fetch_add(1, Relaxed);
            }
            slept(before.elapsed().as_micros() as u64);
        } else {
            nvapi_set_paused(api, true);
            UNSLEPT.fetch_add(1, Relaxed);
        }
    }
    TICK.store(frame, Relaxed);
    mark(api, frame, Kind::SimulationStart);
}

/// Counts a sleep before a game tick of `us` microseconds, for [`line`].
fn slept(us: u64) {
    SLEEPS.fetch_add(1, Relaxed);
    SLEPT_US.fetch_add(us, Relaxed);
    LONGEST_US.fetch_max(us, Relaxed);
}

/// The game tick [`tick_begin`] opened has returned.
pub fn tick_end() {
    let frame = TICK.swap(0, Relaxed);
    if frame != 0
        && let Some(api) = api()
    {
        mark(api, frame, Kind::SimulationEnd);
    }
}

/// The update thread flips the frame heaps: the tick it is in has a frame
/// for the render thread. Outside a tick (the title's start and end) and at
/// a tick's second flip, nothing.
pub fn frame_built() {
    let frame = TICK.load(Relaxed);
    if frame != 0 && FLIPPED.swap(frame, Relaxed) != frame && BUILT.swap(frame, Relaxed) != 0 {
        NOT_BEGUN.fetch_add(1, Relaxed);
    }
}

/// The render thread posts a frame's token item, with the token the frame's
/// record has: 0 for a new frame, whose item the submit thread runs as the
/// origin event. A record that has its token is shown again with no origin
/// event; its present takes a number of its own.
pub fn frame_posted(token: u64) {
    let built = BUILT.swap(0, Relaxed);
    if token != 0 {
        NOT_BEGUN.fetch_add(u64::from(built != 0), Relaxed);
        return;
    }
    if !ACTIVE.load(Relaxed) {
        return;
    }
    let frame = if built != 0 { (built, true) } else { (number(), false) };
    let mut submitting = submitting();
    submitting.posted.push_back(frame);
    while submitting.posted.len() > POSTED {
        submitting.posted.pop_front();
        NOT_RUN.fetch_add(1, Relaxed);
    }
}

/// The title's submit thread begins a frame at the origin event: the oldest
/// posted one, or with none posted one of its own.
pub(crate) fn submit_begin() {
    let Some(api) = api() else { return };
    let frame = {
        let mut submitting = submitting();
        let frame = submitting.posted.pop_front().unwrap_or_else(|| (number(), false));
        submitting.current = Some(frame);
        frame.0
    };
    mark(api, frame, Kind::SubmitStart);
}

static SUBMIT_ENDED: AtomicU64 = AtomicU64::new(0);

/// Ends RenderSubmit before a blocking flip-pacing wait so CPU sleep is not counted as GPU submission time.
pub(crate) fn submit_end_before_pace() {
    let Some(api) = api() else { return };
    let Some((frame, _)) = submitting().current else { return };
    if frame != 0 && SUBMIT_ENDED.swap(frame, Relaxed) != frame {
        mark(api, frame, Kind::SubmitEnd);
    }
}

/// The title presents: the frame its submission ends and its present
/// begins with, for [`present_end`]; 0 without the mode.
pub(crate) fn present_begin() -> u64 {
    let Some(api) = api() else { return 0 };
    let (frame, ticked) = submitting().current.take().unwrap_or_else(|| (number(), false));
    if ticked { &OF_A_TICK } else { &OF_THEIR_OWN }.fetch_add(1, Relaxed);
    if SUBMIT_ENDED.swap(0, Relaxed) != frame {
        mark(api, frame, Kind::SubmitEnd);
    }
    mark(api, frame, Kind::PresentStart);
    PRESENTING.store(frame, Relaxed);
    frame
}

/// The number of the frame being presented (0: none, Reflex inactive), for
/// Streamline's tags of it (`crate::slfg`).
static PRESENTING: AtomicU64 = AtomicU64::new(0);

pub(crate) fn presenting() -> u64 {
    if ACTIVE.load(Relaxed) { PRESENTING.load(Relaxed) } else { 0 }
}

/// The present [`present_begin`] opened has been made.
pub(crate) fn present_end(frame: u64) {
    if frame != 0
        && let Some(api) = api()
    {
        mark(api, frame, Kind::PresentEnd);
    }
}

/// The log's lines of what was counted since the last, while the mode is
/// on, right after the frame line (`crate::host`'s meter): the sleeps for a
/// release build too, indented as that line's continuation, where there
/// were any (none with `VICTORY_REFLEX_SLEEP=0` or without a game tick).
pub(crate) fn line() {
    // Taken while the mode is off too: sleeps from before it went off are
    // not of the time since the last line once it is on again.
    let sleeps = SLEEPS.swap(0, Relaxed);
    let slept = SLEPT_US.swap(0, Relaxed);
    let longest = LONGEST_US.swap(0, Relaxed);
    if !ACTIVE.load(Relaxed) {
        return;
    }
    let unslept = UNSLEPT.swap(0, Relaxed);
    if sleeps != 0 && unslept == 0 {
        tracing::info!(
            "  Reflex: {} sleeps before a game tick since the last line, {:.1} ms on average, the longest {:.1} ms",
            sleeps,
            slept as f64 / 1e3 / sleeps as f64,
            longest as f64 / 1e3,
        );
    } else if sleeps != 0 || unslept != 0 {
        tracing::info!(
            "  Reflex: {} sleeps before a game tick since the last line, {:.1} ms on average, the longest {:.1} ms (cpu-bound skipped: {})",
            sleeps,
            slept as f64 / 1e3 / sleeps.max(1) as f64,
            longest as f64 / 1e3,
            unslept,
        );
    }
    tracing::debug!(
        "Reflex since the last line: {} sleeps before a game tick, {:.1} ms on average, the longest {:.1} ms; presents with a tick's frame number {} and with one of their own {}; built frames the render thread did not begin {} and posted ones the submit thread did not {}; calls refused {}",
        sleeps,
        slept as f64 / 1e3 / sleeps.max(1) as f64,
        longest as f64 / 1e3,
        OF_A_TICK.swap(0, Relaxed),
        OF_THEIR_OWN.swap(0, Relaxed),
        NOT_BEGUN.swap(0, Relaxed),
        NOT_RUN.swap(0, Relaxed),
        REFUSED.swap(0, Relaxed),
    );
}

/// For tests of [`line`] through the frame meter (`crate::host`'s
/// `meter_tests`, under their lock: the mode and the counts are
/// process-wide).
#[cfg(test)]
pub(crate) mod testing {
    use super::{ACTIVE, LONGEST_US, Relaxed, SLEEPS, SLEPT_US};

    /// The mode on, as if the driver had taken it, until dropped; then off
    /// with no sleeps counted.
    pub(crate) struct On;

    impl On {
        pub(crate) fn new() -> Self {
            ACTIVE.store(true, Relaxed);
            On
        }
    }

    impl Drop for On {
        fn drop(&mut self) {
            ACTIVE.store(false, Relaxed);
            for count in [&SLEEPS, &SLEPT_US, &LONGEST_US] {
                count.store(0, Relaxed);
            }
        }
    }

    /// A sleep before a game tick of `us` microseconds, counted as
    /// `tick_begin` counts the driver's.
    pub(crate) fn slept(us: u64) {
        super::slept(us);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reflex_sleep_defaults_on_and_honors_disable_values() {
        assert!(parse_sleep_enabled(None));
        assert!(parse_sleep_enabled(Some("")));
        assert!(parse_sleep_enabled(Some("1")));
        assert!(parse_sleep_enabled(Some("true")));
        assert!(!parse_sleep_enabled(Some("0")));
        assert!(!parse_sleep_enabled(Some("off")));
        assert!(!parse_sleep_enabled(Some("FALSE")));
        assert!(!parse_sleep_enabled(Some(" no ")));
    }

    #[test]
    fn cpu_sleep_policy_and_backoff_behave() {
        assert_eq!(parse_cpu_sleep(""), CpuSleep::Auto);
        assert_eq!(parse_cpu_sleep("auto"), CpuSleep::Auto);
        assert_eq!(parse_cpu_sleep("always"), CpuSleep::Always);
        assert_eq!(parse_cpu_sleep("never"), CpuSleep::Never);
        assert!(!should_sleep(CpuSleep::Auto, true, false));
        assert!(should_sleep(CpuSleep::Auto, true, true)); // FG/held overrides
        let mut bound = CpuBound::new();
        let mut began = false;
        for _ in 0..CALM_FRAMES {
            if bound.frame(Load::default(), Some(70), false) == Some(Change::Begins) {
                began = true;
            }
        }
        assert!(began);
        assert_eq!(bound.frame(Load { gpu_wait_us: 3_000, ..Load::default() }, Some(70), false), Some(Change::Ends(Keeps::GpuWait)));
        assert_eq!(bound.need, (CALM_FRAMES * 2).min(CALM_MOST));
    }
}
