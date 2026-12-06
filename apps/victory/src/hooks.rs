//! Hooks in the title's own code placed before it runs (`victory_game::hooks`),
//! accelerating constant buffer uploads, streamed chunk finality, write-combined
//! buffer finality, and render-phase pipeline pre-compilation barriers.

use std::sync::atomic::{AtomicUsize, Ordering};

/// Patches constant-buffer uploads to align allocations to 256 bytes in the
/// transient pool so host command lists bind them in-place without scratch copies.
pub fn constant_uploads(blake3_hex: &str, base: usize) {
    if std::env::var_os("VICTORY_CONST_256").is_none_or(|v| v != "1") {
        return;
    }
    let Some(hooks) = victory_game::hooks::hooks(blake3_hex).filter(|h| !h.constant_alignments.is_empty()) else {
        tracing::warn!("hook: none for this build (constant buffer uploads): tables' constant views are copied");
        return;
    };
    let placed = hooks
        .constant_alignments
        .iter()
        // SAFETY: table matches this exact image hash, mapped at `base`, before title code runs.
        .filter(|&&rva| match unsafe {
            victory_loader::patch(base + rva, &[0x41, 0xB8, 0x10, 0, 0, 0], &[0x41, 0xB8, 0, 1, 0, 0])
        } {
            Ok(()) => true,
            Err(e) => {
                tracing::warn!("hook: constant alignment at title+{rva:#x} not patched: {e}");
                false
            }
        })
        .count();
    tracing::debug!(
        "hook: {placed} of {} constant buffer uploads allocate on 256 bytes (bound in place)",
        hooks.constant_alignments.len()
    );
}

static PLACE: AtomicUsize = AtomicUsize::new(0);
static RELEASE: AtomicUsize = AtomicUsize::new(0);
static RELEASE_MAP: AtomicUsize = AtomicUsize::new(0);
static WINDOW_GLOBALS: [AtomicUsize; 3] = [const { AtomicUsize::new(0) }; 3];

fn pager_windows() -> victory_hle::streamed::Windows {
    // SAFETY: mapped image globals populated before detours run.
    let read = |i: usize| unsafe { (WINDOW_GLOBALS[i].load(Ordering::Relaxed) as *const usize).read_volatile() };
    victory_hle::streamed::Windows {
        cpu: read(0),
        size: read(1),
        gpu: read(2),
    }
}

/// # Safety
/// `map` is a live title resource map passed to the pager function.
unsafe fn physical_chunks(map: *const u8) -> Vec<(usize, usize)> {
    // SAFETY: header counts +0/+1 and 24-byte chunks at +16.
    unsafe {
        let (virtuals, physicals) = (usize::from(map.read()), usize::from(map.add(1).read()));
        (virtuals..virtuals + physicals)
            .map(|i| {
                let chunk = map.add(16 + 24 * i).cast::<u64>();
                (chunk.add(1).read_unaligned() as usize, chunk.add(2).read_unaligned() as usize)
            })
            .collect()
    }
}

extern "system" fn chunks_placed(map: *const u8) -> u64 {
    // SAFETY: map is valid for the duration of this call.
    let chunks = unsafe { physical_chunks(map) };
    victory_hle::streamed::placed(pager_windows(), &chunks);
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(*const u8) -> u64 =
        unsafe { std::mem::transmute(PLACE.load(Ordering::Acquire)) };
    original(map)
}

extern "system" fn chunk_released(address: u64, size: u64, is_physical: u64) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(u64, u64, u64) -> u64 =
        unsafe { std::mem::transmute(RELEASE.load(Ordering::Acquire)) };
    if is_physical & 0xff != 0 {
        victory_hle::streamed::released(
            pager_windows(),
            address as usize,
            size as usize,
            victory_hle::streamed::Release::Chunk,
        );
    }
    original(address, size, is_physical)
}

