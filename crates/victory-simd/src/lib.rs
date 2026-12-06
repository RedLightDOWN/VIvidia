//! Shared SIMD kernels, each beside the scalar code it must agree with.

pub mod dispatch;
pub mod features;
pub mod float;
pub mod memory;

pub use dispatch::{SimdConfig, SimdMode, Subsystem, config, enabled};
pub use features::{CpuFeatures, cpu};
pub use float::{FloatKernels, float_kernels};
pub use memory::{ByteKernels, byte_kernels};
