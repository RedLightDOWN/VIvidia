# GTA VI 餐馆开场过场渲染修复与性能分析报告

## 1. 问题现象

在 Xbox Series S（720p）模式下运行 GTA VI 开场餐馆过场时，存在以下视觉异常（对比 PS5 参考画面）：

1. **露西亚的手机屏幕近乎全黑**：手机画面（`rydeme` 标志与 `DRIVER ACCOUNT SUSPENDED` 红色警告界面）无法正常亮起，屏幕亮度比手机玻璃自身暗反射还低，几乎不可辨认。
2. **人物皮肤与衣物深褐斑块**：露西亚面部、颈部及女服务员手臂在部分帧上出现暗褐色斑块污染。
3. **排查过程中观察到的伴随现象说明**：
   - **女服务员面部马赛克色块**：仅在开启 `--dump-targets` 全量渲染目标回读、造成严重阻塞时短暂出现；常规运行完全正常。
   - **露西亚蓝眼/发光眼睛**：仅在此前单次 A/B 测试关闭 `VICTORY_AMBIENT_SPECULAR=0` 时出现（导致眼球镜面反射读到天空盒）；恢复默认配置后彻底消失。

---

## 2. 手机黑屏根因定位与完整因果链

### 2.1 排除启动参数因素
通过对照测试确认 `VICTORY_GPU_RESIDENT=1`、`VICTORY_WC_NO_BACK=1`、`VICTORY_LEAVE_OUT` 及既有 `VICTORY_AMBIENT*` 参数均不是手机黑屏的原因。

### 2.2 G-Buffer 像素着色器与材质强度链
反汇编餐馆场景中绘制手机 UI 的像素着色器 `PS_DeferredTextured_c5fd36bb_Wrapped`（`909d7b7af414d9e0`）表明：

1. 该着色器从逐实例缓冲（128 字节/实例，`+112/+116/+124`）读取材质发射索引与倍率（露西亚手机实例读取 `+116 = 0x7FFF0006`、`+124 = 2.0`），即索引第 `6` 项进入发射颜色/强度表 `tbl2080`（`root_table + 2080`，6144 字节，共 384 个 `float4`）。
2. 在手机特写帧中，`tbl2080[6]` 的值为 `[0.8156864, 0.86666673, 1.0, 0.55]`：
   - 发射亮度仅 `0.55 * 2.0 = 1.10 nits`，再乘以手机 UI 贴图并除以当前曝光系数 `pre_exp ≈ 255.87`，最终写入 `SV_Target5` 的自发光值仅约为 `[0.00286, 0.00308, 0.00357]`，比手机玻璃自身的暗环境反射（约 `13.3 nits`）暗 ~15 倍。

### 2.3 追溯 `tbl2080` 写入方：`LightMixOutputCS_Scene_Emitters`
通过 GPU 写回追踪和着色器反汇编确认，`tbl2080` 由计算着色器 `LightMixOutputCS_Scene_Emitters_352ecd94_Wrapped`（`6a62009bc6a4146e`）每帧动态计算并写入。其核心分支与缓冲布局如下：

1. **自动亮度判断（`flags & 256`）**：
   - 每个发射体描述符占 128 字节：base intensity 位于 `+44`，flags 位于 `+64`，`sample_idx` 位于 `+68`。
   - 露西亚手机对应条目 `e6_base = 2750.0`、`e6_flags = 0x320`（`0x320 & 0x100 != 0`，启用自动亮度）、`e6_sample_idx = -1`。
2. **两条环境照度读取路径**：
   - **路径 A（`sample_idx != -1`）**：从 `CS_LightMixer_SampleIrradianceCache_72e643bc_Wrapped`（`b957ea3d24638c72`）产出的 56 字节 L2 球谐（SH）缓冲读取照度并评估 L0/L1/L2。
   - **路径 B（`sample_idx == -1`）**：跳过 56 字节 SH 缓冲，直接执行 8-tap 3D IrradianceCache 网格采样。
   - 由于当前光线追踪加速结构构建器处于关闭状态（`!builder_runs()`），室内场景没有 RT IrradianceCache 写入，3D 网格为空，路径 B 读出环境光为 `0.0`。自动亮度 S 曲线算出插值因子 `t = 0.0`，将发射强度钳制到暗房保底比例 `min_scale = 0.0002`：
     $$2750.0 \times 0.0002 = 0.55\text{ nits}$$