extern "system" fn map_released(manager: usize, map: *const u8) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(usize, *const u8) -> u64 =
        unsafe { std::mem::transmute(RELEASE_MAP.load(Ordering::Acquire)) };
    // SAFETY: map is valid for this call.
    let (whole, chunks) = unsafe { (map.add(2).cast::<u16>().read_unaligned() != 0, physical_chunks(map)) };
    let windows = pager_windows();
    for (address, size) in chunks {
        if address != 0 && (whole || size < 0x801) {
            victory_hle::streamed::released(windows, address, size, victory_hle::streamed::Release::InMap);
        }
    }
    original(manager, map)
}

/// Detours streaming pager placement and releases so placed chunks become final
/// (`victory_gpu::streamed`). Call before title code runs.
pub fn streamed_final(blake3_hex: &str, base: usize) {
    let Some(chunks) = victory_game::hooks::hooks(blake3_hex).and_then(|h| h.streamed) else {
        tracing::warn!("hook: none for this build (streamed chunks): no streamed chunk is final");
        return;
    };
    for (slot, rva) in WINDOW_GLOBALS.iter().zip([chunks.window_a, chunks.window_size, chunks.window_b]) {
        slot.store(base + rva, Ordering::Relaxed);
    }
    let detours = [
        ("xmem_stream_free_single_chunk_q", &chunks.release, chunk_released as *const () as usize, &RELEASE),
        ("xmem_resource_map_release_q", &chunks.release_map, map_released as *const () as usize, &RELEASE_MAP),
        (
            "xmem_pager_writeback_ranges_if_unaliased_q",
            &chunks.place,
            chunks_placed as *const () as usize,
            &PLACE,
        ),
    ];
    for (name, f, hook, original) in detours {
        // SAFETY: exact build image mapped at `base`, verified by entry bytes, before title runs.
        match unsafe { victory_loader::detour(base + f.rva, f.entry, f.rip_relative, hook, original) } {
            Ok(()) => tracing::debug!("hook: {name} at title+{:#x} (streamed chunks)", f.rva),
            Err(e) => {
                tracing::warn!("hook: {name} at title+{:#x} not placed: {e} (streamed chunks)", f.rva);
                return;
            }
        }
    }
}

static TEX_LOCK: AtomicUsize = AtomicUsize::new(0);
static TEX_UNLOCK: AtomicUsize = AtomicUsize::new(0);
static RELEASE_PARTS: AtomicUsize = AtomicUsize::new(0);
static RING_FILL: AtomicUsize = AtomicUsize::new(0);
static GBUF_CREATE: AtomicUsize = AtomicUsize::new(0);
static TAKEN_RINGS: [AtomicUsize; 4] = [const { AtomicUsize::new(0) }; 4];

/// # Safety
/// `resource` is a live title buffer object.
unsafe fn resource_at(resource: *const u8) -> victory_hle::wcheap::Resource {
    // SAFETY: title buffer object layout as in `WcHeapWrites`.
    unsafe {
        let count = resource.add(8).cast::<u32>().read_unaligned() as usize;
        let stride = (resource.add(0xC).cast::<u16>().read_unaligned() & 0xFFF) as usize;
        victory_hle::wcheap::Resource {
            mem_flags: resource.add(0x10).cast::<u16>().read_unaligned(),
            bind: resource.add(0xE).cast::<u16>().read_unaligned(),
            memory: resource.add(0x18).cast::<u64>().read_unaligned() as usize,
            len: count * stride,
        }
    }
}

/// # Safety
/// `lock` is a live title `rage_tex_lock` object.
unsafe fn lock_at(lock: *const u8) -> victory_hle::wcheap::Lock {
    // SAFETY: `rage_tex_lock` fields as in `WcHeapWrites`.
    unsafe {
        let resource = lock.add(0x30).cast::<u64>().read_unaligned() as *const u8;
        victory_hle::wcheap::Lock {
            ptr: lock.cast::<u64>().read_unaligned() as usize,
            size: lock.add(0x18).cast::<u32>().read_unaligned() as usize,
            mode: lock.add(0x3C).read(),
            resource: (!resource.is_null()).then(|| resource_at(resource)),
        }
    }
}

