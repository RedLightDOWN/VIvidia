//! Non-RT handwritten/decompiled HLSL shader replacements (`shaders/replace/`),
//! compiled by `build.rs` into `target/shader-replace/<hash>.<stage>.dxil`.
//!
//! Only the code (`host.dxil`) is replaced: the translation's interface
//! (`HostShader`) is kept, with `t252` (`table_lists` identity slot map) and
//! `t253` (`view_shifts` zeroed shifts) bound as root SRVs when declared by
//! the replacement's `PSV0`.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

use victory_shader::emit::{HostShader, ROOT_CBV_SPACE, SAMPLER_SPACE, USER_DATA_SPACE};
use victory_shader::{Container, DxilProgram, FourCC, ShaderKind};
use windows::Win32::Graphics::Direct3D12::*;
use windows::Win32::Graphics::Dxgi::Common::*;

const STAGES: [(&str, ShaderKind); 4] = [
    ("vertex", ShaderKind::Vertex),
    ("pixel", ShaderKind::Pixel),
    ("compute", ShaderKind::Compute),
    ("mesh", ShaderKind::Mesh),
];

/// `t252` in `shaders/replace/*.hlsl`: identity table-slot map `[0, 1, 2, ...]`.
pub(crate) const SLOT_TABLES: u8 = 252;
/// `t253` in `shaders/replace/*.hlsl`: zeroed raw-view byte shifts.
pub(crate) const SLOT_SHIFTS: u8 = 253;

#[derive(Debug, Clone, Copy)]
struct Binding {
    kind: u32,
    space: u32,
    lower: u32,
    upper: u32,
    structure: bool,
}

const KIND_STRUCTURE: u32 = 16;

struct File {
    path: PathBuf,
    bytes: Vec<u8>,
    bindings: Vec<Binding>,
}

static LOADED: OnceLock<HashMap<(String, &'static str), File>> = OnceLock::new();
static APPLIED: AtomicU64 = AtomicU64::new(0);

fn folder() -> Option<PathBuf> {
    let named = std::env::var_os("VICTORY_SHADER_REPLACE").filter(|v| !v.is_empty())?;
    if named == "0" {
        return None;
    }
    if named != "1" {
        return Some(PathBuf::from(named));
    }
    let exe = std::env::current_exe().ok()?;
    let dir = exe.parent()?;
    let beside = dir.join("shader-replace");
    if beside.is_dir() {
        return Some(beside);
    }
    // Build tree: `target/<profile>/victory.exe` -> `target/shader-replace`,
    // or `target/<triple>/<profile>/victory.exe` -> `target/shader-replace`.
    for up in [2, 3] {
        let mut p = dir.to_path_buf();
        for _ in 0..(up - 1) {
            p = p.parent()?.to_path_buf();
        }
        let candidate = p.join("shader-replace");
        if candidate.is_dir() {
            return Some(candidate);
        }
    }
    None
}

fn key(name: &str) -> Option<(String, &'static str, ShaderKind)> {
    let stem = name.strip_suffix(".dxil")?;
    let (hash, stage) = stem.split_once('.')?;
    if hash.len() != 16 || !hash.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
        return None;
    }
    let &(_, kind) = STAGES.iter().find(|&&(s, _)| s == stage)?;
    Some((hash.to_owned(), STAGES.iter().find(|&&(s, _)| s == stage)?.0, kind))
}

fn bindings(c: &Container) -> Result<Vec<Binding>, String> {
    let psv = c.part(FourCC::PSV0).ok_or("no PSV0 part")?.data;
    let word = |at: usize| {
        psv.get(at..at + 4)
            .map(|b| u32::from_le_bytes(b.try_into().expect("4 bytes")))
            .ok_or_else(|| "PSV0 truncated".to_owned())
    };
    let info = word(0)? as usize;
    let count = word(4 + info)? as usize;
    if count == 0 {
        return Ok(Vec::new());
    }
    let stride = word(8 + info)? as usize;
    if stride < 16 {
        return Err(format!("PSV0 stride {stride} < 16"));
    }
    (0..count)
        .map(|i| {
            let at = 12 + info + i * stride;
            Ok(Binding {
                kind: word(at)?,
                space: word(at + 4)?,
                lower: word(at + 8)?,
                upper: word(at + 12)?,
                structure: stride >= 24 && word(at + 16)? == KIND_STRUCTURE,
            })
        })
        .collect()
}

