//! Host textures for the textures the title places (`texevents`).

use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

use windows::Win32::Graphics::Direct3D12::*;
use windows::core::Interface;

pub(crate) const BLOCK: u64 = 64 << 20;

static PLACED_BYTES: AtomicU64 = AtomicU64::new(0);

#[track_caller]
pub(crate) fn texture(
    host: &crate::host::Host,
    desc: *const D3D12_RESOURCE_DESC,
    state: D3D12_RESOURCE_STATES,
) -> Option<ID3D12Resource> {
    // SAFETY: `desc` points to a valid `D3D12_RESOURCE_DESC`.
    let d = unsafe { &*desc };
    // SAFETY: valid device.
    let info = unsafe { host.device.GetResourceAllocationInfo(0, std::slice::from_ref(d)) };
    let bytes = info.SizeInBytes;
    if !crate::cardmem::may_grow(bytes) {
        crate::cardmem::add(crate::cardmem::PAST_TARGET, 1);
    }
    let heap = D3D12_HEAP_PROPERTIES {
        Type: D3D12_HEAP_TYPE_DEFAULT,
        ..Default::default()
    };
    let mut resource: Option<ID3D12Resource> = None;
    // SAFETY: valid device and resource desc.
    let res = unsafe {
        host.device.CreateCommittedResource(
            &heap,
            D3D12_HEAP_FLAG_NONE,
            d,
            state,
            None,
            &mut resource,
        )
    };
    match res.and_then(|()| resource.ok_or_else(|| windows::core::Error::from(windows::Win32::Foundation::E_FAIL))) {
        Ok(tex) => {
            crate::cardmem::add(crate::cardmem::PLACED, 1);
            PLACED_BYTES.fetch_add(bytes, Relaxed);
            crate::made::at("texture placed in a heap", bytes);
            let _ = tex.as_raw();
            Some(tex)
        }
        Err(e) => {
            static SAID: std::sync::Once = std::sync::Once::new();
            SAID.call_once(|| {
                tracing::error!(error = %e, bytes, "placed textures: texture allocation failed (said once)");
            });
            None
        }
    }
}

pub(crate) fn bytes() -> Option<[u64; 2]> {
    let b = PLACED_BYTES.load(Relaxed);
    (b > 0).then_some([b, b])
}

pub(crate) fn blocks() -> Option<[u64; 3]> {
    let b = PLACED_BYTES.load(Relaxed);
    (b > 0).then_some([1, b, b])
}
