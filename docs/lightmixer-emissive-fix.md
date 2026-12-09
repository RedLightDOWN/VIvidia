# 非光追模式 LightMixer 自发光与室内光照修复说明

## 问题背景

当关闭硬件光追（`VICTORY_RT=0`）运行时，依赖光线追踪间接光与发射体采样的混合着色器（如 `CS_LightMixer_SampleIrradianceCache`、`LightMixOutputCS_Scene_Emitters`）会因为缺少有效辐射度输入而出现两类典型画面异常：

1. **室内与自发光界面发黑**：手机屏幕、仪表盘、室内灯具等自发光表面在曝光/光照混合后亮度过低或完全不亮。
2. **间接光缺失**：室内阴影区域缺乏基础环境漫反射填充。

## 修复方案（`ambient.rs` + `pipeline.rs` + `draw.rs`）

1. **恢复并完整接线 `ambient.rs` 角色分派**：
   - 在 `pipeline.rs` 与 `pipeline/make.rs` 中识别并标记 `Role::LightMixer`、`Role::LightMixEmitters`、`Role::Miss`、`Role::Radiance`、`Role::Air`。
   - 仅当 `VICTORY_RT=0` 时在 `draw.rs` 中激活对应的屏幕空间辐射度与自发光补充路径，在 `VICTORY_RT=1`（默认硬件 DXR 光追模式）下保持零开销旁路。
2. **主机描述表句柄适配**：
   - 在 `draw.rs` 中通过 `crate::descriptor::heap(self.heaps[0] as This).host()` 获取当前绑定视图堆的宿主堆对象，确保在合并最新描述符架构后 `ambient.rs` 绑定无回归。

## 验证结果

- `VICTORY_RT=0` 下室内环境与手机自发光屏幕正常点亮。
- `VICTORY_RT=1` 下硬件 DXR 光追路径行为与性能完全不受影响。
- `victory-gpu` 单元测试 `ambient::tests::*` 全部通过（439/439）。