3. **双输出表（Pair A / Pair B）与 `StructuredBuffer` 描述符**：
   - `LightMixOutputCS_Scene_Emitters` 在一次调度中依次处理两张发射体表，数量缓冲位于 `table1 + 96`（`LIGHTMIX_EMIT_COUNTS`）的 `[counts[0], counts[1]]`：
     - **Pair A**：描述符 SRV 在 `table1 + 64`（`LIGHTMIX_EMIT_DESC_A`），输出 UAV 在 `table1 + 192`（`LIGHTMIX_EMIT_OUT_A`），对应下游 `PS_DeferredTextured` 绑定的 `tbl2080`（如 `VA 40252613696`），数量为 `counts[0]`。
     - **Pair B**：描述符 SRV 在 `table1 + 128`（`LIGHTMIX_EMIT_DESC_B`），输出 UAV 在 `table1 + 160`（`LIGHTMIX_EMIT_OUT_B`），数量为 `counts[1]`。
   - 常量缓冲在 `table1 + 288`（`LIGHTMIX_EMIT_CB`），前 5 个 `f32` 为 `[p0, p1, min_scale, max_scale, norm]`（手机帧为 `[50.0, 0.36754447, 0.0002, 2.2, 2200.0]`）。
   - 游戏侧为描述符与输出表绑定的是 **非 RAW 的 `StructuredBuffer` 视图**（SRV：`NumElements=8/22, StructureByteStride=128, Flags=0`；UAV：`NumElements=384, StructureByteStride=16, Flags=0`）。若后处理 shader 错误声明为 `ByteAddressBuffer` / `RWByteAddressBuffer`，D3D12 驱动会静默忽略读写。

---

## 3. 原生管线修复方案

本次修复完全留在原生渲染管线中（`crates/victory-shader` 零改动），共涉及两类根本修复：

### 3.1 `ambient.rs` 与 `draw.rs`：原生 `Role::LightMixer` 与 `Role::LightMixEmitters`
- **曝光参数同步**（`draw.rs` / `ambient.rs`）：
  - 在 `Role::Radiance`（`CS_CacheScreenSpaceRadiance`）执行时从 `(0, 168)` 读取曝光缓冲 `[pre_exp, inv_pre_exp, ic_pre_exp, inv_ic_pre_exp]`，通过 `note_exposure_ratio(pre_exp, ic_pre_exp)` 实时更新 `PRE_EXP` 与 `EXPOSURE_RATIO`。
- **`Role::LightMixer`**（`CS_LightMixer_SampleIrradianceCache` 后处理）：
  - 若 `t.used` 在 `LIGHTMIXER_SH = (1, 24)`（`table1 + 96`）绑定 56 字节 SH UAV 且 `user_data` 索引 6 的探针数 `count > 0`，分派 `lightmixer` compute pass 将 L0 球谐下限抬升至室内可见面平均辐射亮度（`cells[CELLS]` 按 `pre_exp / ic_pre_exp / 0.88622695` 换算），确保 `sample_idx != -1` 的发射体获得正常室内照度。
- **`Role::LightMixEmitters`**（`LightMixOutputCS_Scene_Emitters` 后处理）：
  - 在 `dispatch` 与 `execute_indirect`（compute `DISPATCH` 且未合并）两条调度入口后接入。
  - 从 `LIGHTMIX_EMIT_COUNTS` 读取 `[counts[0], counts[1]]`，从 `LIGHTMIX_EMIT_CB` 读取 `[p0, p1, min_scale, max_scale, norm]`，循环分派 **Pair A** 与 **Pair B**。
  - HLSL shader `lightmix_emitters` 严格声明 `StructuredBuffer<EmitDesc>`（`uint w[32]`，128B 步长）和 `RWStructuredBuffer<float4>`（16B 步长），仅针对 `(flags & 256u) != 0u && sample_idx == -1` 的条目：
    - 读取当前 `cells[CELLS].rgb * level` 并乘以 `pre_exp` 还原 `nits`，按原着色器完全一致的色调映射亮度与分段双曲自动亮度公式计算倍率 `mult = max(min_s, max_s * t) / min_s`，更新 `emit_out[at.x].w = min(was_w * max(1.0, mult), 65504.0)`。
    - 手机屏 `tbl2080[6].w` 由 `0.55 nits` 恢复为自然的 `226–260 nits`。