extern "system" fn tex_locking(lock: *const u8) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(*const u8) -> u64 =
        unsafe { std::mem::transmute(TEX_LOCK.load(Ordering::Acquire)) };
    let ok = original(lock);
    if ok & 0xff != 0 {
        // SAFETY: `lock` and its resource are live for this call.
        victory_hle::wcheap::locked(unsafe { lock_at(lock) });
    }
    ok
}

extern "system" fn tex_unlocking(lock: *const u8) -> u64 {
    // SAFETY: `lock` is live for this call.
    victory_hle::wcheap::unlocking(unsafe { lock_at(lock) });
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(*const u8) -> u64 =
        unsafe { std::mem::transmute(TEX_UNLOCK.load(Ordering::Acquire)) };
    original(lock)
}

extern "system" fn gbuf_creating(buf: *const u8, init: *const u8) -> u64 {
    let (allocates, initial_data) = if init.is_null() {
        (true, false)
    } else {
        // SAFETY: `rage_buffer_init_data` has source at +0 and caller memory at +0x10.
        unsafe {
            (
                init.add(0x10).cast::<u64>().read_unaligned() == 0,
                init.cast::<u64>().read_unaligned() != 0,
            )
        }
    };
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(*const u8, *const u8) -> u64 =
        unsafe { std::mem::transmute(GBUF_CREATE.load(Ordering::Acquire)) };
    let ok = original(buf, init);
    if ok & 0xff != 0 && allocates {
        // SAFETY: `buf` is live for this call.
        victory_hle::wcheap::created(unsafe { resource_at(buf) }, initial_data);
    }
    ok
}

extern "system" fn buffer_parts_released(parts: *const u8) -> u64 {
    // SAFETY: `parts` is live for this call.
    let (memory, cpu_kind) = unsafe {
        (
            parts.add(0x18).cast::<u64>().read_unaligned() as usize,
            parts.add(0x10).read(),
        )
    };
    victory_hle::wcheap::released(memory, cpu_kind);
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(*const u8) -> u64 =
        unsafe { std::mem::transmute(RELEASE_PARTS.load(Ordering::Acquire)) };
    original(parts)
}

extern "system" fn ring_filled(ring: *mut u8, flags: u32, factory: *const u8) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(*mut u8, u32, *const u8) -> u64 =
        unsafe { std::mem::transmute(RING_FILL.load(Ordering::Acquire)) };
    victory_hle::wcheap::ring_filling(true);
    let result = original(ring, flags, factory);
    victory_hle::wcheap::ring_filling(false);
    result
}

extern "system" fn taken_rings_made<const N: usize>(a: u64, b: u64, c: u64, d: u64) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(u64, u64, u64, u64) -> u64 =
        unsafe { std::mem::transmute(TAKEN_RINGS[N].load(Ordering::Acquire)) };
    victory_hle::wcheap::taken_rings_making(true);
    let result = original(a, b, c, d);
    victory_hle::wcheap::taken_rings_making(false);
    result
}

