# LightMixer 室内自发光自动曝光修复与 64 KiB 页写保护分析（`cb0fb7c`）

## 背景与问题现象

在以默认非光追路径（`VICTORY_BVH_BUILDER` 关闭，`VICTORY_AMBIENT=0.8`）运行室内多光源测试负载时，观察到两类渲染缺陷：

1. **室内自发光屏幕/面板过暗**：部分带自动亮度曲线（auto-brightness curve）的自发光材质表面未能正常照亮，在昏暗室内环境下亮度低于玻璃暗反射。
2. **动态角色/载具表面出现暗色斑块或陈旧纹理覆盖**：角色皮肤与动态涂装区域在 GPU 写入后被后续 CPU 影子页刷新误覆盖。

---

## 问题 1 根因分析：LightMixer 辐射照度缓存分支与曝光比率失真

通过诊断构建对比帧级渲染目标与着色器绑定，确认自发光材质渲染链路如下：

```text
自发光像素着色 (如 DeferredTextured_*_Wrapped)
  <- 采样自动曝光亮度表 tbl2080[6]
  <- 由 LightMixOutputCS_Scene_Emitters 写入 (StructuredBuffer 输出槽)
  <- 依赖 CS_LightMixer_SampleIrradianceCache 生成的 56 字节 L2 球谐记录
```

1. `CS_LightMixer_SampleIrradianceCache` 正常情况下从光线追踪 BVH / 3D IrradianceCache 采样房间环境光照。当 BVH 关闭时，室内辐射照度缓存未填充（仅剩 0 lux）。
2. **`LightMixOutputCS_Scene_Emitters` 存在直采分支**：当传入记录 `sample_idx == -1` 时，着色器会跳过 `CS_LightMixer_SampleIrradianceCache` 结果，直接对 3D IrradianceCache 执行 8-tap 插值；由于 3D 缓存未构建，读取结果恒为 `0.0`，导致自发光自动亮度系数被钳位至暗室下限（约 `0.55 nits`），与正常室内光环境下的目标亮度（约 `220-260 nits`）相差超过十倍。

### 修复方案（无着色器启发式篡改，纯主机侧回退数据供给）

在 `crates/victory-gpu/src/ambient.rs` 与 `crates/victory-gpu/src/draw.rs` 增加两个干净角色处理：

- **`Role::LightMixer`（`CS_LightMixer_SampleIrradianceCache` 后置回退）**：在 BVH 关闭时，依据当前室内可见表面平均辐射率（来自 `CS_CacheScreenSpaceRadiance` 统计单元）及实测曝光比（`pre_exp / ic_pre_exp`）生成等效的 56 字节 L2 球谐照度记录，写入对应绑定输出缓冲（`table1 + 96 bytes`）。
- **`Role::LightMixEmitters`（`LightMixOutputCS_Scene_Emitters` Pair A/B 后置评估）**：按绑定描述符表（Pair A 与 Pair B 输出槽）及实时曝光参数计算室内自发光表面的自动曝光曲线输出，替代空 `sample_idx == -1` 路径的暗室下限值，恢复室内面板与环境光照一致的物理亮度范围。

---

## 问题 2 根因分析：64 KiB 粒度的 GPU 写入页被 CPU 刷新误覆盖

在部分动态蒙皮与涂装表面生成过程中，GPU 计算/渲染着色器仅更新缓冲中的特定子区域，但主机侧 `Shadow::update` / `par_refresh` 仍会因相邻 CPU 写入而在整页或区块刷新时将陈旧宿主镜像拷贝覆盖回显存。

### 修复方案（`shadow.rs` 与 `shadow/par_refresh.rs`）

- 引入 `64 KiB` 页级 `gpu_written_pages` 标记位，在着色器声明 UAV 写入时精确追踪受影响页并在 CPU 刷新阶段跳过已由 GPU 权威写入且未发生独立 CPU 改写的新页；
- 修复效果已在 `b67c405` 与 `cb0fb7c` 合并验证，消除动态表面斑块与色差。

---

## 回归验证（`cb0fb7c` 提交测试记录）

- **`victory-gpu --lib` 单元测试**：`471 passed, 0 failed`（含单线程设备套件与 `ambient` / `shadow` 页保护回归测试）。
- **`cargo xtask policy`**：静态资产策略检查全部通过（`306 files ok`）。
- **诊断构建与 Release 基准验证**：清洁环境下测试流式渲染序列日志 `0 ERROR`，室内自发光面板亮度、人物面部与动态涂装区域均恢复正常；45 秒 Release 实测稳态帧率 `min=15.9 / med=23.0 / mean=22.0 / max=26.2 FPS`。
