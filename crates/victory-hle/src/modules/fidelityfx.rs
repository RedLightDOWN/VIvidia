//! FidelityFX pass-through wrapper.

use victory_loader::{ImportResolver, Resolution};
use victory_pe::ImportSymbol;

pub struct Interpose<'a, R> {
    pub inner: &'a R,
}

impl<R: ImportResolver> ImportResolver for Interpose<'_, R> {
    fn resolve(&self, dll: &str, symbol: &ImportSymbol) -> Resolution {
        self.inner.resolve(dll, symbol)
    }
}

pub fn load_order(_: &str) -> Option<&'static str> {
    None
}