/// Detours write-combined heap buffer creation, locks, unlocks, and releases
/// so unlocked CPU-uploaded buffers become final ranges (`victory_gpu::wcheap`).
pub fn wcheap_final(blake3_hex: &str, base: usize) {
    let Some(h) = victory_game::hooks::hooks(blake3_hex) else {
        tracing::warn!("hook: none for this build (write-combined heap)");
        return;
    };
    let (Some(writes), Some(pieces)) = (h.wcheap, h.pieces) else {
        tracing::warn!("hook: incomplete table for write-combined heap");
        return;
    };
    let detours = [
        ("gbuf_release_parts", &writes.release, buffer_parts_released as *const () as usize, &RELEASE_PARTS),
        ("tex_unlock", &writes.unlock, tex_unlocking as *const () as usize, &TEX_UNLOCK),
        ("tex_lock", &pieces.lock, tex_locking as *const () as usize, &TEX_LOCK),
        ("gbuf_create_resource", &pieces.create, gbuf_creating as *const () as usize, &GBUF_CREATE),
        ("gbuf_ring_fill", &writes.ring_fill, ring_filled as *const () as usize, &RING_FILL),
    ];
    for (name, f, hook, original) in detours {
        // SAFETY: exact build image mapped at `base`, verified by entry bytes, before title runs.
        match unsafe { victory_loader::detour(base + f.rva, f.entry, f.rip_relative, hook, original) } {
            Ok(()) => tracing::debug!("hook: {name} at title+{:#x} (write-combined heap)", f.rva),
            Err(e) => {
                tracing::warn!("hook: {name} at title+{:#x} not placed: {e} (write-combined heap)", f.rva);
                return;
            }
        }
    }
    let taken_hooks = [
        taken_rings_made::<0> as *const () as usize,
        taken_rings_made::<1> as *const () as usize,
        taken_rings_made::<2> as *const () as usize,
        taken_rings_made::<3> as *const () as usize,
    ];
    for ((f, hook), original) in writes.taken_rings.iter().zip(taken_hooks).zip(&TAKEN_RINGS) {
        // SAFETY: exact build image mapped at `base`, before title runs.
        if let Err(e) = unsafe { victory_loader::detour(base + f.rva, f.entry, f.rip_relative, hook, original) } {
            tracing::warn!("hook: taken ring creator at title+{:#x} not placed: {e}", f.rva);
        }
    }
}

static PHASES_CREATE: AtomicUsize = AtomicUsize::new(0);

extern "system" fn phases_created() -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn() -> u64 =
        unsafe { std::mem::transmute(PHASES_CREATE.load(Ordering::Acquire)) };
    let result = original();
    victory_hle::modules::d3d12x::wait_until_all_made();
    result
}

/// Detours `frame_render_phases_create` so the title waits for queued host
/// pipelines on the loading screen before starting gameplay.
pub fn render_phases_create(blake3_hex: &str, base: usize) {
    let Some(f) = victory_game::hooks::hooks(blake3_hex).and_then(|h| h.render_phases_create) else {
        tracing::warn!("hook: none for this build (frame_render_phases_create)");
        return;
    };
    // SAFETY: exact build image mapped at `base`, verified by entry bytes, before title runs.
    match unsafe { victory_loader::detour(base + f.rva, f.entry, f.rip_relative, phases_created as *const () as usize, &PHASES_CREATE) } {
        Ok(()) => tracing::debug!("hook: frame_render_phases_create at title+{:#x} (pipeline barrier)", f.rva),
        Err(e) => tracing::warn!("hook: frame_render_phases_create at title+{:#x} not placed: {e}", f.rva),
    }
}

static INGAME_TICK: AtomicUsize = AtomicUsize::new(0);
static POST_FRAME_TOKEN: AtomicUsize = AtomicUsize::new(0);

extern "system" fn ingame_ticking(state: usize) -> usize {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(usize) -> usize =
        unsafe { std::mem::transmute(INGAME_TICK.load(Ordering::Acquire)) };
    victory_hle::reflex::tick_begin();
    let result = original(state);
    victory_hle::reflex::tick_end();
    result
}

extern "system" fn frame_token_posting(token: u64) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(u64) -> u64 =
        unsafe { std::mem::transmute(POST_FRAME_TOKEN.load(Ordering::Acquire)) };
    victory_hle::reflex::frame_posted(token);
    original(token)
}

