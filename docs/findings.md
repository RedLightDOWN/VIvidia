# What was learned on the RX 7900 XTX (2026-11-23 to 2026-11-25)

One PC: i9-12900K (8 fast cores, 8 slow ones, 24 threads), 64 GB, Radeon RX 7900 XTX
24 GB, Windows 11, 1440p, Series X profile. Figures are of diagnostics builds with a
screenshot a second. Scenes are not the same from run to run, so read differences
under about 5 % as nothing. What a switch does is in the comment where it is read.

## Where a frame goes

Median of whole runs, same part of the prologue: 280 ms, then 124, 103, 75, now 46-65.
On the water (first boat mission) 46-53 ms.

The title needs 33 ms. Of a 55 ms frame on the water:

- **The thread that prepares submissions: 48 ms.** It is the wall. Steps of the lists
  18 (refreshes of host copies 10), steps done on the card 7, waiting for descriptor
  records 6, asking the write watch 5, copies in the card's memory 4, the title's bytes
  under shader writes 4.
- **The card: about 41 ms busy**, the next wall.
- **List calls: 36,000 a frame, 230 ms of work** spread over eight threads. In a street
  chase 67,000 calls and 430 ms.
- Descriptor records copied as plain bytes: 400,000 slots looked at, 40,000 mirrored a
  frame, most of them empty.
- Landing what shaders wrote: 16 MB a frame put as dwords, on a thread of its own.

## The one idea behind most of it

On the console the CPU and the graphics processor share memory. Here they do not, so
everything one writes and the other reads must be noticed and moved. Every large cost
is one of four: **noticing** writes of the title (write watch, guards), **noticing**
writes of shaders (hashes on the card, compares on the CPU), **moving** them, and
**waiting** until an order is safe. Gains came from making each of them narrower
(dwords, not pages), wider (threads, AVX2) or later (on the card, behind the frame),
in that order of size:

| What | Frame before | after |
|---|---|---|
| Descriptor records of draws' tables left to the draws | 280 ms | about 124 |
| Our hash passes over card copies, 64 threads a piece | card 79 ms | 66 |
| Preparing on a thread of its own, refreshes and records spread | 103 | 75 |
| List calls written down and translated by eight threads (`VICTORY_THIN`) | 75 | 68 |
| Submissions joined, card steps, textures sent ahead | 68 | about 63 |
| Title bytes under shader writes compared with AVX2 on six threads | 14 ms of it | 4-7 |
| Stores into guarded memory looked at first, fewer guards reset | 69 ms of threads' time | about 6 |

(Each figure is from the run in which it was measured; they overlap and do not add up.)

## Faults found, and what they were

- **Boats sank, the sea plane went under.** The ocean's height and displacement maps are
  textures that compute passes write and the title's physics sample on the CPU. They were
  never brought back to title memory. Fixed by Geckomacabre's read-back as merged in
  fxceless/victory-fork f5c03f3b; on by default here (`VICTORY_TEXTURE_BACK=0`: off).
  With it the boat stays up through a whole run; without it sank in every one.
- **A device loss about every 16 minutes**: a page fault inside a texture made in the same
  tenth of a second. A slot showed it before its upload had run.
  `VICTORY_SHOW_AFTER=1`; none in the sessions since (likely fixed, not proven).
- **A rare lost write** (6 of 200 runs of a stress test): a view was mapped between our
  look at its guards and our lock, and views were opened one after another. None in 603
  runs after.
- **Blocky patches**: indirect dispatches cut at 65,535 groups.
- **Square holes and dashed edges in shadows**: pixel shaders that read their quad's
  neighbours with wave reads; on AMD helper lanes take no part in them.
- **Cube reflections too blurred, wrong materials**: DXIL's `Log` is base 2, and
  normalized buffer codes were one step off.
- **Every ray missed**: the dispatch flag that says counts are threads, not groups.

## Measured and not worth it

