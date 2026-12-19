//! Our implementation of the Xbox system API surface.
//!
//! A title imports from three kinds of DLLs, and each gets its own policy:
//!
//! | kind | examples | handled by |
//! |------|----------|------------|
//! | Windows API sets the console shares with PC | `api-ms-win-core-synch-*`, `ws2_32.dll` | host pass-through, overridden here where console behaviour differs (paths, memory) |
//! | console-only system APIs | `xgameruntime.dll`, `xmem.dll`, `d3d12_xs.dll` | implemented here, in [`modules`] |
//! | anything else | | an unimplemented-import stub from the loader |
//!
//! Resolution order for every import: an implementation in [`modules`],
//! then the host if [`HostPolicy`] allows that DLL, then `Missing`.

/// Asserts a struct's size and field offsets against the Xbox console ABI.
#[cfg(test)]
macro_rules! assert_layout {
    ($t:ty, $size:expr, { $($field:ident: $offset:expr),* $(,)? }) => {{
        assert_eq!(::core::mem::size_of::<$t>(), $size, "size of {}", stringify!($t));
        $(
            assert_eq!(
                ::core::mem::offset_of!($t, $field),
                $offset,
                "{}.{}",
                stringify!($t),
                stringify!($field)
            );
        )*
    }};
}

pub mod firstperson;
mod host;
pub mod mousehook;
pub mod modules;
pub mod inputnames;
pub mod joinwake;
mod registry;
pub mod rainrange;
pub mod runtime;
pub mod mapmouse;
pub mod settings;
pub mod spatial_fallback;
pub mod vehicle;

pub use host::HostPolicy;
pub use registry::{HleExport, HleModule, registry};
pub use victory_gpu::bvh;
pub use victory_gpu::cardmem;
pub use victory_gpu::cardzones;
pub use victory_gpu::dlss;
pub use victory_gpu::dlssfg;
pub use victory_gpu::mfg;
pub use victory_gpu::ffx;
pub use victory_gpu::fsr;
pub use victory_gpu::sharpen;
pub use victory_gpu::slfg;
pub use victory_gpu::console;
pub use victory_gpu::copyback;
pub use victory_gpu::descriptor::translate_as_host;
pub use victory_gpu::reflex;
pub use modules::xmem::alias_pool_pages;
pub use victory_gpu::title_wc_heap;
pub use victory_gpu::wcdemand;
pub use victory_gpu::descriptor::view_slot_freed;
pub use victory_gpu::descriptor::view_slot_freeing;
pub use victory_gpu::heapfeed;
pub use victory_gpu::mips;
pub use victory_gpu::slotfree;
#[cfg(feature = "diagnostics")]
pub use victory_gpu::tableslots;
pub use victory_gpu::rootsize;
pub use victory_gpu::pager;
pub use victory_gpu::pieces;
pub use victory_gpu::streamed;
pub use victory_gpu::tablefill;
pub use victory_gpu::texevents;
pub use victory_gpu::wcheap;

use victory_loader::{ImportResolver, Provenance, Resolution};
use victory_pe::ImportSymbol;

/// Resolves a title's imports against our runtime and the host.
#[derive(Debug, Default)]
pub struct HleResolver {
    pub host: HostPolicy,
}

impl HleResolver {
    pub fn new(host: HostPolicy) -> Self {
        HleResolver { host }
    }

    /// Where an import would come from, without binding anything.
    pub fn classify(&self, dll: &str, symbol: &ImportSymbol) -> Option<Provenance> {
        match self.resolve(dll, symbol) {
            Resolution::Found { provenance, .. } => Some(provenance),
            Resolution::Missing => None,
        }
    }
}

impl ImportResolver for HleResolver {
    fn resolve(&self, dll: &str, symbol: &ImportSymbol) -> Resolution {
        // Ordinal imports look up `#n`.
        if let Some(address) = registry::lookup(dll, &symbol.to_string()) {
            return Resolution::Found {
                address,
                provenance: Provenance::Hle,
            };
        }
        match self.host.resolve(dll, symbol) {
            Some(address) => Resolution::Found {
                address,
                provenance: Provenance::Host,
            },
            None => Resolution::Missing,
        }
    }
}

/// A hook's after stub (`mapmouse`, `vehicle`, `mousehook`) ran on a thread
/// with no call of the hooked function pending: the return address it would
/// put back is lost, so the title cannot go on. Said in the log and the
/// crash log before the process ends (`abort` runs no handler that would
/// write either, and a report of a silent exit has nothing to go on).
pub(crate) fn hook_return_lost(hook: &str) -> ! {
    let text = hook_return_lost_text(hook, std::thread::current().name());
    tracing::error!("{text}");
    victory_loader::log_crash(&text);
    std::process::abort();
}

fn hook_return_lost_text(hook: &str, thread: Option<&str>) -> String {
    format!(
        "larp: {hook} returned on thread {} with no call of it pending (its return address is lost); ending",
        thread.unwrap_or("?")
    )
}

#[cfg(test)]
mod hook_return_lost_tests {
    #[test]
    fn the_crash_log_names_the_hook_and_the_thread() {
        let text = super::hook_return_lost_text("the map camera hook", Some("title 7"));
        assert!(
            text.starts_with("larp: the map camera hook returned on thread title 7 "),
            "{text}"
        );
        assert!(super::hook_return_lost_text("x", None).contains("thread ?"));
    }
}

/// Compatibility shim for `apps/victory/src/play.rs`.
pub mod streamline {
    pub const SHADER_MODEL_NEEDED: (u32, u32) = (6, 6);

    pub fn adapter_name() -> Option<String> {
        use victory_gpu::mfg::Arch;
        Some(match victory_gpu::mfg::arch() {
            Arch::Ada => "NVIDIA GeForce RTX 40".to_owned(),
            Arch::Blackwell => "NVIDIA GeForce RTX 50".to_owned(),
            _ => String::new(),
        })
    }

    pub fn dlss_framegen_card(card: &str) -> bool {
        let lower = card.to_ascii_lowercase();
        if lower.contains("ada") || lower.contains("blackwell") {
            return true;
        }
        if lower.contains("quadro") || lower.contains("rtx a") {
            return false;
        }
        if let Some(at) = lower.find("rtx ") {
            let digits: String = lower[at + 4..].chars().take_while(|c| c.is_ascii_digit()).collect();
            if let Ok(model) = digits.parse::<u32>() {
                return model >= 4000;
            }
        }
        false
    }

    pub fn load_mod(label: &str, path: &std::path::Path) -> Result<(), String> {
        #[cfg(windows)]
        {
            use std::os::windows::ffi::OsStrExt;
            let wide: Vec<u16> = path.as_os_str().encode_wide().chain(Some(0)).collect();
            // SAFETY: null-terminated wide path.
            let h = unsafe { windows_sys::Win32::System::LibraryLoader::LoadLibraryW(wide.as_ptr()) };
            if h.is_null() {
                return Err(format!("{label}: LoadLibraryW({}) failed", path.display()));
            }
            victory_gpu::mfg::set_external_loaded(true);
            Ok(())
        }
        #[cfg(not(windows))]
        {
            let _ = (label, path);
            Err("not supported on this platform".to_owned())
        }
    }
}