/// Detours the title's in-game tick and frame-token posting so NVIDIA Reflex
/// paces simulation and attaches frame numbers to presents.
pub fn reflex(blake3_hex: &str, base: usize) {
    let hooks = victory_game::hooks::hooks(blake3_hex);
    let places = [
        ("frame_game_state_ingame_tick_q", hooks.and_then(|h| h.ingame_tick), ingame_ticking as *const () as usize, &INGAME_TICK),
        ("frame_post_frame_token", hooks.and_then(|h| h.post_frame_token), frame_token_posting as *const () as usize, &POST_FRAME_TOKEN),
    ];
    for (name, function, hook, original) in places {
        let Some(f) = function else {
            tracing::warn!("hook: none for this build ({name}) (Reflex)");
            continue;
        };
        // SAFETY: exact build image mapped at `base`, verified by entry bytes, before title runs.
        match unsafe { victory_loader::detour(base + f.rva, f.entry, f.rip_relative, hook, original) } {
            Ok(()) => tracing::debug!("hook: {name} at title+{:#x} (Reflex)", f.rva),
            Err(e) => tracing::warn!("hook: {name} at title+{:#x} not placed: {e} (Reflex)", f.rva),
        }
    }
}

static GLOBAL_TABLE_BINDS: [AtomicUsize; 2] = [const { AtomicUsize::new(0) }; 2];
static GLOBAL_TABLE_WRITTEN: [AtomicUsize; 2] = [const { AtomicUsize::new(0) }; 2];
static GLOBAL_TABLE_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());
thread_local! {
    static GLOBAL_TABLE_INSIDE: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

fn global_table_bound<const N: usize>(context: u64, block: u64) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(u64, u64) -> u64 =
        unsafe { std::mem::transmute(GLOBAL_TABLE_BINDS[N].load(Ordering::Acquire)) };
    let index = block as u32 as usize;
    let written = index < GLOBAL_TABLE_WRITTEN[1].load(Ordering::Relaxed)
        // SAFETY: title's per-block written byte inside mapped image.
        && unsafe { ((GLOBAL_TABLE_WRITTEN[0].load(Ordering::Relaxed) + index) as *const u8).read_volatile() } & 1 != 0;
    if written || GLOBAL_TABLE_INSIDE.get() {
        return original(context, block);
    }
    let _held = GLOBAL_TABLE_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    GLOBAL_TABLE_INSIDE.set(true);
    let result = original(context, block);
    GLOBAL_TABLE_INSIDE.set(false);
    result
}

extern "system" fn global_table_bound_gfx(context: u64, block: u64) -> u64 {
    global_table_bound::<0>(context, block)
}

extern "system" fn global_table_bound_compute(context: u64, block: u64) -> u64 {
    global_table_bound::<1>(context, block)
}

/// Detours global descriptor-table binds so one recording thread at a time
/// rewrites a block's table each frame.
pub fn global_tables(blake3_hex: &str, base: usize) {
    let Some(tables) = victory_game::hooks::hooks(blake3_hex).and_then(|h| h.global_tables) else {
        tracing::warn!("hook: none for this build (global tables)");
        return;
    };
    GLOBAL_TABLE_WRITTEN[0].store(base + tables.written, Ordering::Relaxed);
    GLOBAL_TABLE_WRITTEN[1].store(tables.blocks, Ordering::Relaxed);
    let binds = [
        ("desc_global_table_bind_gfx_q", global_table_bound_gfx as *const () as usize),
        ("desc_global_table_bind_compute_q", global_table_bound_compute as *const () as usize),
    ];
    for (((name, hook), f), original) in binds.into_iter().zip(&tables.binds).zip(&GLOBAL_TABLE_BINDS) {
        // SAFETY: exact build image mapped at `base`, verified by entry bytes, before title runs.
        match unsafe { victory_loader::detour(base + f.rva, f.entry, f.rip_relative, hook, original) } {
            Ok(()) => tracing::debug!("hook: {name} at title+{:#x} (global tables)", f.rva),
            Err(e) => tracing::warn!("hook: {name} at title+{:#x} not placed: {e} (global tables)", f.rva),
        }
    }
}

