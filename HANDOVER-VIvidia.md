# VIvidia 项目交接与技术路线文档

> **项目名称**：`VIvidia`（基于 `VIctory` / `VIctory-NVIDIA` / `foxhound` 洁净最新基线整理）  
> **当前仓库路径**：`D:\VIvidia`（已从 C 盘迁移至此）  
> **目标平台**：Windows + NVIDIA GeForce RTX 4090（Wave32 / SM 6.8）+ Intel Core i9-13900K + 64 GB RAM  
> **核心目标**：
> 1. 将目标游戏的所有可用着色器完整翻译并适配到本机 RTX 4090 显卡（Wave32）。  
> 2. 解决原版光追（`VICTORY_BVH_BUILDER=1`）下的动态 BVH 显存踩踏与性能瓶颈，冲击全场景稳定 30 FPS（单帧总耗时 <= 33.3 ms）。

---

## 一、项目目录与环境现状

### 1. 代码库结构（`D:\VIvidia`）
当前代码已完全同步至新版 `VIctory-NVIDIA-main (1).zip` 纯净基线（未保留此前实验性的手工着色器修改与 `VICTORY_BVH_STATIC` 测试代码，以便从干净基线重新验证并推进光追）：

| 目录/文件 | 作用 |
|---|---|
| `apps/victory` | 主命令行前端（`run`、`play`、`shaders`、`translate`、`warm`、`replay`、`census`、`inspect`、`upscaler-check`、`get-dlss`、`get-fsr`、`get-d3d12`、`get-mfg`） |
| `crates/victory-shader` | Xbox Series GCN/RDNA2 (Wave64) / DXIL / ACCC -> 宿主 DXIL 6.6+（Wave32/64）转译器 |
| `crates/victory-gpu` | D3D12.X 命令列表、内存镜像、纹理池、描述符堆、`ambient` 替代光照、Streamline DLSS/FSR 桥接 |
| `crates/victory-hle` | 主机运行时 HLE 模块（`gameinput/playstation.rs` 原生支持 PS5 DualSense/Edge & PS4 DualShock 4 有线+蓝牙及蓝牙震动、`dstorage`、`d3d12x`、`xgameruntime`） |
| `crates/victory-formats` | 主机纹理布局/反平铺（detiling）、BCPack、音频编码 |
| `crates/victory-core` / `victory-loader` / `victory-pe` / `victory-pipeline` / `victory-game` | 配置、资产安全策略（禁止游戏文件入仓）、PE 装载与重定位、缓存框架 |
| `docs/` | 技术文档：`architecture.md`、`fork-ray-tracing.md`、`findings.md`、`bug-journal.md`、`windows-memory.md`、`dlss.md`、`replay.md`、`asset-policy.md` |
| `Get-NVIDIA-DLSS.cmd` / `Get-AMD-FSR.cmd` | 一键下载 NVIDIA Streamline DLSS/帧生成 DLL 与 AMD FSR DLL |
| `scripts/play-foxhound.ps1` | 上游完整参考启动脚本 |