- Unordered early pipelines for everything (AMD's compiler crashed).
- Series S profile, smaller textures, a second drawing queue, `ASYNC_SUBMIT` off.
- Mapping pages on sixteen threads: no more pages mapped, frames longer.
- Scalar buffer loads four dwords a call (`VICTORY_SHADER_OPT=127`): no gain on this card.
- Wave sizes, fused multiply-adds, fast reciprocals, raw picked buffers, leaving out
  barriers: nothing to 0.1 ms each. Exact RDNA float rules (`VICTORY_RDNA_FLOAT`): 0.8 ms.
- Running the console's shader code natively on the card: the Windows driver takes no raw
  code, the two generations differ, and a Vulkan host layer ends at the same compiler. What
  is left to gain from shader code was guessed at under 1 ms.
- An on-screen panel of numbers (`VICTORY_PANEL`): it helps finding where a frame goes but
  costs some, so it is off and F3 shows it.

## What is next

1. The preparing thread: split what one submission does over two threads in a row; ask
   for the next submission while this one is sent; view the card's own buffers where fills
   copy them now.
2. The card: small buffers' copies in its own memory (`VICTORY_CARD_BUFFERS_MIN_KB=64`,
   after fxceless c36971b2; not measured here yet), and the passes that run for nothing
   without rays.
3. Stalls: 270-660 s of a session were full of frames over 200 ms, almost all while new
   pipelines were made. `victory warm`, and a quarter of the workers for the slow ones.
4. Outdoor flicker: suspected to be one bad indirect record that uses up its list's
   budget, so that every later draw of it is empty. The log's frame line counts them;
   `VICTORY_INDIRECT_REST=0` is the experiment.
5. Memory, 40-46 GB private: lists' allocators 9 GB, windows 7, uploads 4
   (`VICTORY_MEMORY_MAP=1` lists it).

## The other repositories, compared

Read up to 2026-11-25: Marvisak/VIctory, fxceless/victory-fork, DexNom/VIctory,
Belobug/VIctory-Belobug-AMD, FQY55kai/ZJOU-VICTORY. What was taken is in the history,
each commit naming its source. In short:

- Marvisak's commits hardly apply any more; nearly all of what they fix is here, often
  another way. Taken: nearest normalized codes, d16 views, shader model flags.
- fxceless: the base. Newest taken: texture read-back, small buffers on the card, hashes
  over a buffer's own bytes.
- DexNom: thread counts of ray dispatches, cube gradients, joined sparse ranges.
- Belobug: pipeline workers for screen passes, the ambient stand-in's idea, pipeline and
  constant buffer bookkeeping (romainhedouin).
- ZJOU: render targets not set again; some shader corrections are being looked at.

# What was learned on an RTX 5070 Ti Laptop (2026-11-27 to 2026-11-28)

One PC: i9-14900HX, 32 GB, RTX 5070 Ti Laptop 12 GB, Windows 11 26100, Series X profile
(and Series S for the DLSS runs), release and diagnostics builds. Windows are aligned by
index and kept only where `draws/frame` agrees within 5 %, and medians are used, never
means — the same run's own fps average has read 7.76 where its median read 2.44.

## Where a frame goes here

Series X, in the world: **383-410 ms median**. Of it, `preparing` on the submitting thread
161-375 ms, the card 177-290 ms, copying back 57-85 ms, and the three overlap.

Inside `preparing`, the largest single item is a settle waiting for the card — **226-326 ms**
— and a microsecond breakdown by what was read (added while measuring this) shows it is
**all one thing: a fill of upload memory**. The blame line then names the blocker: a fill of
`0x20` bytes waits for shader writes declared over `0x11600000+0xae00000` — 174 MB. That
range is the view's own extent (`descriptor/host.rs` `buffer_copy`), not an over-wide guess,
so tightening it is not available; `VICTORY_ROOT_UAV_MB` only bounds the root path and
changes nothing here (310.5 / 334.5 / 341.8 ms at default / 4 MB / 1 MB).

`card_steps.rs` describes the same phenomenon from the AMD side (a 480-byte constant buffer
waiting on eleven skinning dispatches that write through one 174 MB heap view).
`VICTORY_FILL_TITLE=1` moves the wait — read-wait 310 -> 226 ms and preparing 236 -> 117 ms
— but the frame median stays at 404 ms: the buckets trade places.

## Five things that did not move this frame, and the numbers

Each of these shortens work the frame does not wait on here. Reporting them so the next
person does not spend the days again:

| What was tried | What it changed | Frame |
|---|---|---|
| Leaving both shadow masks out | GPU -44 ms, fps 5.02 -> 6.46 | interiors and hair go dark, so not a fix |
| Halving the non-hair mask's dispatch | nothing measurable | the switch was not reaching that pass (indirect), retracted |
| Another branch's pipeline group (`-Fast`) | GPU -21 % (389 -> 308 ms) | 2.40 -> 2.40 fps |
| Striping the mapping lock, 4 stripes | GPU -24 %, and submit lock wait 202 -> 23 ms | 2.44 -> 2.36 fps; the win is only in **loading** frames: 499 -> 258 ms |
| DLSS Super Resolution, once the files were complete | 1.00 upscalings a frame, 375 done, none failed | 400 ms against 399 without it |
| The title's own upscaler set lower (`fsrQuality` 2 -> 4) | internal resolution clearly lower | 406 ms against 400 |

The last two make the point best: **lowering what the card renders changes nothing**, so
this frame is not limited by pixel work, and the `on the GPU` figure is not pure execution
time either — it moves with the queue.

## Faults found

- **No DLSS at all, for days, without a word.** `victory.exe upscaler-check` said
  "DLSS NOT supported ... feature missing" against a Streamline folder that had
  `sl.dlss_g.dll` but no `sl.dlss.dll` or `nvngx_dlss.dll`. `victory.exe get-dlss` fixed it
  and the same check then said "DLSS supported, frame generation supported". Worth having
  the check say which file is missing, not just which feature.
- **A MiB count that wrapped.** `VICTORY_UPLOAD_QUEUE` parsed a MiB count with
  `mebibytes << 20`, so a large enough setting became a small gate. `checked_mul` now, with a
  test, found by ANDREANIADS reading the pull request.
- **A pad that was never there.** The title's XInput slot asked the system `XInputGetState`,
  which answers 1167 on all four slots for a GameInput synthetic pad; loading
  `Microsoft GameInput\x64\XInput1_3.dll` first makes the pad appear.

## The one lever left

Since neither GPU work nor internal resolution moves the frame, what is left is the
submission pipeline itself: every submission is prepared, sent, waited for and copied back
before the next is looked at (`VICTORY_LATE_WAIT` off by default, and its two stages moved
preparing 105 -> 69 ms while the frame stayed put). Two frames in flight end to end —
`settle`, the relay that lands flights, `copied_read`, the queue behind — is the next thing
worth measuring, and the only one of these that can plausibly reach 15 fps at Series X.

# What was learned on an RTX 5080 (2026-11-27)

One PC: Ryzen 9 9950X3D (16 cores, 32 threads), 64 GB, RTX 5080 16 GB (driver 621.24),
Windows 11 26300, NVMe SSD. Series X profile, 2560x1440 output, DLSS Performance, frame
generation off, diagnostics build at `df2daaf`, pipelines made ahead with `victory warm`.
Two runs over the same stretch of the title, from the same save: the cutscenes of Lucia's
arrest, the café and the prison interview, then Jason's introduction on the boat and a
minute standing still on it. Run A with the launcher's settings, run B the same plus
`VICTORY_BVH_BUILDER=1` (and `VICTORY_BVH_TRACE=1`). Figures are the log's ten-second lines;
"steady" is the last 70 s of each run, on the boat, where `draws/frame` agrees within 5 %.

## Without the builder: the card waits for us

| Run A | Median of the run | Steady (boat) |
|---|---|---|
| Frames a second | 35.2 (p10 26.1, p90 45.2) | 34-38 |
| Frame | 28.4 ms | 26-29 ms |
| `preparing` | 21.1 ms | 20-22 ms |
| The card busy, by its own clock | 71 % | 68-87 % |
| Draws dropped without a host pipeline | 127 a frame | 80-90 |

The card is idle 8-9 ms of a frame, and the log names that time as "while the submitting
thread was working (the card idle behind us)". On this card the frame is the submitting
thread's, as on the 7900 XTX.

## With the builder: the cost is on the CPU here, not on the card

