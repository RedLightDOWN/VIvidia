//! Which kernels run: the processor's answer and the switches, read once.

use std::sync::OnceLock;

use crate::features::{CpuFeatures, cpu};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SimdMode {
    Auto,
    Baseline,
    Avx2,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Subsystem {
    Memory,
    Audio,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SimdConfig {
    pub asked: SimdMode,
    pub vector: bool,
    pub memory: bool,
    pub audio: bool,
    pub fma: bool,
    pub verify: bool,
    pub cpu: CpuFeatures,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Refused {
    UnknownMode(String),
    NoAvx2,
}

impl SimdConfig {
    pub fn read(cpu: CpuFeatures, get: impl Fn(&str) -> Option<String>) -> (SimdConfig, Vec<Refused>) {
        let mut refused = Vec::new();
        let toggled = |name: &str| get(name).is_none_or(|v| v != "0");
        let asked_for = |name: &str| get(name).is_some_and(|v| v == "1");
        let asked = match get("VICTORY_SIMD").as_deref().map(str::trim) {
            None | Some("") | Some("auto") => SimdMode::Auto,
            Some("baseline") => SimdMode::Baseline,
            Some("avx2") => SimdMode::Avx2,
            Some(other) => {
                refused.push(Refused::UnknownMode(other.to_owned()));
                SimdMode::Auto
            }
        };
        let vector = match asked {
            SimdMode::Baseline => false,
            SimdMode::Auto => cpu.avx2,
            SimdMode::Avx2 => {
                if !cpu.avx2 {
                    refused.push(Refused::NoAvx2);
                }
                cpu.avx2
            }
        };
        let config = SimdConfig {
            asked,
            vector,
            memory: vector && toggled("VICTORY_SIMD_MEMORY"),
            audio: vector && toggled("VICTORY_SIMD_AUDIO"),
            fma: vector && cpu.fma && asked_for("VICTORY_SIMD_FMA"),
            verify: vector && asked_for("VICTORY_SIMD_VERIFY"),
            cpu,
        };
        (config, refused)
    }

    pub fn enabled(&self, subsystem: Subsystem) -> bool {
        match subsystem {
            Subsystem::Memory => self.memory,
            Subsystem::Audio => self.audio,
        }
    }
}

pub fn config() -> &'static SimdConfig {
    static CONFIG: OnceLock<SimdConfig> = OnceLock::new();
    CONFIG.get_or_init(|| {
        let (config, refused) = SimdConfig::read(cpu(), |name| std::env::var(name).ok());
        for refusal in &refused {
            match refusal {
                Refused::UnknownMode(mode) => {
                    tracing::warn!(mode = %mode, "VICTORY_SIMD is auto, baseline or avx2; running auto")
                }
                Refused::NoAvx2 => tracing::warn!("VICTORY_SIMD=avx2, but the processor has no AVX2; running the baseline"),
            }
        }
        tracing::info!(
            cpu = %config.cpu.names(),
            mode = ?config.asked,
            vector = config.vector,
            memory = config.memory,
            audio = config.audio,
            fma = config.fma,
            verify = config.verify,
            "SIMD kernels"
        );
        config
    })
}

pub fn enabled(subsystem: Subsystem) -> bool {
    config().enabled(subsystem)
}