### 2. 外部游戏目录与启动脚本（`C:\GTA6`）
游戏主程序与外置启动器已整理至超短 ASCII 路径 `C:\GTA6\`（仍在 C 盘，未移至 D 盘），且 `$RepoDir` 均已指向 `D:\VIvidia`、`$GameDir` 指向 `C:\GTA6\Game`：
- 游戏目录：`C:\GTA6\Game\game_scarlett_master.exe`
- 日志与抓帧目录：`C:\GTA6\logs\`
- `C:\GTA6\Start-GTA6-DebugLog.ps1` / `C:\GTA6\Start-GTA6-DebugLog.cmd`：
  - 默认以 `release` + `series-s`（`1280x720`）+ `VICTORY_HOST_WAVE='32'` + 原版 `VICTORY_AMBIENT='0.8'` + 全套 `foxhound` / `skornuta` 内存纹理开关启动。
  - 传入 `-Build diag -Capture` 可输出完整日志与帧/OPS/世界抓包。
- `C:\GTA6\Start-GTA6-RT.ps1` / `C:\GTA6\Start-GTA6-RT.cmd`：
  - 独立光追测试脚本，默认开启 `VICTORY_BVH_BUILDER='1'`。

### 3. 本机实测硬件、编译与缓存状态
- **GPU**：NVIDIA GeForce RTX 4090（`24138 MiB` 独立显存，Wave32，驱动 `32.0.16.1714`，系统 D3D12 Shader Model `6.8`，主机视图堆 `1,000,000`）
- **CPU**：Intel Core i9-13900K（24 核 32 线程）
- **内存**：`63.7 GB`
- **Rust 工具链**：`rustc 1.98.1` / `cargo 1.98.1`
- **在 `D:\VIvidia` 已验证的构建与单测**：
  - `cargo test -p victory-shader --features host -- wave64_tests`：13 passed, 0 failed（285 filtered out）
  - `cargo test -p victory-shader --features host -- resource::`：38 passed, 0 failed（260 filtered out）
  - `cargo test -p victory-shader --features host -- filter3d`：2 passed, 0 failed（296 filtered out）
  - `cargo build --release`：`D:\VIvidia\target\release\victory.exe` 编译通过（42.49s）
  - `cargo build --profile diag --features diagnostics,victory-gpu/diagnostics`：`D:\VIvidia\target\diag\victory.exe` 编译通过（55.76s）
- **着色器预翻译缓存（`%LOCALAPPDATA%\VIctory\cache-pareto\shaders`）**：已使用 `VICTORY_HOST_WAVE=32`、`VICTORY_EARLY_DEPTH=1` 预翻译完成。
- **尚未拉取**：NVIDIA Streamline DLSS 运行库（`nvidia-sdk\Streamline\bin\x64\sl.interposer.dll` 当前未下载，需运行一次 `D:\VIvidia\Get-NVIDIA-DLSS.cmd`；RTX 4090 原生支持 DLSS 超分 + DLSS 帧生成）。
- **注意驱动 PSO 缓存路径绑定**：NVIDIA 驱动与 `victory warm` 均按 `.exe` 完整路径（`D:\VIvidia\target\<build>\victory.exe`）隔离管线缓存；迁移到 `D:\VIvidia` 后需跑一次带 `VICTORY_PIPELINE_BOOK=1` 的游玩记录管线，再执行 `victory.exe warm` 进行驱动层管线预热。

---

## 二、当前着色器翻译普查（RTX 4090 / Wave32）

在 `D:\VIvidia` 使用 `victory.exe shaders`（`VICTORY_HOST_WAVE=32`、`VICTORY_EARLY_DEPTH=1`）对完整游戏目录扫描的结果：
- **成功翻译并写入缓存**：**`25,760` 个着色器**（耗时 `73 s`）
- **尚未翻译通过**：**`225` 个**，精确分布为以下 3 类：

| 数量 | 错误信息 | 代码位置 | 典型 Hash 示例 | 说明 |
|---:|---|---|---|---|
| **198** | `a container without a vertex, pixel, compute or mesh program is not supported` | `crates/victory-shader/src/emit/mod.rs:495-503` | `4c5fc5c67358e92c` | 非 VS/PS/CS/MS 容器（需排查是否包含 GS/HS/DS 阶段，或空/元数据容器） |
| **22** | `no wave32 lowering for this wave64 program is not supported` | `crates/victory-shader/src/emit/mod.rs:793-798` | `407eca669212d400` | 游戏内含 Wave64 指令/掩码依赖的 Compute Shader，当前仍无合法 Wave32 降级路径（可用 `VICTORY_WAVE_WHY=1` 排查） |
| **5** | `a descriptor read only as data is not supported` | `crates/victory-shader/src/emit/lower.rs:7295` | `002e93a6cc2aa355`（`0x1d70`）<br>`0e64f14fae060d04`（`0x1e18`）<br>`dbdbf36298727135`（`0x1e48`）<br>`96ccb14ef981fd85`（`0x1e70`）<br>`07c93bfb77fecebb`（`0x2070`） | **即 `docs/fork-ray-tracing.md` 记录的 5 个阴影遮罩（shadow-mask）光追 trace 程序**：通过运行时计算索引从描述符堆读取加速结构地址（可用 `VICTORY_DESC_WHY=1` 排查） |

---

## 三、已知问题汇总

### 1. 原版光追问题（`VICTORY_BVH_BUILDER=1`）
详见 `docs/fork-ray-tracing.md` 与此前实测：
- **动态 BVH 显存踩踏（画面破坏根因）**：
  - 游戏每帧调用单线程 BVH builder 程序（`asks_size`）把动态结构压缩后的大小写入小缓冲，1~2 帧后在 CPU 直接读取并分配显存、再调用 `CopyForBVHUpdate` 拷贝。
  - 转译层异步提交队列存在最多 2 帧延迟，导致游戏读到上一结构的过期尺寸，`CopyForBVHUpdate` 越界写坏相邻 BVH 结构（上游实测 `48 / 275` 个动态结构完整）。
  - 强行开启 `VICTORY_BVH_SIZES_WAIT=1` 会令每帧额外增加约 `20 ms` 等待，且仍未能根治过期读。
- **光追性能墙**：
  - 主机游戏不使用 DXR，而是 Compute Shader 遍历原生 64/128 字节节点 + 硬件指令 `image_bvh64_intersect_ray` / `image_bvh_intersect_ray`，转译层用 DXIL 软件数学模拟该指令。
  - 在 RX 7900 XTX（1440p）上开启 `VICTORY_BVH_BUILDER=1` 会增加约 **`40 ms/帧`** GPU 开销（其中 `CopyForBVHUpdate` 13.3 ms、trace passes 24 ms）。

### 2. CPU 提交准备线程瓶颈（`queue::behind`）
- 上游在 i9-12900K 上测得 `victory_gpu::queue::behind` 单帧准备提交耗时达 `40~48 ms`（我们在未开启堆快速同步开关的 `diag` 调试日志中也观测到 `~40.8 ms/帧`）。
- 要在**所有场景**稳住 **30 FPS（<= 33.3 ms/帧）**，除了 GPU 耗时，还必须把 CPU 端 `queue::behind` 稳定压进 `33 ms` 以内（越低越好）。

### 3. 待在纯净新版基线重测的画面历史现象
此前 11/27 截图中曾观察到以下现象，但因当时 `Start-GTA6-DebugLog.ps1` 缺少纹理池/快速堆开关且合入了自定义调整，需用当前纯净 `VIvidia` 基线确认是否仍复现：
- `frame-1393` **过场手机黑屏**：`frame-1393-ops.txt` 显示 `512x1024 f29`（`0x2474d656160`）渲染目标在帧末有 28 次绘制，但手机屏幕呈现黑色。若新版纯净基线仍黑屏，优先排查 `VICTORY_EARLY_DEPTH=1` 与 `VICTORY_SOFT_VIEWS=copies`。
- `frame-2353` / `frame-2873` **个别 NPC 皮肤花屏**：此前运行时未开 `VICTORY_TEXTURE_POOL='1'`、`VICTORY_PRELUDE_UPLOADS='1'`、`VICTORY_SHOW_NEW_LATER='1'`、`VICTORY_TABLED_REREAD='1'` 及新版 `skornuta` 开关，需确认补齐开关后是否消失。
- `frame-1319` **过场人物面部透明**：确认是由 `90 DROPPED being made` 管线未预热导致，需使用 `VICTORY_PIPELINE_BOOK=1` + `victory.exe warm` 解决。
- 咖啡厅室内光线（`frame-1649`）：已实机验证主机原版即昏暗，已恢复原版 `VICTORY_AMBIENT='0.8'`，**不再人工提亮**。

---

## 四、下一阶段技术路线（全着色器翻译 + 原版光追稳 30 FPS）

### 阶段 A：实现 RTX 4090 全着色器翻译（清理剩余 225 项）
1. **拉取 DLSS 与建全管线预热**：
   - 运行 `D:\VIvidia\Get-NVIDIA-DLSS.cmd` 安装 Streamline SDK，开启 RTX 4090 的 DLSS 超分与 2x 帧生成。
   - 在 `D:\VIvidia` 下设置 `VICTORY_HOST_WAVE=32` 跑一轮开场（含 `VICTORY_PIPELINE_BOOK=1`），随后运行 `victory.exe warm` 为新路径编译驱动缓存。
2. **排查并清零 22 个 Wave64 -> Wave32 失败**：
   - 用 `victory.exe translate` 配合 `VICTORY_WAVE_WHY=1` 打印所有 22 个失败 hash 的卡点（是 `MAX_MEET` 预算、`widen()` 屏障、还是跨 lane 掩码依赖）。
   - 注意经验教训：**严禁无验证强行放宽 `VICTORY_WAVE_WIDE`**（上游和本机实测均会导致粒子/体积光着色器引发 GPU 挂起 `0x887A0006`）；每个修复必须在 `crates/victory-shader` 编写对应单元测试并通过。
3. **打通 5 个光追 Shadow-Mask Shader（`"a descriptor read only as data"`）**：
   - 使用 `VICTORY_DESC_WHY=1` 检查 `002e93a6cc2aa355` 等 5 个着色器在 `crates/victory-shader/src/emit/lower.rs:7295` 的具体描述符加载方式。
   - 在宿主描述符堆旁维护一张「slot -> 加速结构 40-bit 标题地址」映射表并在 shader lowering 阶段查表解析，使 64/64 个光追 trace 程序全部编译通过。
4. **分类核实 198 个非 VS/PS/CS/MS 容器**：
   - 检查它们具体属于哪些 `HwStage`（例如 Hull/Domain/Geometry 或非运行辅助块），确认游戏中是否真实调度；若属运行时必需阶段再补齐对应支持。

### 阶段 B：攻克原版光追与全场景 30 FPS 门槛（总耗时 <= 33.3 ms）
1. **建立 RTX 4090 + i9-13900K 光追诊断基线**：
   - 用 `diag` + `VICTORY_BVH_BUILDER=1` + `VICTORY_BVH_TRACE=1` + `VICTORY_BVH_FENCES=0` 实测当前 RTX 4090 在重负载室外街道、室内房间、过场切换下的 `queue::behind`（CPU 墙）与各光追 pass 耗时（GPU 墙）。
2. **根治动态 BVH 压缩尺寸竞态（不拖垮帧率的前提下修好画面）**：
   - 方向一：**微粒度局部同步**——把写 compacted size 的 builder dispatch 与其余几万条图形/计算命令解耦，针对小缓冲地址记录轻量级 fence 值，仅当游戏读取对应地址且未完成时按单次 fence 精确等待，取代整批队列 `VICTORY_BVH_SIZES_WAIT=1`。
   - 方向二：**主机侧动态尺寸/实例保护**——基于 `CopyForBVHUpdate` 目标分配边界与 BVH Header 校验，隔离异常/过期的动态实例拷贝，确保不踩踏静态世界与有效邻居 BVH。
3. **压低 CPU 墙（目标：i9-13900K 下 `queue::behind` <= 25 ms）**：
   - 分析 `findings.md` 中指出的瓶颈分布：列表刷新、写监视（write watch）、主机拷贝哈希、描述符记录镜像。
   - 推进双线程 submission 流水线化与冗余无写入页/空描述符遍历裁剪，确保在街区高速移动与复杂过场（60k+ list calls）下 CPU 不成为 30 FPS 的瓶颈。
4. **压低 GPU 墙（目标：RTX 4090 光追态 <= 28 ms）**：
   - 先验证 **Series S（720p 内部分辨率）或 1080p + DLSS 超分 + DLSS 帧生成** + `VICTORY_BVH_FENCES=0` 下 RTX 4090 的实际光线追踪开销。
   - 若部分复杂场景中 DXIL 软件模拟 BVH 遍历仍超 30 ms，可评估两级优化：优化 `bvh.rs` 发射的 DXIL slab/求交代码指令密度与波内寄存器占用；长期则评估将高频静态/TLAS 求交路径桥接至 D3D12 DXR 硬件 RT Core。

---

## 五、2026-11-29 CPU 提交线程优化实测（原生渲染、Series S）

### 1. 当前成绩（release，无 DLSS / FrameGen）

| 场景 draws/frame | 中位帧 | FPS | preparing | copying back |
| ---: | ---: | ---: | ---: | ---: |
| 1,507（轻） | 32.6 ms | 30.7 | 27.6 ms | 8.9 ms |
| 3,133（重街道） | 38.1 ms | 26.2 | 30.4 ms | 13.5 ms |
| 3,230（重街道） | 39.8 ms | 25.2 | 30.3 ms | 13.4 ms |
| 4,187（采样最重） | 42.1 ms | 23.7 | 30.1 ms | 12.5 ms |

**结论：轻场景已过 30 FPS，重场景仍差约 5–9 ms，尚未达到“全程稳 30”。** 不以降低分辨率、DLSS、FrameGen 或已知会闪烁的开关换数字。

### 2. 重场景 preparing 的实测拆分（3,133 draws）

- 刷新 host copies：**9.5 ms**（8,915 次 refresh 合并成 48 次 flush，8,325 次已知无需拷贝；583 个并行，215 个单副本 2.4 ms）。
- 卡内副本 `card_before`：**6.4 ms**，其中收集脏区间 0.6、声明/取数 2.7、录同步命令 1.9、比较规划 0.2、比较命令 0.7。
- 写监视 `ask_once`：**4.3 ms**。
- 卡上步骤规划（`VICTORY_CARD_STEPS=2`，约 4,000 fills）：**3.2 ms**。
- 把 title 字节放到 flight 写之下：**2.7 ms**。
- 发送列表：1.9 ms。
- 回拷线程（relay）：约 13 ms，其中 landing 合并 3.9 ms、等卡约 9–16 ms；与 preparing 重叠，但仍有尾巴。

### 3. 本轮保留的改动

1. **Neptune 工作线程绑 P-core + 助手优先级**：`crates/victory-gpu/src/turbo.rs` 的 worker 现在调用 `keep_helper_on_fast_cores` 和 `Priority::keep`。可比窗口内刷新 10.8 → 9.4 ms。
2. **`VICTORY_JOIN_PARTS=16`**：小幅降低每帧固定开销；`Start-GTA6-DebugLog.ps1` 与 `measure.ps1` 已统一为 16。
3. **地址键快速查找**：`card_before` 的 declared/whole/dirty 判定和 relay 回拷按 copy 合并改用 `FastSet`/`FastMap`，去掉嵌套 `Arc::ptr_eq`。
4. **分层计时**：帧线新增 `copies in the card's memory`、`refreshes in front of the steps` 等拆分，下一轮无需 profiler 即可定位。