| Steady, on the boat | A | B (`VICTORY_BVH_BUILDER=1`) |
|---|---|---|
| Frames a second | ~35 | ~23.5 |
| Frame | ~28 ms | ~42 ms |
| `preparing` | 20.5 ms | 31 ms |
| The submitting thread worked | 26.5 ms | 44.4 ms |
| The card busy | 68-87 % | 62-84 % |
| The card idle behind us | ~8 ms | 8-15 ms |
| Copies (frame line) | 10.0 ms, 37 MB | 15.1 ms, 41 MB |
| Copying back (relay) | 5.2 ms | 9.1 ms |
| Landing: merging what was fetched | 1.6 ms | 4.9 ms |
| Landing threads waiting for the title's bytes going in | 1.1 ms | 9.5 ms |
| Draws dropped without a host pipeline | 80-90 a frame | 1 |

On the 7900 XTX the builder cost some 40 ms of the card a frame (`fork-ray-tracing.md`).
On the RTX 5080 the card keeps its headroom and is still idle behind the submitting thread;
what grows is our side of title memory by address (23,810 pages, 1.5 GB in 25 arenas, about
24 pages a frame touched with no copy): copies, copying back and landing. So here 30 fps
with the title's ray tracing is the same problem as 30 fps without it, the submitting
thread, plus about 10 ms of landing and copies.

The 127 draws a frame dropped in run A are 1 in run B: they are passes that need the
builder's pipelines.

## The first minutes with the builder

Run B was made twice; the second time after a `victory warm` that found nothing left to
make (88,605 pipelines known, all made before). Both times the first three minutes of the
cutscenes ran at 1-4 frames a second (frames of 270-930 ms), and both times the boat settled
at the same figures (second run: 21-25 fps, 39-47 ms, `preparing` 27-31 ms). So the slow
start is not pipelines missing from the driver's cache. What the log shows in it:

- The builder unpacking the shipped static structures: 700-1,040 builder dispatches a
  frame, 30-75 MB of packed structures arriving every ten seconds, 500-1,050 pages a frame
  touched that had no copy yet. After about two minutes it falls to 180-280 dispatches.
- Pipelines still being made: about 1,100 in flight at the start, drained after 3.5 min
  (run A, same build and book: about 830, drained in one minute).
- The card 6-20 % busy and, of a 270 ms frame, about 190 ms "while the title had not
  submitted": the title itself is not giving us work then. What it waits for is not shown
  by these lines.

Cutscene audio ran on meanwhile while the picture stood still for seconds (for less time in
the second run). The picture, both times: blown-out light and black patches, more broken
than without the builder; milder in the second run.
## The structures' sizes

Of the copies of dynamic structures `VICTORY_BVH_TRACE` recorded, 175 of 2,972 (first run)
and 63 of 2,967 (second) were of a structure whose compacted size it had seen arrive; it saw
each size arrive one frame after it was asked (`0x0 -> 0x21300`). Whether the other copies
used a stale size, or the trace does not tie them to their ask, is not settled by these runs.

## Shaders on 32-lane waves

`victory shaders` with `VICTORY_HOST_WAVE=32`: 25,760 in the cache, 225 do not translate:
198 containers without a vertex, pixel, compute or mesh program, 22 wave64 programs with no
wave32 lowering, 5 with a descriptor read only as data. Two of the 22 were created in these
runs (`6b82bc7d22016cb5`, `a10179ab7eda0dc3`, both compute).

# What was measured on the RTX 4090 (2026-11-28)

One PC: i9-13900K (24 cores, 32 threads), 63.7 GB, GeForce RTX 4090 24 GB, build 1.0.2.1,
release build unless said, Series S profile, 1280x720 internal. The launcher is
`C:\GTA6\Start-GTA6-DebugLog.ps1`; runs were made by `C:\GTA6\work\measure.ps1`, which is that
launcher's settings plus info-level frame lines and a window-caption sample every second
(logs, samples and captures stay in `C:\GTA6\work`).

## The title waits for a pad, not for the window

Nothing advances the title from the keyboard while its window is not in the foreground: the
host input maps Enter to the stand-in pad's A (`gameinput.rs`, `FALLBACK_BUTTONS`) but reads the
keyboard with `GetAsyncKeyState` only while the title has focus, and an injected key from a
script does not take focus reliably. `VICTORY_KEYS=10:Enter` presses A ten seconds after input
starts, with or without focus, and the title goes on by itself: that is how every run below was
driven. An unattended run also needs its `victory.exe` killed at the end — a killed launcher
leaves the title running, and two titles at once fight for the one card.