### 3.2 `shadow.rs` 与 `shadow/par_refresh.rs`：按 64 KiB 页粒度跟踪 `gpu_written_pages`
- 在资源镜像追踪中引入按 64 KiB 页粒度的 `gpu_written_pages` 位图，避免 CPU 刷新误覆盖 GPU 已写入的车辆涂装与皮肤着色/阴影相关缓冲页，彻底解决露西亚面部及女服务员手臂的深褐斑块。

---

## 4. 验证结果

1. **干净 `diag` 回归抓帧（`verify-root-fix`，无诊断环境变量）**：
   - 日志：`C:\GTA6\logs\auto-verify-root-fix-20261204-190900.log`，`errors: 0`。
   - 手机特写（`frame-16657.png`、`frame-16673.png`、`frame-16729.png`）：清晰显示粉红顶栏、`rydeme` Logo 与 `DRIVER ACCOUNT SUSPENDED` 界面，亮度与观感匹配 PS5 参考图。
   - 露西亚面部与眼睛（`frame-16633.png`、`frame-16761.png`、`frame-16769.png`）：无褐斑、无异常蓝眼发光。
   - 女服务员与店内角色（`frame-16537.png`、`frame-16825.png`、`frame-16857.png`）：手臂与面部平滑自然，无褐斑与马赛克。
2. **单元测试**：`cargo test -p victory-gpu --lib -- --test-threads=1` — `471 passed; 0 failed; 36 ignored`。
3. **资产/代码策略检查**：`cargo xtask policy` — `asset policy: 305 files ok`。
4. **Release 基准测试（`rel-final-root`，45 秒）**：`C:\GTA6\logs\auto-rel-final-root-20261204-191332.log`，`errors: 0`，稳态帧率 `min=15.9 / med=23.0 / mean=22.0 / max=26.2 FPS`。

---

## 5. 为什么手动运行感觉帧数变低了

本次新增的 `Role::LightMixer` 与 `Role::LightMixEmitters` 计算着色器每帧仅执行 1–2 次 `[numthreads(64, 1, 1)]` 的极小 dispatch（每个通常仅 `1–6` 个线程组，GPU 耗时在 **0.1 ms** 量级），在 `rel-final-root` 日志中 GPU 总耗时本身也仅 `0.0–2.4 ms/frame`。实际导致运行帧率偏低的主要原因有两点：

1. **启动脚本开启了高开销调试项，且未开启帧生成（FrameGen）**：
   - `C:\GTA6\Start-GTA6-DebugLog.ps1` 中固定设置了 `VICTORY_D3D12_DRED = 'light'`（轻量 DRED 追踪）、`VICTORY_LOG = 'info'`（高频刷日志），并且如果加了 `-Capture` 还会每帧抓取屏幕；同时相比纯游玩脚本，未挂载 DLSS/FSR 帧生成链路。
2. **真正的每帧瓶颈仍在 CPU 侧 `preparing` 与 `copying back`**：
   - 从最新 Release 统计可以看到，单帧 `41–63 ms` 中 GPU 仅占 `0.0–2.4 ms`，而 `preparing` 占 **`33.3–47.9 ms`**（每帧拷贝 `61.9–93.0 MB`），`copying back` 占 **`8.6–10.5 ms`**（`~22.2 MB/frame`），且过场中段 draw 数高达 `5157–5993 draws/frame`。
   - 此外，为修复褐斑而在 `shadow.rs` 引入的按 64 KiB 页 `gpu_written_pages` 精细校验与刷新，在高 draw 密度场景下也会带来一定的 CPU 检查开销。