### 4. 已实测否决（不要重开）

- **延迟 `shadow.writing` 快照做合批**：即使只合并不重叠副本，仍会改变跨副本别名的刷新/快照顺序；第一次实现直接把重场景打到 8–12 FPS，已完整回退。快照必须紧跟该副本的 refresh。
- `VICTORY_TURBO_THREADS=10`：与标题线程抢核，preparing 105 ms。
- `VICTORY_LAND_THREADS=8`：landing 合并 3.9 → 5.8 ms。
- `VICTORY_ASK_EARLY=2`：ask 仍 4.2 ms，无收益。
- `VICTORY_AHEAD_GAP_MB=32`：ask 4.1 → 5.7 ms。
- `VICTORY_CARD_STEPS=1`：规划省 2.4 ms，但多出 8.8 ms 等 flight，净亏。

### 5. 下一步（按收益排序）

1. **刷新 9.5 ms**：只对真正需要读取的页做 `ReadProcessMemory`；当前 583 个 span 并行后仍受内核调用与页表遍历限制。若要再降，需要在不破坏 write-watch/journal 语义的前提下把单副本大 span 的页级拷贝并行化。
2. **`card_before` 6.4 ms**：2.7 ms 的 `send::take` 与 1.9 ms 的 204 个 hash pass 是主要部分；可研究把 `send::take` 的内存搬运与同步命令录制重叠，或减少 hash pass 数。
3. **relay 尾巴**：合并 3.9 ms，且 relay 线程等卡可达 9–16 ms；需要减少每帧 26 个 submission 的固定等待，而不是继续加线程。
4. 任何改动都必须用实机肉眼确认；`VICTORY_CAPTURE_WORLD` 只抓偶数帧，不能发现隔帧黑屏。