## Where a frame goes

The opening cutscene is locked at 30 fps by the title (33.3 ms/frame at 8-10 draws). The world
begins about 41 s in. First street scene, release build: 26.9-29 fps, 33.7-37.1 ms/frame median,
2,400-4,600 draws/frame. Diagnostic build, same point and later: 24.4 fps, 41.0 ms/frame.

Both obvious shortcuts on the copy path are closed (2026-11-28, diag build, `VICTORY_COPY_MODE`):

* `plain` — copy without the mapped-page guard — **ends the run at the first title page that is
  not there** (about 34 s in, in the cutscene, exit 0 with nothing logged). The guard is not
  instrumentation: `copy_mapped` reads title memory through the kernel exactly so an unmapped
  page cannot fault the submitting thread. Any faster copy must keep that property.
* `none` — skip the copies — does not isolate their cost, it changes what the run is: the
  title's bytes never reach the card, the waits for memory values it expects stop being met, and
  the frame becomes 2,300-9,000 ms (0 fps) with the same draw counts. So it says nothing about
  headroom.

So the 12-15 ms and 76-83 MB a frame is not removable by a switch or by dropping the guard: it
is a design cost of the write-watch + refresh model, and taking it down means changing how a
title's changed pages reach the card (a GPU-side upload path, or re-reading only what the write
watch names), not tuning this loop.

## The win that did work: the title's writes beside the guards

`VICTORY_COPY_BESIDE=1` with `VICTORY_STORE_BESIDE=1` (the title's `memcpy`/`memmove`/`memset`
are ours and put bytes beside the guards, and a faulting store is done there instead of opening
the block) is worth about a fifth of the frame on this machine. Same hardware, same prologue,
same profile, samples bucketed by draws a frame so the scenes can be compared:

| draws/frame | baseline | beside | |
|---|---:|---:|---|
| 800-1,500 | 32.7 ms | 31.1 ms | diag |
| 1,500-2,500 | 40.2 | 36.1 | diag |
| 2,500-3,500 | 43.6 | 39.6 | diag |
| 2,500-3,500 | 38.0 | 33.8 | release |
| 3,500-5,000 | 47.0 | 46.4 | diag |
| **all world samples** | **41.4** | **33.2** | diag; 30 fps or better 33 % -> 59 % |

Release build, whole prologue: median 33.3 -> 30.5 ms, frames at 30 fps or better 53 % -> 68 %;
the sustained stretch at 1,000-1,600 draws (77-134 s of a run) held 34-38 fps, 26.5-30.3 ms.
Both are now in `Start-GTA6-DebugLog.ps1` and `Start-GTA6-RT.ps1`.

Checked against pictures: frames of the boat scene at 1,000+ draws with these on show the
characters, bottles, sky and water intact, and black (transition) frames are *not* more frequent
— 8.3 % of captured frames against 11.8 % without.

## What the heaviest scenes are still made of

Where the beside switch does not reach, at 6,868 draws a frame (release): 60.3 ms, of which
43.2 preparing — **copies 21.7 ms / 102.0 MB**, **copying back 11.9 ms / 22.1 MB**, and the
**heap buffers' pass 13.9-15.6 ms** (it is 4.7-7.9 ms in the street scene). The copy volume
itself grows with the scene (86.5 -> 102.0 MB), so the next step is that volume and the heap
pass, not this switch: about 22 + 12 + 15 ms of a 60 ms frame.

The split of the release line (the `ms/frame (` line of `victory_gpu::host`):

| | first street scene |
|---|---|
| frame | 37.1 ms |
| preparing, the submitting thread | 30.4 ms |
| of that, title memory copies to the card | 12.4 ms / 76.1 MB |
| of that, copying back | 8.1 ms / 21.3 MB |
| of that, texture refreshes | 1.0 ms / 21.2 MB hashed |
| **waiting for the card, on the GPU** | **0.0 ms** |

