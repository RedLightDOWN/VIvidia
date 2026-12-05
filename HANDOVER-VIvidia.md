# VIvidia 项目状态与技术说明（2026-12-05）

> **定位**：`VIvidia` 是一个面向 **Windows x86-64 / Direct3D 12 (SM 6.6+, NVIDIA RTX Wave32 优化)** 的清洁室（clean-room）Xbox Series (Scarlett) 用户态兼容运行时、D3D12.X 转换层与 RDNA2/GFX10-to-DXIL 着色器重编译器研究项目。  
> **合规说明**：本仓库不包含任何第三方可执行文件、专有游戏资源、密钥、SDK 二进制或提取的数据；受严格静态策略 `cargo xtask policy` 约束（见 [docs/asset-policy.md](docs/asset-policy.md)）。

---

## 一、核心架构与仓库结构

| 路径 | 职责说明 |
|---|---|
| `apps/victory` | CLI 前端（`inspect`、`census`、`translate`、`shaders`、`warm`、`preload`、`play`、`run`、`config`、`upscaler-check`、`replay`） |
| `crates/victory-pe` / `victory-loader` | 只读 PE32+ 解析、镜像加载、TLS 槽重定向、Zen 2 指令兼容与崩溃栈回溯 |
| `crates/victory-hle` | 控制台运行时服务 HLE（`xgameruntime`、虚拟存储路径映射到 `VICTORY_DATA_DIR`、离线化网络存根、Opus 音频、XInput 与可选 USB/蓝牙 HID 手柄、FidelityFX 上采样拦截接口） |
| `crates/victory-gpu` | D3D12.X 命令与离散显存一致性引擎（`write-watch`、软页表 `VICTORY_SOFT_VIEWS`、Class 2 `gpu_owned`、`GPU_UPLOAD` `heap_twin`、GPU 计算解码 `gpudetile`、`root_args`、UAV 池、`indirect` 宽派发、离线帧回放 `replay`） |
| `crates/victory-shader` | RDNA2/GFX10 -> SSA IR -> 结构化控制流 -> Wave64-to-Wave32 DXIL SM 6.6 代码生成 |
| `crates/victory-simd` | 运行期 CPU 特性分发与 AVX2 / 标量内存页差分对比内核 |
| `crates/victory-formats` / `victory-pipeline` / `victory-game` | 控制台纹理块布局转换、BCPack 解码、内容寻址磁盘缓存及通用 `SGD5` 容器读取 |
| `xtask` | 仓库静态策略校验（`.githooks/pre-commit`） |
| `tests/fixtures/hle-probe` | 自包含合成测试固件，用于不依赖任何外部商业文件的加载器与 HLE 测试 |

---

## 二、近期主线工程进度（截至 `28dfc5b`）

按实际提交记录梳理当前基线状态：

1. **基础一致性与着色器稳定性（`17303ca`, `ca92822`）**
   - `17303ca`：默认关闭 `VICTORY_NAN_GUARD`（解决阴影遮罩 `Inf` 值被钳位导致的阶梯状锯齿边界，并将该开关纳入着色器缓存键）。
   - `ca92822`：后台释放退役对象（`victory-bury`）、单层 R8 平面去重（`VICTORY_PLANE_SAME`）、`fast` 前置刷新分发及编码池解码调度。
2. **渲染正确性修复（`b67c405`, `cb0fb7c`, `89e9f54`）**
   - `b67c405` / `cb0fb7c`：在 `shadow.rs` 与 `shadow/par_refresh.rs` 增加 `64 KiB` 页级 `gpu_written_pages` 保护机制，防止 CPU 刷新覆盖已被 GPU 写入的动态表面与缓冲；在 `ambient.rs` / `draw.rs` 补充 `Role::LightMixer`（`CS_LightMixer_SampleIrradianceCache`）与 `Role::LightMixEmitters`（`LightMixOutputCS_Scene_Emitters` Pair A/B）屏幕辐射率自动曝光回退路径，解决关闭 BVH 光追时室内自发光屏幕过暗及角色表面斑块问题（详见 [docs/lightmixer-emissive-fix.md](docs/lightmixer-emissive-fix.md)）。
   - `89e9f54`：修复 `crates/victory-gpu/src/indirect.rs` 的 `wide_card` 判断，在 NVIDIA GPU（`0x10de`）与 AMD GPU（`0x1002`）上共同放开 `>65,535` X 组间接计算派发上限（消除 2560x1440 分辨率下屏幕底部/尾端 8x8 分块缺失问题）；`victory-gpu --lib` 验证 `493 passed, 0 failed, 36 ignored`。
3. **非光追 CPU 提交路径与显存优化（`0c14ae5`, `3a048d6`, `afcc82a`, `d8745a6`, `28dfc5b`）**
   - **`0c14ae5` (`VICTORY_GPU_RESIDENT`)**：实现实验性 Class 2 显存块驻留管理（`64 KiB` 粒度、`PAGE_NOACCESS` VEH 按需回读与熔断降级），默认关闭以便同二进制 A/B 对比。
   - **`3a048d6` & `afcc82a`（P0/P1 优化）**：合入 `VICTORY_ROOT_ARG_SKIP` 图形根参数去重、`VICTORY_ASK_FAST` 异步写监视重置、`TextureQueue::by_due` O(1) 到期索引、`VICTORY_UAV_POOL` 暂存缓冲池化、P 核亲和绑定、`victory-simd` AVX2 页对比、`VICTORY_GPU_DETILE` GPU 计算解块及 `VICTORY_LAZY_BACK` 延迟重晋升。
   - **`d8745a6` & `28dfc5b`（`VICTORY_HEAP_TWIN` + `VICTORY_CBV_ALIGN`）**：通过 `D3D12_HEAP_TYPE_GPU_UPLOAD` 映射镜像标题图形堆，在 `28dfc5b` 中将 `heap_twin::sync` 通过 `land::each_view` 并行化，并把 256 字节对齐的根 CBV 接入 `constants_at` 快速路径。
   - **Release 基准对比（`89e9f54` -> `28dfc5b`，75 秒 Series X 1440p 流式负载）**：提交准备耗时 `preparing` 从 `51.1 ms` 降至 `39.2 ms`，上传拷贝 `copies` 从 `23.4 ms / 115.1 MB` 降至 `18.7 ms / 104.4 MB`，吞吐从 `7.9 fps` 提升至 `8.8 fps`（`victory-gpu --lib` 与 workspace 测试全部通过）。

---

## 三、当前瓶颈与后续方向

- **主要瓶颈**：在密集流式场景下，帧时间依然由 CPU 提交线程与 PCIe 一致性开销主导——尤其是 `copying back` 同步回读、主机镜像页比对刷新与 `waiting for flights`。
- **光追状态**：基于计算着色的动态 BVH 构建与遍历（`VICTORY_BVH_BUILDER=1`）仍处于实验阶段且默认关闭；正常使用推荐保持默认的屏幕空间辐射率估算与辐射照度缓存回退路径（`VICTORY_AMBIENT`）。
- **验证与构建命令**：
  ```powershell
  cargo xtask policy
  cargo test -p victory-formats -p victory -p victory-shader --locked
  cargo test -p victory-gpu --lib --locked -- --test-threads=1
  cargo build --release --locked -p victory
  ```
- 运行外部用户自有可执行文件：
  ```powershell
  .\scripts\play-rtx.ps1 -Exe <外部目录\title.exe>
  ```
  或通过根目录 `victory.toml` 配置仓库外部的 `game_dir` / `cache_dir` / `data_dir`。