---

## 六、2026-11-29 从 Leonida Continued（mandy-main）合入非光追优化

参考仓库：`C:\Users\BlueDarkUP\.gemini\antigravity\brain\c5a47847-68aa-4cc5-94ce-f335ed70ef7c\scratch\mandy\mandy-main\d3d12`。只取非光追、可独立验证的部分；没有导入 `bvh.rs`、`LEONIDA_BVH_BUILDER` 或 BVH arena 代码，也没有启用 DLSS/FrameGen。

### 已合入并编译/测试

1. **Step 1（xmem）**：`VICTORY_SECTION_MB=16`，section 按 16 MiB 分块；`victory-hle --lib xmem` 22 passed。
2. **Step 2（host 路径）**：
   - `rootcache.rs` + `VICTORY_STATE_CACHE` 接入 `draw.rs`；
   - `VICTORY_ALIAS_DIRECT=1`（R32_UINT/R32_SINT -> R9G9B9E5 直接 CopyTextureRegion）；
   - `VICTORY_PLACED_TITLE=1`；
   - `VICTORY_INDIRECT_BATCH=3|4`（stores_declared / stores_bound / Spans）；
   - `victory-gpu --lib` 463 passed。
3. **Step 3（画面稳定性）**：
   - `VICTORY_STATIC_SAMPLERS_LINEAR`（仅 `PS_Composite`）；
   - ambient 的 NaN/Inf 清理、`Role::Reflect` / `Role::Alpha`，以及 `VICTORY_REFLECT_MOST=0.5`、`VICTORY_AMBIENT_ALPHA=4`；
   - `OMSetSampleMaskX`（slot 142）+ 采样掩码像素着色器；
   - 修复 `ambient.rs` 中 `guard_reflect` 的 `unused` -> `once`（Set cbuffer 第 12 个字段）。