fn texture_drop() -> u32 {
    static DROP: std::sync::OnceLock<u32> = std::sync::OnceLock::new();
    *DROP.get_or_init(|| {
        std::env::var("VICTORY_TEXTURE_DROP")
            .ok()
            .and_then(|v| v.trim().parse::<u32>().ok())
            .map_or(0, |d| d.min(2))
    })
}

extern "system" fn stream_band(d2: f32, thresholds: *const f32, n: u32, scale: f32) -> u32 {
    let x = d2 * scale;
    let i = if n == 0 {
        0
    } else {
        // SAFETY: `thresholds` has `n` floats from title caller.
        let thresholds = unsafe { std::slice::from_raw_parts(thresholds, n as usize) };
        thresholds.iter().position(|&t| t > x).unwrap_or(n as usize)
    };
    3u32.saturating_sub(i as u32).saturating_sub(texture_drop())
}

/// Replaces streamed texture mip-band selection to support `VICTORY_TEXTURE_DROP`.
pub fn stream_band_choice(blake3_hex: &str, base: usize) {
    let Some(f) = victory_game::hooks::hooks(blake3_hex).and_then(|h| h.stream_band) else {
        tracing::warn!("hook: none for this build (tex_stream_band_from_thresholds)");
        return;
    };
    // SAFETY: exact build image mapped at `base`, verified by entry bytes, before title runs.
    match unsafe { victory_loader::replace(base + f.rva, f.entry, stream_band as *const () as usize) } {
        Ok(()) => tracing::debug!("hook: tex_stream_band_from_thresholds at title+{:#x} replaced", f.rva),
        Err(e) => tracing::warn!("hook: tex_stream_band_from_thresholds at title+{:#x} not replaced: {e}", f.rva),
    }
}

static RAIN_PREPARE: AtomicUsize = AtomicUsize::new(0);

extern "system" fn rain_collision_prepared(phase: usize) -> u64 {
    // SAFETY: original prologue saved by `detour`.
    let original: extern "system" fn(usize) -> u64 =
        unsafe { std::mem::transmute(RAIN_PREPARE.load(Ordering::Acquire)) };
    let result = original(phase);
    // SAFETY: `phase` is the live rain collision phase object.
    unsafe { victory_hle::rainrange::prepared(phase) };
    result
}

extern "system" fn rain_height_range_read() -> usize {
    victory_hle::rainrange::read()
}

/// Snapshots rain-collision height range alongside the view so weathering
/// heightmap builds never read next-tick heights.
pub fn rain_height_range(blake3_hex: &str, base: usize) {
    let Some(r) = victory_game::hooks::hooks(blake3_hex).and_then(|h| h.rain_height_range.as_ref()) else {
        tracing::warn!("hook: none for this build (rain height range)");
        return;
    };
    for site in &r.reads {
        // SAFETY: exact build image mapped at `base`.
        if unsafe { std::slice::from_raw_parts((base + site.rva) as *const u8, 5) } != site.bytes {
            tracing::warn!("hook: rain height range call at title+{:#x} mismatch", site.rva);
            return;
        }
    }
    victory_hle::rainrange::hooked(r.range_at);
    let f = &r.prepare;
    // SAFETY: exact build image mapped at `base`, verified by entry bytes, before title runs.
    if let Err(e) = unsafe {
        victory_loader::detour(base + f.rva, f.entry, f.rip_relative, rain_collision_prepared as *const () as usize, &RAIN_PREPARE)
    } {
        tracing::warn!("hook: pass_rain_collision_render_prepare_q at title+{:#x} not placed: {e}", f.rva);
        return;
    }
    for site in &r.reads {
        // SAFETY: verified call bytes above, before title runs.
        if let Err(e) = unsafe { victory_loader::call_site(base + site.rva, &site.bytes, rain_height_range_read as *const () as usize) } {
            tracing::warn!("hook: rain height range call at title+{:#x} not changed: {e}", site.rva);
        }
    }
    tracing::debug!("hook: rain height range snapshotted at title+{:#x}", f.rva);
}

