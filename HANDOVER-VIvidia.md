# VIvidia 项目状态与技术交付说明（2026-12-09）

> **定位**：`VIvidia` 是一个面向 **Windows x86-64 / Direct3D 12 (SM 6.6+, NVIDIA RTX Wave32 与 DXR 1.1 优化)** 的清洁室（clean-room）Xbox Series (Scarlett) 用户态兼容运行时、D3D12.X 转换层与 RDNA2/GFX10-to-DXIL 着色器重编译器研究项目。
>
> **合规说明**：本仓库不包含任何第三方可执行文件、专有游戏资源、密钥、SDK 二进制或提取的数据；受静态策略 `cargo xtask policy` 严格约束（见 [docs/asset-policy.md](docs/asset-policy.md)）。

---

## 一、核心架构与当前状态

1. **PE32+ 加载与 CPU 兼容层（`victory-pe`、`victory-loader`）**
   - 直接将 Xbox Series x86-64 PE32+ 镜像映射到宿主进程，完成导入表绑定、静态 TLS 槽位重定向、Zen 2 特有指令（`clzero`）VEH 仿真及崩溃栈记录（`crashes.log`）。
2. **高级运行时与外设输入（`victory-hle`）**
   - 实现 `xgameruntime.dll` 桩、虚拟存档与持久化路径（`VICTORY_DATA_DIR`）、离线服务桩、`DirectStorage` 桥接、纯 Rust Opus 音频解码与 `HostPolicy` DLL 白名单。
   - **SDL3 + DualSense 单通道集成**：以 `SDL3.dll` 作为主手柄输入后端，针对 DualSense / DualSense Edge（USB 与蓝牙），通过 SDL3 官方单通道 API（`SDL_SendGamepadEffect` 47 字节 `DS5EffectsState_t` + `SDL_SetGamepadLED`）下发自适应扳机与灯条，彻底避免 SDL3 与原生 HID 双开同一 USB 接口引发的设备掉线与内核蓝屏；同时支持 4 声道 WASAPI 线性马达触觉反馈（`channels 3 & 4`）、R2 载具阻尼与 PS5 震动曲线。
   - 支持 NVIDIA Streamline（DLSS SR / 2x FG / MFG）与 AMD FSR 3 插帧集成。
3. **D3D12.X 转换与显存一致性引擎（`victory-gpu`、`victory-simd`、`victory-formats`）**
   - **异步提交与着陆流水线**：`late` 模式提前提交命令列表，由独立 `victory-relay` 线程着陆、`lander` 线程异步重置命令列表与 allocator，默认飞行列表上限 `LATE_MOST=384`（支持 `VICTORY_LATE_MOST` 覆盖，范围 `64..=1024`）。
   - **硬件 DXR 1.1 光追 + 非光追 `ambient.rs` 回退**：默认开启硬件 DXR 光追与替换着色器（`shaders/replace/`）；当 `VICTORY_RT=0` 时自动启用 `ambient.rs`（`LightMixer` / `LightMixEmitters` / `Miss` / `Radiance` / `Air`）恢复室内与自发光屏幕照明。
4. **双语 720p 单文件启动器（`scripts/vividia_launcher.py`）**
   - 标准 720p（`1280x720`，最小 `1024x576`）中英双语桌面启动器，内置强制免责声明阅读确认、一键画质预设、1:1 点对点无边框切换、壁纸切换与日志查看，支持 PyInstaller 打包为独立 `VIvidia-Launcher.exe`。

---

## 二、近期关键优化与修复记录（2026-12-08 ~ 2026-12-09）

### 1. 提交准备与每 Draw 热路径优化（不降画质、不关光追）
- **`Host::submit` 准备阶段（`host.rs`、`texevents.rs`、`mips.rs`、`cardmem.rs`、`bufobj.rs`、`shadow.rs`）**：
  - `texevents::send_late` 升级为 4 线程工作池（`victory-textures-0..3`），拆分 `TakeStep::Read` 并行执行，合并 `QUEUE` 双锁；`mips.rs` 将 `CreatePlacedResource` 移至后台 `mips` 线程预创建；`mips_send` 消除 $O(N^2)$ 线性去重并批处理注册表更新。
  - `cardmem::look()` 对 DXGI `QueryVideoMemoryInfo` 增加 120 ms / 64 MiB 节流；`bufobj::Object` 增加 `OnceLock<Weak<Shadow>>` 缓存。
  - `small_list()` 将已归还的 allocator lease（触发 `allocator.Reset()`）与 `held` 引用移出 `SMALL_LISTS` 锁外释放；`COPY_LISTS` 预缓存 `ID3D12CommandList` / `ID3D12GraphicsCommandList7`（`CopyCmd`）消除每次 copy 提交的 COM `QueryInterface`；`ordered_copies` 快路径下放至 `n >= 2`。
  - `LATE_MOST` 从 `256` 提升至 `384`（可配），消除 10,000+ draws 场景下 `WHY_MOST` 导致的 `3.25–5.52 ms` GPU 空等尖峰。
  - 新增 `PREPARE_PHASES_US`（含 `small` 与 `cp` 子计时）与独立 `GPU_WAIT_US` 诊断日志（`preparing >= 8.5 ms` 或 `gpu >= 1.5 ms` 自动输出）。