fn load(path: &Path) -> Result<((String, &'static str), File), String> {
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or_default();
    let Some((hash, stage, kind)) = key(name) else {
        return Err("bad filename".to_owned());
    };
    let bytes = std::fs::read(path).map_err(|e| format!("unreadable: {e}"))?;
    let c = Container::parse(&bytes).map_err(|e| format!("container parse: {e}"))?;
    let part = c.part(FourCC::DXIL).ok_or("missing DXIL part")?;
    let program = DxilProgram::parse(part.data).map_err(|e| format!("DXIL parse: {e}"))?;
    if program.kind != kind {
        return Err(format!("stage mismatch {:?} vs {stage}", program.kind));
    }
    if c.part(FourCC::RTS0).is_some() {
        return Err("contains RTS0 root signature".to_owned());
    }
    let bindings = bindings(&c)?;
    Ok(((hash, stage), File { path: path.to_owned(), bytes, bindings }))
}

/// Loads compiled `.dxil` replacements once before title code runs.
pub fn open() {
    LOADED.get_or_init(|| {
        let mut map = HashMap::new();
        let Some(dir) = folder() else {
            tracing::warn!("shader replace: no shader-replace folder found; using translated shaders");
            return map;
        };
        let Ok(entries) = std::fs::read_dir(&dir) else {
            tracing::warn!(dir = %dir.display(), "shader replace: folder unreadable");
            return map;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.extension().and_then(|e| e.to_str()) != Some("dxil") {
                continue;
            }
            match load(&path) {
                Ok((k, f)) => {
                    map.insert(k, f);
                }
                Err(e) => tracing::warn!(file = %path.display(), "shader replace refused: {e}"),
            }
        }
        tracing::info!(count = map.len(), dir = %dir.display(), "shader replace: loaded non-RT replacements");
        map
    });
}

fn declared(host: &HostShader, b: &Binding, register: u32) -> bool {
    let root = |slots: &[u8]| b.space == ROOT_CBV_SPACE && u8::try_from(register).is_ok_and(|r| slots.contains(&r));
    match b.kind {
        2 => (b.space == USER_DATA_SPACE && register == 0 && host.user_data_dwords() > 0) || root(&host.root_cbvs),
        4 => {
            if b.structure {
                return false;
            }
            b.space == ROOT_CBV_SPACE
                && u8::try_from(register).is_ok_and(|r| {
                    r == SLOT_TABLES || r == SLOT_SHIFTS || host.root_srvs.contains(&r)
                })
        }
        7 => root(&host.root_uavs),
        1 => b.space == SAMPLER_SPACE && (register as usize) < host.static_samplers.len(),
        _ => false,
    }
}

/// Replaces `host.dxil` if a validated non-RT replacement exists for `(hash, stage)`.
pub(crate) fn apply(hash: &str, stage: &'static str, host: &mut HostShader) -> bool {
    let Some(map) = LOADED.get() else {
        return false;
    };
    let Some(file) = map.get(&(hash.to_owned(), stage)) else {
        return false;
    };
    for b in &file.bindings {
        if b.upper < b.lower || b.upper - b.lower > 64 {
            tracing::warn!(hash, stage, file = %file.path.display(), "shader replace refused: unbounded range");
            return false;
        }
        for reg in b.lower..=b.upper {
            if !declared(host, b, reg) {
                tracing::warn!(
                    hash,
                    stage,
                    kind = b.kind,
                    space = b.space,
                    reg,
                    file = %file.path.display(),
                    "shader replace refused: undeclared binding"
                );
                return false;
            }
        }
    }
    host.dxil = file.bytes.clone();
    for b in &file.bindings {
        if b.kind == 4 && b.space == ROOT_CBV_SPACE {
            for reg in b.lower..=b.upper {
                if let Ok(r) = u8::try_from(reg)
                    && (r == SLOT_TABLES || r == SLOT_SHIFTS)
                    && !host.root_srvs.contains(&r)
                {
                    host.root_srvs.push(r);
                }
            }
        }
    }
    let n = APPLIED.fetch_add(1, Relaxed) + 1;
    tracing::info!(hash, stage, total = n, "shader replaced with optimized HLSL");
    true
}

const SLOTS_LEN: usize = 1 << 21;

struct StaticBuffer {
    _resource: ID3D12Resource,
    gpu: u64,
}

unsafe impl Send for StaticBuffer {}
unsafe impl Sync for StaticBuffer {}

fn make_static_buffer(fill: impl FnOnce(&mut [u32])) -> Option<StaticBuffer> {
    let host = crate::host::host()?;
    let bytes = (SLOTS_LEN * std::mem::size_of::<u32>()) as u64;
    let props = D3D12_HEAP_PROPERTIES {
        Type: D3D12_HEAP_TYPE_UPLOAD,
        ..Default::default()
    };
    let desc = D3D12_RESOURCE_DESC {
        Dimension: D3D12_RESOURCE_DIMENSION_BUFFER,
        Width: bytes,
        Height: 1,
        DepthOrArraySize: 1,
        MipLevels: 1,
        Format: DXGI_FORMAT_UNKNOWN,
        SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
        Layout: D3D12_TEXTURE_LAYOUT_ROW_MAJOR,
        ..Default::default()
    };
    let mut resource: Option<ID3D12Resource> = None;
    // SAFETY: plain committed upload buffer creation on the host device.
    unsafe {
        host.device.CreateCommittedResource(
            &props,
            D3D12_HEAP_FLAG_NONE,
            &desc,
            D3D12_RESOURCE_STATE_GENERIC_READ,
            None,
            &mut resource,
        )
    }
    .ok()?;
    let resource = resource?;
    let mut ptr: *mut std::ffi::c_void = std::ptr::null_mut();
    let empty_read = D3D12_RANGE { Begin: 0, End: 0 };
    // SAFETY: mapping the newly created upload buffer once to initialize it.
    unsafe { resource.Map(0, Some(&empty_read), Some(&mut ptr)) }.ok()?;
    // SAFETY: `ptr` is valid for `SLOTS_LEN` u32s.
    let slice = unsafe { std::slice::from_raw_parts_mut(ptr.cast::<u32>(), SLOTS_LEN) };
    fill(slice);
    // SAFETY: unmapping subresource 0 after writing all bytes.
    unsafe { resource.Unmap(0, None) };
    // SAFETY: valid buffer resource.
    let gpu = unsafe { resource.GetGPUVirtualAddress() };
    Some(StaticBuffer { _resource: resource, gpu })
}

/// GPU virtual address of the identity `t252` (`table_lists`) buffer (`buf[i] = i`).
pub(crate) fn identity_table_lists_gpu() -> Option<u64> {
    static BUF: OnceLock<Option<StaticBuffer>> = OnceLock::new();
    BUF.get_or_init(|| {
        make_static_buffer(|s| {
            for (i, slot) in s.iter_mut().enumerate() {
                *slot = i as u32;
            }
        })
    })
    .as_ref()
    .map(|b| b.gpu)
}

/// GPU virtual address of the zeroed `t253` (`view_shifts`) buffer (`buf[i] = 0`).
pub(crate) fn zero_view_shifts_gpu() -> Option<u64> {
    static BUF: OnceLock<Option<StaticBuffer>> = OnceLock::new();
    BUF.get_or_init(|| make_static_buffer(|s| s.fill(0)))
        .as_ref()
        .map(|b| b.gpu)
}