The card's own clock says 11.6 ms of the frame had nothing of ours queued and the card is about
66 % busy. In later gameplay the copies grow: 15.1 ms / 82.8 MB up and 8.4 ms / 22.0 MB back at
41.0 ms/frame. So the frame is not GPU-bound: it is the CPU moving 80-105 MB a frame across the
bus in `Step::Mapped`/`Step::Placed`, plus the texture refresh walk. That, not the translator,
is what stands between this scene and 33.3 ms.

The submitting thread's detail line splits the 30.4 ms further: 18.1 ms in the lists' steps
(12.8 of them refreshes, in 42 flushes of 5,567 ranges of which 4,634 are already known to copy
nothing and 4,793 are taken on several threads), 6.6 ms for copies in the card's memory, 3.0
asking the write watch, 2.0 planning steps done on the card, 1.7 under flights' writes, 1.4
sending. The pass over the heap's views costs another 5.2 ms looking at slots, 3.5 for their
copies' spans and 3.0-6.0 for textures, 3.0 waited for at the lists' close.

Drops, of 2,868 draws a frame: 2 named in `VICTORY_LEAVE_OUT`, 498 "shades ray-tracing hits
without BVH" (left out on purpose while the structure builder is off), and 120 more without a
host pipeline that no reason line accounts for. Only one shader fails to translate in a run
(`6b82bc7d22016cb5`, compute, of the 22), so those 120 are not a translator gap.

## The 225 that do not translate, by what they are

`VICTORY_FAIL_DUMP` with `VICTORY_FAIL_DUMP_EACH=0` now writes all of them, keyed by hash: 222
distinct containers, 195 of them holding one `Gs` program and nothing else, 22 compute, 5
compute. `victory shaders` names the stage now.