- **每 Draw 绑定热路径（`draw.rs`、`shadow.rs`）**：
  - 新增 `Shadow::buffer_offset()`，消除 `draw.rs` 中 4 处高频 `GetGPUVirtualAddress()` COM 虚函数调用。
  - 新增 `Memo::find_ref()`，使 `view_bias`、`root_view`、`root_srv` 直接借用 `&Arc<Shadow>`，消除每帧数万次 `Arc` 原子增减。
  - `State::upload_view()` 不再冗余 `clone()` COM 接口；`State::bind` 常量 `user_data` 跳过 `made` 线性扫描；`State::stage_lists` 空 `bytes` 快路径；`State::input_buffers` 按置位 bit 遍历。

### 2. 实测性能提升（RTX 4090，1440p + DLSS Balanced + 2x FG + RT On）
| 场景负载 | 优化前（22:14） | 优化后（23:05） |
| :--- | :--- | :--- |
| **9,000–10,000 draws 城市重场景** | `26.2–28.8 fps`，`69%–76% GPU busy` | **`35.0–37.0 fps`**（2x FG = `70–74 fps`），**`93%–98% GPU busy`** |
| **11,955 draws 极限场景** | — | **`35.0 fps`**（2x FG = `70 fps`），`gpu = 0.0 ms` |
| **4,800–5,600 draws 常规场景** | `~35 fps` | **`41.0–47.8 fps`**（2x FG = `82–95 fps`），**`97%–99% GPU busy`** |
| **`MaxPrep` / `MaxGpuWait`** | `52.8 ms` → `11.8 ms` / `3.3–5.5 ms` | **`9.8 ms` / `0.4 ms`**（`GpuWaitBreakdowns = 0`） |

### 3. 功能与稳定性修复
- **DualSense 自适应扳机修复（`sdl.rs`、`playstation.rs`）**：修复 SDL3 启动后跳过 `playstation` 扫描导致自适应扳机停在 standby 的问题；采用 SDL3 单通道 `SDL_SendGamepadEffect` + `SDL_SetGamepadLED`，实测 8 分钟零断连、零蓝屏，自适应扳机与 4 声道触觉反馈均正常。
- **非光追室内/手机屏发光修复（`pipeline.rs`、`pipeline/make.rs`、`draw.rs`）**：恢复 `ambient.rs` 绑定，使 `VICTORY_RT=0` 下室内与自发光屏幕保持正常亮度。

---

## 三、验证清单

```powershell
cargo xtask policy
cargo test -p victory-gpu --lib -- --test-threads=1   # 439 passed, 0 failed
cargo test -p victory-hle --lib                        # 306 passed, 0 failed
cargo test -p victory --bin victory                    # 96 passed, 0 failed
cargo build --release -p victory
```

---

## 四、关联文档

- [README.md](README.md)：项目英文总览、构建与环境变量说明
- [docs/architecture.md](docs/architecture.md)：系统架构与提交/着陆流水线
- [docs/asset-policy.md](docs/asset-policy.md)：清洁室仓库资产策略
- [docs/dlss.md](docs/dlss.md)：NVIDIA Streamline / DLSS SR / FG 指南
- [docs/fork-ray-tracing.md](docs/fork-ray-tracing.md)：硬件 DXR 光追与 `ambient.rs` 回退设计
- [docs/lightmixer-emissive-fix.md](docs/lightmixer-emissive-fix.md)：非光追自发光与室内光照修复说明
- [docs/bug-journal.md](docs/bug-journal.md)：关键缺陷与根因日志
- [docs/findings.md](docs/findings.md)：RX 7900 XTX 与 RTX 4090 性能剖析记录