const WC_HEAP: u64 = 0xF000_0000;
const ALIAS_PAGES: u32 = 0x8000;

static WC_HEAP_ALLOC: AtomicUsize = AtomicUsize::new(0);
static WC_HEAP_FREE: AtomicUsize = AtomicUsize::new(0);

extern "system" fn wc_heap_alloc(allocator: u64, size: u64, align: u64) -> u64 {
    // SAFETY: the function as it was, with its arguments.
    let original: extern "system" fn(u64, u64, u64) -> u64 =
        unsafe { std::mem::transmute(WC_HEAP_ALLOC.load(Ordering::Acquire)) };
    let at = original(allocator, size, align);
    victory_hle::wcdemand::allocated(allocator as usize, at as usize, size as usize);
    at
}

extern "system" fn wc_heap_free(allocator: u64, at: u64) -> u64 {
    victory_hle::wcdemand::freeing(allocator as usize, at as usize);
    // SAFETY: the function as it was, with its arguments; its `rax` is passed back.
    let original: extern "system" fn(u64, u64) -> u64 =
        unsafe { std::mem::transmute(WC_HEAP_FREE.load(Ordering::Acquire)) };
    original(allocator, at)
}

/// Expands the title's write-combined heap (committed on demand via
/// `victory_gpu::wcdemand`) and alias pool page table.
pub fn capacities(blake3_hex: &str, base: usize) {
    if std::env::var_os("VICTORY_WC_DEMAND").is_none_or(|v| v != "1") {
        return;
    }
    let Some(c) = victory_game::hooks::hooks(blake3_hex).and_then(|h| h.capacities.as_ref()) else {
        tracing::warn!("hook: none for this build (capacities)");
        return;
    };
    let entries = [
        ("xmem_extheap_alloc_vfn", c.wc_heap_alloc, wc_heap_alloc as *const () as usize, &WC_HEAP_ALLOC),
        ("xmem_extheap_free_vfn", c.wc_heap_free, wc_heap_free as *const () as usize, &WC_HEAP_FREE),
    ];
    // SAFETY: the image is mapped at `base`; each entry's bytes are read.
    let differs = entries
        .iter()
        .find(|(_, f, ..)| unsafe { std::slice::from_raw_parts((base + f.rva) as *const u8, f.entry.len()) } != f.entry);
    match differs {
        Some((name, f, ..)) => tracing::warn!("hook: {name} at title+{:#x} is not the code the table names", f.rva),
        None => {
            // SAFETY: exact image hash, mapped at `base`, verified above, before title runs.
            let placed = entries.iter().all(|&(name, f, hook, original)| {
                match unsafe { victory_loader::detour(base + f.rva, f.entry, f.rip_relative, hook, original) } {
                    Ok(()) => true,
                    Err(e) => {
                        tracing::warn!("hook: {name} at title+{:#x} not placed: {e}", f.rva);
                        false
                    }
                }
            });
            if placed {
                victory_hle::wcdemand::arm(base + c.wc_heap_allocator);
                tracing::debug!("hook: write-combined heap reserved, committed on demand");
            }
        }
    }
    let heap = c
        .wc_heap
        .iter()
        // SAFETY: exact image hash, mapped at `base`, before title runs.
        .filter(|&&(rva, size)| match unsafe {
            victory_loader::patch(base + rva, &size.to_le_bytes(), &WC_HEAP.to_le_bytes())
        } {
            Ok(()) => true,
            Err(e) => {
                tracing::warn!("hook: write-combined heap size at title+{rva:#x} not patched: {e}");
                false
            }
        })
        .count();
    tracing::debug!(
        "hook: write-combined heap of {WC_HEAP:#x} bytes in {heap} of {} rows",
        c.wc_heap.len()
    );

    let table = match victory_loader::near_data(base + c.alias_page_table, ALIAS_PAGES as usize * 8) {
        Ok(table) => table,
        Err(e) => {
            tracing::warn!("hook: alias pool not enlarged: {e}");
            return;
        }
    };
    let lea = |rva: usize, head: [u8; 3], to: usize| -> Option<[u8; 7]> {
        let disp = i32::try_from(to as i64 - (base + rva + 7) as i64).ok()?;
        let mut code = [0u8; 7];
        code[..3].copy_from_slice(&head);
        code[3..].copy_from_slice(&disp.to_le_bytes());
        Some(code)
    };
    let image = base + c.alias_page_table;
    let mut moved = 0;
    for &(rva, head) in &c.alias_page_table_uses {
        let done = match (lea(rva, head, image), lea(rva, head, table)) {
            (Some(old), Some(new)) => unsafe { victory_loader::patch(base + rva, &old, &new) }.map_err(|e| e.to_string()),
            _ => Err("the table of ours is out of reach".to_owned()),
        };
        if let Err(e) = done {
            tracing::warn!("hook: alias pool not enlarged: its page table's use at title+{rva:#x}: {e}");
            break;
        }
        moved += 1;
    }
    if moved < c.alias_page_table_uses.len() {
        for &(rva, head) in &c.alias_page_table_uses[..moved] {
            if let (Some(old), Some(new)) = (lea(rva, head, image), lea(rva, head, table)) {
                let _ = unsafe { victory_loader::patch(base + rva, &new, &old) };
            }
        }
        return;
    }
    let pages = c
        .alias_pages
        .iter()
        .filter(|&&(rva, opcode, count)| {
            let code = |n: u32| {
                let mut code = [opcode; 5];
                code[1..].copy_from_slice(&n.to_le_bytes());
                code
            };
            // SAFETY: exact image hash, mapped at `base`, before title runs.
            match unsafe { victory_loader::patch(base + rva, &code(count), &code(ALIAS_PAGES)) } {
                Ok(()) => true,
                Err(e) => {
                    tracing::warn!("hook: alias pool page count at title+{rva:#x} not patched: {e}");
                    false
                }
            }
        })
        .count();
    tracing::debug!(
        "hook: alias pool of {ALIAS_PAGES:#x} pages ({} MiB) in {pages} of {} console models",
        ALIAS_PAGES as usize >> 4,
        c.alias_pages.len()
    );
}

static VIEW_POOL_FREE: AtomicUsize = AtomicUsize::new(0);

extern "system" fn view_pool_freed(slot: u64) -> u64 {
    victory_hle::slotfree::defer(slot);
    0
}

/// Detours `desc_view_pool_free` so freed descriptor slots wait until in-flight
/// submissions finish before returning to the title's LIFO pool.
pub fn view_pool_free(blake3_hex: &str, base: usize) {
    let Some(f) = victory_game::hooks::hooks(blake3_hex).and_then(|h| h.view_pool_free) else {
        tracing::warn!("hook: none for this build (desc_view_pool_free)");
        return;
    };
    // SAFETY: exact build image mapped at `base`, before title runs.
    match unsafe {
        victory_loader::detour(base + f.rva, f.entry, f.rip_relative, view_pool_freed as *const () as usize, &VIEW_POOL_FREE)
    } {
        Ok(()) => {
            victory_hle::slotfree::placed(VIEW_POOL_FREE.load(Ordering::Acquire));
            tracing::debug!("hook: desc_view_pool_free at title+{:#x} (deferred slotfree)", f.rva);
        }
        Err(e) => tracing::warn!("hook: desc_view_pool_free at title+{:#x} not placed: {e}", f.rva),
    }
}