4. **Step 4（Wave32 编译优化，部分）**：
   - `bitcode/opt.rs` 的 `GUARDS`（128）和 `CHAINS`（256）清理 pass，默认集合 447，`VICTORY_SHADER_OPT=511` 可开全部；
   - `lds_init`：单线程累加器初始化提升到组屏障前；
   - `lds_flags`：只举起 LDS flag 的 lane-branch 区域；
   - `lds_exact`：单线程 LDS 区域、读写范围不相交的区域；
   - 以上 LDS 开关均进入 shader cache key：`VICTORY_LDS_INIT_HOIST`、`VICTORY_LDS_FLAGS`、`VICTORY_LDS_EXACT`。

### 明确未合入

- `paired.rs`（paired lane form）：需要修改 lowering 的 2,000+ 行，且会与 VIvidia 自有的 `water_tile_slots`、`round_even`、`nan_guard` 交织；不能整文件替换。需单独移植并实机验证。
- `halves.rs`、`port_descriptors.rs`、`port_cbv.rs`、`BARRIER_MERGE`、`COPYBACK_ELIDE`：依赖 Leonida 的 emitter / 同步 API，或会改变同步/回拷语义；本轮不冒险合入。

### 配置与验证状态

- `C:\GTA6\Start-GTA6-DebugLog.ps1` 与 `C:\GTA6\work\measure.ps1` 已加入：`VICTORY_ALIAS_DIRECT=1`、`VICTORY_PLACED_TITLE=1`、`VICTORY_STATE_CACHE=1`、`VICTORY_INDIRECT_BATCH=4`、`VICTORY_REFLECT_MOST=0.5`、`VICTORY_AMBIENT_ALPHA=4`、`VICTORY_STATIC_SAMPLERS_LINEAR=PS_Composite`、`VICTORY_LDS_INIT_HOIST=1`、`VICTORY_LDS_FLAGS=1`、`VICTORY_LDS_EXACT=1`，并把 `VICTORY_JOIN_PARTS` 对齐为 16。
- `cargo build --release -p victory` 通过；`victory-gpu --lib` 463 passed；`cargo xtask policy` 306 files ok。
- **未运行游戏测帧**：按要求留给用户先检查代码、再自行运行 170s 静音测帧并确认画面。