* **195** geometry-only containers, all 1,024 bytes of code. **No run draws one**: the pipeline
  book (`known-shaders.bin`, the stage byte by `known.rs`'s own stage list) holds vertex, pixel,
  compute and mesh shaders only — 1,162 vertex, 8,519 pixel, 2,763 compute, 6,685 mesh — and no
  geometry stage at all, and no run logs a geometry shader failing to translate. They are dead
  code, so emitting a geometry stage for them would add risk and change nothing on screen.
* **3** containers with no program at all.
* **22** compute programs that all stop at the same gate: `lower.rs` splits a console wave64 into
  two host waves and refuses when one region (blocks not every lane runs) holds both an LDS write
  and an LDS read, because no group barrier can go inside it and a barrier there would hang a
  group whose threads never arrive. `VICTORY_WAVE_WHY=1` says exactly that for all 22
  (`LDS in a group over 32` + `an LDS read and write in one lane-branch region`, some also with
  `mask as data`, `v_mbcnt`, `v_readlane`). Two of them (`6832a9da15c2e584`, `6b82bc7d22016cb5`,
  `vfx_triangleClip:CS_CollectTriangles*`, groups of 1,024) ask for 8,193 LDS dwords of the
  host's 8,192: the program's own 8,192 and one the translation adds. All 22 are in the title's
  pipeline book, so their dispatches really are dropped — `water_shading:CS_TransmissionVolumetrics`
  and `_VolumePortalsOnly` among them, and the prologue's shoreline water renders as a flat
  mottled sheet.
* **5** of the `shadowmask:CS_TraceShadowRays_Half` family: the descriptor load's table offset is
  a runtime value (`s_load_dwordx4 s[24:27], s[6:7], s24`) and `view_address` answers only for a
  static one (`a.dynamic.is_some()` refuses), so the address the program builds from the
  descriptor's dwords 0-1 has no host value. `USER_VIEW_ADDRESS` gives one address per
  (slot, dword) as a root constant; a computed dword needs a table the host fills instead.

## What the copy counters say (diag, world, beside on)

`victory_gpu::copystat` has to be enabled in `VICTORY_LOG` by its own name — it is a sibling of
`host`, not a child, so `victory_gpu::host=info` never printed it:

```
copies per frame: 16.3 submissions; 2680 title copies 3.0 MB; 12321 refreshes 9374.7 MB,
0 skipped; 144 runs; 0 queries, moves 21.06 ms, 2.46 MB unmapped; 1886 page faults;
314 watches 12.07 ms, 6165.7 MB checked, 6129.9 MB unchanged; 13.3 fallbacks; 156 guard faults;
textures 0.1 MB watched and changed, 50.1 MB hashed, 5.7 MB of them changed
```

Read that as: a frame checks **6,165.7 MB** of title memory for changes to find **35.8 MB** that
changed (99.4 % unchanged, 172:1), in 12.07 ms of watch asking; and the `moves` — the kernel
(`ReadProcessMemory`) copies themselves — are **21.06 ms** for the ~80 MB that goes up, about
3.8 GB/s, which is close to what a kernel copy gives. Only 2.46 MB a frame is unmapped, so the
guard is not the cost either. Both numbers scale with how much the title writes, which is why
the heavy scenes (102 MB, 6,868 draws) reach 60 ms while the boat scene sits at 28 ms.

So the next step is neither of the two dead ends above: it is that **six gigabytes of memory are
examined each frame to find thirty-six megabytes of change**, and that the bytes found are then
carried by a kernel copy. The first wants the write-watch granularity to follow the pages the
title actually writes (the journal already notes them) instead of re-checking every block of
every copy; the second wants the changed pages handed to the card without a second copy through
the CPU.

## Twenty of the 22 wave64 programs now translate (2026-11-28)

`victory shaders` with `VICTORY_HOST_WAVE=32`: **25,780 translated, 205 refused** (was 25,760 and
225). The 20 that moved are named by digest in `emit/mod.rs` `split_lds_kernel`, which turns on
the wave-wide form (`widen`) for them: GPU particles from dynamic and skinned models, projected
decal trails, the screen-space hair shadow masks, and the water transmission volumetrics. All
20 stop at the same place in `lower.rs` — one region holds both an LDS write and an LDS read
with no every-lane block between, so no group barrier can be placed inside it.

What is left of the 22: `vfx_triangleClip:CS_CollectTriangles` and `_Meshlets` (groups of
1,024), refused for a different reason — 8,193 LDS dwords of the host's 8,192, the program's own
8,192 and one the translation adds.

Playing with them on (release, the whole prologue, 165 s): **no device removal and no hang** — 0
lines naming `0x887A0006`, the run completed through the heaviest scenes. It costs speed, though:
frames at 30 fps or better 68 % -> 66 %, and 2,500-3,500 draws 33.8 -> 37.3 ms. So they buy
particles, decal trails, hair shadows and water volumetrics for about 3 ms in the middle of the
range — worth it once the copy work below lands, not instead of it.

# What was learned on the RTX 4090 / i9-13900K (2026-11-29)

Native Series S (1280x720), release build, no DLSS or Frame Generation. Same autosave,
entered through the normal launcher and allowed to stream before sampling. The figures
are the in-game ten-second frame lines; draws vary by a few hundred between runs.

## Where the heavy frame goes

| draws/frame | frame | preparing | copy-back |
| ---: | ---: | ---: | ---: |
| 1,507 | 32.6 ms (30.7 fps) | 27.6 ms | 8.9 ms |
| 3,133 | 38.1 ms (26.2 fps) | 30.4 ms | 13.5 ms |
| 3,230 | 39.8 ms (25.2 fps) | 30.3 ms | 13.4 ms |
| 4,187 | 42.1 ms (23.7 fps) | 30.1 ms | 12.5 ms |

Of a 3,133-draw preparing: refreshes 9.5 ms, `card_before` 6.4 ms, the one
write-watch asking 4.3 ms, card-step planning 3.2 ms, title bytes under flights'
writes 2.7 ms, sending 1.9 ms. Copy-back runs on the relay thread and overlaps
preparing, but its tail still costs about 13 ms.

`card_before` splits as 0.6 ms gathering what changed, 2.7 ms declaring and
taking the sends, 1.9 ms recording the sync list (204 hash passes), 0.2 ms
planning the compare, 0.7 ms recording it. The refresh-front split is 0.6 ms
walking the steps, 0.3 ms filtering what is known unchanged, and 4.6 ms actually
copying; the remaining refresh time is `flush_one` (2.4 ms) and other flushes.

## What helped

- **Pin the Neptune workers like the other helper pools.** `turbo::parallel_for`
  workers had no fast-core selection and no helper priority. Asking for both
  moved refreshes from 10.8 to 9.4 ms in a comparable window.
- **`VICTORY_JOIN_PARTS=16`.** A small fixed-overhead win; 32 was not better.
- **Address-keyed tables** for `card_before`'s declared/whole/dirty checks and for
  relay range merging. No visual change; removes nested `Arc::ptr_eq` scans.

## What did not

- **Deferring `shadow.writing` to batch pre-write refreshes.** The first version
  regressed heavy scenes to 8-12 fps and can overwrite one host copy's bytes from
  another alias of the same title range. A version restricted to disjoint spans
  had no measurable gain and was removed. The snapshot must stay immediately
  behind its copy's refresh.
- `VICTORY_TURBO_THREADS=10` (105 ms preparing), `VICTORY_LAND_THREADS=8`
  (landing merge 3.9 -> 5.8 ms), `VICTORY_ASK_EARLY=2` (no ask win),
  `VICTORY_AHEAD_GAP_MB=32` (ask 4.1 -> 5.7 ms), and `VICTORY_CARD_STEPS=1`
  (-2.4 ms planning, +8.8 ms flight waits).

## Next

The target is 33.3 ms; 3,133 draws are at 38.1. The next gains must come from
the 9.5 ms refresh and 6.4 ms card-copy preparation, not from more worker threads.
Splitting a large single-copy refresh into page-level work would need to preserve
the write-watch journal, the partial-page history, and the pending-write gaps.

# Leonida Continued non-RT merge (2026-11-29)

The reference tree was `mandy-main/d3d12` (Leonida Continued). Only non-ray-tracing
pieces that could be reviewed and tested on their own were taken. No `bvh.rs`,
`LEONIDA_BVH_BUILDER`, BVH arenas, DLSS, or Frame Generation code was imported.

## Taken

- `xmem`: 16 MiB sections (`VICTORY_SECTION_MB=16`), 22 xmem tests pass.
- Host: root state cache (`VICTORY_STATE_CACHE`), direct R32_UINT/R32_SINT to
  R9G9B9E5 alias copies (`VICTORY_ALIAS_DIRECT=1`), placed-title writes
  (`VICTORY_PLACED_TITLE=1`), indirect batch 4 (`VICTORY_INDIRECT_BATCH=4`),
  linear immediate samplers for `PS_Composite`, ambient NaN/Inf clearing and the
  Reflect/Alpha roles, and `OMSetSampleMaskX` (slot 142).
- Shader: `GUARDS` (128) and `CHAINS` (256) clean-up passes in
  `emit/bitcode/opt.rs` (default 447, `VICTORY_SHADER_OPT=511` for every pass);
  `lds_init`, `lds_flags`, and `lds_exact` as exact LDS forms. The LDS switches
  are part of the shader-cache key.
- The four ambient `guard_reflect` references to the old cbuffer name `unused`
  were corrected to `once`.

## Left out, and why

- `paired.rs` is not a drop-in module: it needs a per-thread `LaneState` twin,
  `swap_lanes`, paired instruction lowering, and a second branch of `emit`
  (2,000+ changed lines in `lower.rs`/`mod.rs`). Replacing those files wholesale
  would also bring unrelated Leonida changes and collide with VIvidia's
  `water_tile_slots`, `round_even`, and `nan_guard` work. It needs a dedicated
  port and an in-game pass.
- `halves.rs` needs a new `half_views` field carried through `Lowered`,
  `HostShader`, the shader cache encoding, and every test constructor, plus a
  change in typed-load lowering. It was not taken in this pass.
- `port_descriptors.rs`, `port_cbv.rs`, `BARRIER_MERGE`, and `COPYBACK_ELIDE`
  depend on Leonida emitter/synchronisation shapes or change write-watch and
  copy-back semantics. They were reviewed and deferred rather than weakening
  the lossless path without a visual run.

## Verification state

`cargo build --release -p victory` passes, `victory-gpu --lib` is 463 passed,
`cargo xtask policy` reports 306 files ok, and the targeted shader tests
(`emit::bitcode::opt`, `emit::lower::tests`, ambient) pass. The full shader suite
contains hardware tests that hang or fail in a headless run; it was not used as
the merge gate. No gameplay run was made; the user will inspect the diff and run
the muted 170 s measurement.
