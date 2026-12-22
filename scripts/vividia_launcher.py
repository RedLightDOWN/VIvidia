"""
VIvidia PCL2 风格启动器 (全屏壁纸 + 极净烟熏黑玻璃卡片 + 壁纸主色调自适应 + 平滑动画)
配置与壁纸均保存在 %LOCALAPPDATA%\\victory\\ 下，不污染源码目录。
"""

from __future__ import annotations

import colorsys
import ctypes
from ctypes import wintypes
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps, ImageTk, JpegImagePlugin, PngImagePlugin, TiffImagePlugin  # noqa: F401

Image.preinit()


APP_TITLE = "VIvidia"
LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
VICTORY_HOME = LOCAL_APP_DATA / "victory"
WALLPAPER_DIR = VICTORY_HOME / "wallpapers"
CONFIG_PATH = VICTORY_HOME / "launcher_config.json"
LOGO_PNG = VICTORY_HOME / "vividia_logo.png"
LOGO_ICO = VICTORY_HOME / "vividia_logo.ico"
REPO_ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", REPO_ROOT))

# 极净中性暗色基调（彻底告别壁纸混色带来的发灰发泥感）
SURFACE_BG = "#0B0E15"       # 主卡片烟熏黑基底
SURFACE_DEEP = "#080B10"     # 输入框 / 下拉弹层 / 代码预览深层底
SURFACE_BTN = "#151A24"      # 次级按钮常态底
SURFACE_BTN_HOVER = "#1F2736"
BORDER_SUBTLE = "#232A38"    # 1px 极细冷灰描边
BORDER_LIGHT = "#30394C"


def resolve_asset(primary: Path, bundled_name: str) -> Path:
    if primary.is_file():
        return primary
    b = BUNDLE_DIR / bundled_name
    return b if b.is_file() else primary


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def mix_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


DISCLAIMER_TEXT = {
    "zh": """重要声明如下：

【与任何商业公司无关】
VIvidia 与 Rockstar Games、Take-Two Interactive、Microsoft、Xbox、NVIDIA、AMD 或其他任何游戏、硬件、软件公司均无任何隶属、授权、赞助或合作关系。本项目为独立非官方研究项目，不代表上述任何公司的立场或产品。

【不包含任何游戏文件或版权资产】
VIvidia 本身不包含、不附带、不传播《Grand Theft Auto VI》或任何其他游戏的可执行文件、资源文件、贴图、模型、音频、脚本或其他受版权保护的内容。用户必须自行拥有合法取得的游戏副本，并通过合法途径从自己拥有的 Xbox Series 主机中提取相关文件后，方可使用本兼容层。本项目不会以任何形式协助或鼓励获取未经授权的游戏文件。

【实验性质与风险提示】
VIvidia 目前仍处于实验与开发阶段，功能和稳定性均未达到商业软件标准。使用过程中可能出现程序崩溃、画面异常、性能问题、数据损坏、系统不稳定或其他不可预见的情况。开发者不对因使用本软件而导致的任何直接或间接损失，包括但不限于硬件损坏、数据丢失、时间损失、系统故障等承担任何责任。用户应自行评估风险并在充分备份的前提下使用。

【合法使用要求】
用户在使用 VIvidia 时，必须遵守其所在国家或地区的相关法律法规，以及游戏发行商、平台方的最终用户许可协议与服务条款。任何将本软件用于非法复制、传播、破解或规避版权保护措施的行为，均与本项目无关，开发者对此不承担任何责任。用户应自行确保其使用行为合法合规。

【技术目的说明】
本项目的主要目的是进行图形 API 翻译、着色器转换、内存管理与系统兼容性方面的技术研究与学习。视频中展示的内容仅为技术演示，不构成对任何游戏的官方支持、优化或推荐。

【无担保声明】
VIvidia 按现状提供，不附带任何明示或暗示的担保，包括但不限于适销性、特定用途适用性、不侵权或持续可用性等。开发者不保证本软件能够在所有硬件配置、驱动版本或系统环境下正常运行，也不保证未来会持续更新或修复特定问题。

【知识产权与使用限制】
VIvidia 的源代码及相关文档受相应开源协议约束，具体以项目仓库说明为准。未经开发者明确许可，任何人不得将本项目用于商业牟利、虚假宣传或误导性营销。

使用本软件即表示用户已阅读、理解并同意上述全部条款。如果您不同意其中任何内容，请立即停止使用并删除相关文件。""",
    "en": """IMPORTANT NOTICE:

[No Affiliation with Commercial Entities]
VIvidia is an independent, unofficial research project and is not affiliated with, authorized, sponsored, or endorsed by Rockstar Games, Take-Two Interactive, Microsoft, Xbox, NVIDIA, AMD, or any other game, hardware, or software company.

[No Game Files or Copyrighted Assets Included]
VIvidia does not contain, bundle, or distribute any executables, assets, textures, models, audio, scripts, or other copyrighted content from Grand Theft Auto VI or any other game. Users must lawfully own a legitimate copy of the game and extract files legally from their own Xbox Series console before using this compatibility layer.

[Experimental Nature & Risk Warning]
VIvidia is currently in an experimental and developmental stage and does not meet commercial software standards. Crashes, visual glitches, performance issues, data corruption, or system instability may occur. The developers assume no liability for any direct or indirect damages. Use at your own risk with proper backups.

[Lawful Use Requirement]
Users must comply with all applicable local laws and the EULA/ToS of the game publisher and platform holder. Any illegal copying, distribution, cracking, or circumvention of copyright protection is strictly unrelated to this project.

[Technical Research Purpose]
This project is intended solely for technical research and learning in graphics API translation, shader conversion, memory management, and system compatibility.

[Disclaimer of Warranty]
VIvidia is provided "AS IS" without warranty of any kind, express or implied.

[Intellectual Property & Usage Restrictions]
Source code and documentation are governed by the repository's open-source license. Commercial exploitation, false advertising, or misleading marketing without explicit permission is prohibited.

By using this software, you acknowledge that you have read, understood, and agreed to all of the above terms. If you do not agree, please stop using it immediately and delete all related files.""",
}


def extract_theme_colors(img: Image.Image) -> dict[str, str]:
    """从壁纸提取高纯度主色调用于点缀，底层材质保持纯净中性暗黑。"""
    small = img.resize((64, 36), Image.Resampling.BILINEAR).convert("RGB")
    pixels = list(small.getdata())
    best_score = -1.0
    best_rgb = (118, 185, 0)

    for r, g, b in pixels:
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if v < 0.28 or v > 0.96 or s < 0.28:
            continue
        score = s * 2.2 + (1.0 - abs(v - 0.65))
        if score > best_score:
            best_score = score
            best_rgb = (r, g, b)

    h, s, v = colorsys.rgb_to_hsv(best_rgb[0] / 255.0, best_rgb[1] / 255.0, best_rgb[2] / 255.0)
    s = max(0.58, min(0.90, s))
    v = max(0.78, min(0.95, v))
    ar, ag, ab = colorsys.hsv_to_rgb(h, s, v)
    accent = (int(ar * 255), int(ag * 255), int(ab * 255))

    hr, hg, hb = colorsys.hsv_to_rgb(h, max(0.45, s - 0.10), min(1.0, v + 0.08))
    accent_hover = (int(hr * 255), int(hg * 255), int(hb * 255))

    base_dark = hex_to_rgb(SURFACE_BG)
    accent_dark = mix_rgb(base_dark, accent, 0.16)
    lum = 0.299 * accent[0] + 0.587 * accent[1] + 0.114 * accent[2]
    accent_fg = "#090C12" if lum > 148 else "#FFFFFF"

    return {
        "accent": rgb_to_hex(accent),
        "accent_hover": rgb_to_hex(accent_hover),
        "accent_dark": rgb_to_hex(accent_dark),
        "accent_fg": accent_fg,
        "glass_tint": SURFACE_BG,
        "border": BORDER_SUBTLE,
    }


def list_wallpapers() -> list[Path]:
    WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
    exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    items = [p for p in sorted(WALLPAPER_DIR.iterdir()) if p.is_file() and p.suffix.lower() in exts]
    bundled_wp = BUNDLE_DIR / "wallpapers"
    if not items and bundled_wp.is_dir():
        for src in sorted(bundled_wp.iterdir()):
            if src.is_file() and src.suffix.lower() in exts:
                dst = WALLPAPER_DIR / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)
        items = [p for p in sorted(WALLPAPER_DIR.iterdir()) if p.is_file() and p.suffix.lower() in exts]
    legacy = VICTORY_HOME / "launcher_bg_raw.jpg"
    if not items and legacy.is_file():
        items.append(legacy)
    return items


def find_default_victory_exe() -> str:
    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else REPO_ROOT
    for c in [
        exe_dir / "victory.exe",
        exe_dir / "target" / "release" / "victory.exe",
        exe_dir.parent / "target" / "release" / "victory.exe",
        REPO_ROOT / "target" / "release" / "victory.exe",
        REPO_ROOT / "victory.exe",
        Path.cwd() / "victory.exe",
    ]:
        if c.is_file():
            return str(c)
    return str(exe_dir / "victory.exe")


def find_default_game_exe() -> str:
    env_exe = os.environ.get("VICTORY_GAME_EXE", "").strip()
    if env_exe and Path(env_exe).is_file():
        return env_exe
    for c in [
        Path(r"C:\GTA6\Game\game_scarlett_master.exe"),
        Path(r"D:\GTA6\Game\game_scarlett_master.exe"),
    ]:
        if c.is_file():
            return str(c)
    return ""


DEFAULT_CONFIG = {
    "lang": "zh",
    "disclaimer_accepted": False,
    "victory_exe": "",
    "game_exe": "",
    "wallpaper": "",
    "console": "series-x",
    "resolution": "1440",
    "display_mode": "borderless",
    "auto_fit_window": True,
    "fps": "60",
    "dlss": "balanced",
    "framegen": "2",
    "fg_type": "auto",
    "fg_backend": "streamline",
    "ray_tracing": True,
    "copy_top": True,
    "object_direct": True,
    "copies_on_graphics": True,
    "send_as_prepared": True,
    "v2_bind_dedup": True,
    "heap_direct": True,
    "fast_warmup": False,
    "preload": False,
    "keep_gfx_pipelines": True,
    "async_resident": True,
    "bufahead": True,
    "wcdemand_fast": True,
    "texheap_fast_search": True,
    "guest_read_fast": True,
    "inflate_cache_mb": "auto",
    "wc_keep_mb": "64",
    "cores_mode": "free",
    "pipeline_drop_ms": "0",
    "tex_detail": "auto",
    "copy_par_threads": "4",
    "wait_spin_us": "0",
    "prio_boost": "default",
    "keep_drawn_pipelines": True,
    "opt_copy_batch": True,
    "opt_view_mirror": True,
    "opt_list_reuse": True,
    "opt_release_held": True,
    "opt_skip_untouched_lists": True,
    "fast_heap_tables": True,
    "heapfeed_dedup": True,
    "cull_first": True,
    "desc_memo": True,
    "desc_list_reuse": False,
    "copy_memo": False,
    "mips_read_pool": True,
    "f16_native": True,
    "gfx_reg_opt": False,
    "opt_rt_prebuild": True,
    "opt_rt_kept": True,
    "opt_rt_oneread": True,
    "opt_rt_local": True,
    "rt_fast_read": True,
    "rt_fast_trace": True,
    "async_copy_submit": True,
    "copy_parallel": True,
    "copy_slabs": True,
    "submit_thread": True,
    "reflex_sleep": True,
    "no_tearing": False,
    "simd_fma": False,
    "barrier_merge": True,
    "aniso_16": True,
    "gpu_detile": True,
    "batch_detile": True,
    "dstorage_barrier_prio": True,
    "dstorage_land_protect": True,
    "opus_lib": True,
    "frame_pacing": True,
    "frame_waitable_timer": True,
    "reflex_cpu_auto": True,
    "vram_notice_ack": False,
    "extra_args": "",
}


def detect_primary_gpu_vram_mb() -> tuple[str, int]:
    """Return (gpu_name, dedicated_vram_mb) via DXGI, honoring VICTORY_SIMULATE_VRAM_MB."""
    sim_raw = os.environ.get("VICTORY_SIMULATE_VRAM_MB", "").strip()
    sim_mb = int(sim_raw) if sim_raw.isdigit() and int(sim_raw) >= 2048 else 0
    best_name, best_vram = "", 0
    try:
        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_uint32),
                ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class LUID(ctypes.Structure):
            _fields_ = [("LowPart", ctypes.c_uint32), ("HighPart", ctypes.c_int32)]

        class DXGI_ADAPTER_DESC1(ctypes.Structure):
            _fields_ = [
                ("Description", ctypes.c_wchar * 128),
                ("VendorId", ctypes.c_uint32),
                ("DeviceId", ctypes.c_uint32),
                ("SubSysId", ctypes.c_uint32),
                ("Revision", ctypes.c_uint32),
                ("DedicatedVideoMemory", ctypes.c_size_t),
                ("SharedSystemMemory", ctypes.c_size_t),
                ("AdapterLuid", LUID),
                ("Flags", ctypes.c_uint32),
            ]

        dxgi = ctypes.windll.dxgi
        iid_factory1 = GUID(
            0x770AAE78,
            0xF26F,
            0x4DBA,
            (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87),
        )
        factory = ctypes.c_void_p()
        if dxgi.CreateDXGIFactory1(ctypes.byref(iid_factory1), ctypes.byref(factory)) == 0 and factory.value:
            vtbl = ctypes.cast(
                ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0],
                ctypes.POINTER(ctypes.c_void_p),
            )
            release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
            enum_adapters1 = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)
            )(vtbl[12])
            idx = 0
            while True:
                adapter = ctypes.c_void_p()
                hr = enum_adapters1(factory, idx, ctypes.byref(adapter))
                if hr != 0 or not adapter.value:
                    break
                avtbl = ctypes.cast(
                    ctypes.cast(adapter, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0],
                    ctypes.POINTER(ctypes.c_void_p),
                )
                a_release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(avtbl[2])
                get_desc1 = ctypes.WINFUNCTYPE(
                    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(DXGI_ADAPTER_DESC1)
                )(avtbl[10])
                desc = DXGI_ADAPTER_DESC1()
                if get_desc1(adapter, ctypes.byref(desc)) == 0:
                    # Skip software adapter (DXGI_ADAPTER_FLAG_SOFTWARE = 2)
                    if (desc.Flags & 2) == 0 and desc.DedicatedVideoMemory > best_vram:
                        best_vram = int(desc.DedicatedVideoMemory)
                        best_name = desc.Description.replace("NVIDIA GeForce ", "").strip()
                a_release(adapter)
                idx += 1
            release_fn(factory)
    except Exception:
        pass
    real_mb = best_vram >> 20
    if sim_mb > 0:
        return (best_name or "Simulated GPU", min(real_mb, sim_mb) if real_mb > 0 else sim_mb)
    return (best_name, real_mb)


I18N = {
    "zh": {
        "nav_home": "启动",
        "nav_settings": "画面与参数",
        "nav_wallpapers": "壁纸与主题",
        "nav_tools": "工具与日志",
        "next_wp": "换壁纸 ↻",
        "lang_btn": "中 / EN",
        "home_badge": "兼容层",
        "home_sub": "点击下方预设一键切换配置 · 悬停查看详情",
        "launch": "▶  启动游戏",
        "launching": "游戏运行中...",
        "home_hint": "F1/F10 菜单 · F9 性能 · Alt+Enter 全屏",
        "running_pid": "运行中 · PID {pid}",
        "exited_code": "已退出 (退出码 {code})",
        "saved": "配置已保存",
        "reset_done": "已恢复推荐默认参数",
        "copied": "启动命令已复制到剪贴板",
        "wp_added": "已添加并切换至新壁纸",
        "settings_title": "画面与运行参数",
        "sec_paths": "程序路径",
        "sec_graphics": "画面与超帧引擎",
        "sec_switches": "高级运行选项",
        "btn_reset": "恢复默认",
        "victory_exe": "VIvidia 主程序",
        "game_exe": "游戏主程序",
        "browse": "浏览",
        "console": "主机档位",
        "disp": "显示模式",
        "res": "输出分辨率",
        "fps": "帧率上限",
        "dlss": "DLSS 画质增强",
        "fg": "帧生成（超帧）",
        "fg_type": "超帧引擎",
        "fg_backend": "超帧步调后端",
        "sw_autofit": "防超帧缩放（自动适配屏幕/客户区）",
        "sw_rt": "启用光线追踪（关闭可显著减少掉帧）",
        "sw_copytop": "置顶拷贝优化 (COPY_TOP)",
        "sw_objdirect": "对象显存直写 (OBJECT_DIRECT)",
        "sw_copies_gfx": "图形队列拷贝 (COPIES_ON_GRAPHICS)",
        "sw_sendprep": "提前提交准备组 (SEND_AS_PREPARED)",
        "sw_v2dedup": "绑定状态去重 (V2_BIND_DEDUP)",
        "sw_heapdirect": "堆直写条带 (HEAP_DIRECT)",
        "sw_fast": "加速首次管线编译",
        "sw_preload": "启动前完整预加载着色器",
        "subtab_basic": "基础设置",
        "subtab_pipeline": "管线与光追",
        "subtab_memory": "显存与拷贝",
        "subtab_threading": "线程与延迟",
        "sec_pipe_gpu": "GPU 命令、描述符与着色器优化",
        "sec_pipe_rt": "光线追踪 (RT) CPU 优化",
        "sec_mem_tuning": "显存、纹理与拷贝参数调优",
        "sec_mem_switches": "显存分页、拷贝与传输开关",
        "sec_thr_tuning": "CPU 调度、自旋与回收延迟",
        "sec_thr_switches": "提交线程、Reflex 与 SIMD 开关",
        "tex_detail": "纹理细节降档 (TEXTURE_DETAIL)",
        "tex_detail_opts": ["自动 (8GB显存自动保护)", "0 · 完整画质 (Full)", "1 · 降 1 档 Mip", "2 · 降 2 档 Mip"],
        "copy_par_threads": "并行拷贝录制线程数 (COPY_PARALLEL_THREADS)",
        "copy_par_threads_opts": ["4 线程 (默认)", "2 线程", "1 线程"],
        "wait_spin_us": "等待对象短自旋 (WAIT_SPIN_US)",
        "wait_spin_us_opts": ["0 μs (默认关闭)", "50 μs", "150 μs", "500 μs"],
        "prio_boost": "进程唤醒优先级提升 (PRIORITY_BOOST)",
        "prio_boost_opts": ["默认 (跟随系统)", "keep (保持唤醒提升)", "off (禁用提升)"],
        "sw_keep_drawn": "保留历史绘制管线 (KEEP_DRAWN_PIPELINES)",
        "sw_opt_copy_batch": "拷贝上传合批 (OPT_COPY_BATCH)",
        "sw_opt_view_mirror": "描述符视图镜像快路径 (OPT_VIEW_MIRROR)",
        "sw_opt_list_reuse": "命令列表回收复用 (OPT_LIST_REUSE)",
        "sw_opt_release_held": "预算内释放过渡资源 (OPT_RELEASE_HELD)",
        "sw_opt_skip_lists": "跳过未修改命令列表 (OPT_SKIP_UNTOUCHED_LISTS)",
        "sw_fast_heap_tables": "快速堆表缓存 (FAST_HEAP_TABLES)",
        "sw_heapfeed_dedup": "堆馈送状态去重 (HEAPFEED_DEDUP)",
        "sw_cull_first": "剔除链优先等待 (CULL_FIRST)",
        "sw_desc_memo": "描述符表记录词记忆 (DESC_MEMO)",
        "sw_desc_list_reuse": "按内容复用描述符列表 (DESC_LIST_REUSE)",
        "sw_copy_memo": "弱影拷贝记忆 (COPY_MEMO)",
        "sw_mips_read_pool": "Mip 读取缓冲池复用 (MIPS_READ_POOL)",
        "sw_f16_native": "原生 16 位浮点窄化 (F16_NATIVE)",
        "sw_gfx_reg_opt": "图形寄存器调度优化 (GFX_REG_OPT)",
        "sw_opt_rt_prebuild": "RT PrebuildInfo 缓存 (OPT_RT_PREBUILD_MEMO)",
        "sw_opt_rt_kept": "复用常驻加速结构 (OPT_RT_KEPT_PLACE)",
        "sw_opt_rt_oneread": "合并读取 RT 头与几何 (OPT_RT_ONE_READ)",
        "sw_opt_rt_local": "RT 线程局部缓存 (OPT_RT_SAID_LOCAL)",
        "sw_rt_fast_read": "RT VEH 快速内存读取 (RT_FAST_READ)",
        "sw_rt_fast_trace": "TLAS 快速追踪提升 (RT_FAST_TRACE)",
        "sw_async_copy_sub": "异步拷贝提交 (ASYNC_COPY_SUBMIT)",
        "sw_copy_parallel": "多线程并行拷贝录制 (COPY_PARALLEL)",
        "sw_copy_slabs": "拷贝 Slab 内存合并 (COPY_SLABS)",
        "sw_submit_thread": "独立 GPU 提交线程 (SUBMIT_THREAD)",
        "sw_reflex_sleep": "Reflex 帧前 CPU 休眠 (REFLEX_SLEEP)",
        "sw_no_tearing": "禁用 Tearing 强制合成显示 (NO_TEARING)",
        "sw_simd_fma": "SIMD 启用 FMA 指令 (SIMD_FMA)",
        "sw_barrier_merge": "管线屏障合并 (BARRIER_MERGE)",
        "sw_aniso_16": "强制 16x 各向异性过滤 (ANISO_16)",
        "sw_gpu_detile": "GPU 计算解瓦片 (GPU_DETILE)",
        "sw_batch_detile": "GPU 解瓦片批量派发 (BATCH_DETILE)",
        "sw_dstorage_barrier_prio": "流送屏障尾部提权 (DSTORAGE_BARRIER_PRIO)",
        "sw_dstorage_land_protect": "Mip 落地防抢占保护 (DSTORAGE_LAND_PROTECT)",
        "sw_opus_lib": "libopus 1.5.2 AVX2 解码 (OPUS=lib)",
        "sw_frame_pacing": "自适应平滑帧步调 (FRAME_PACING)",
        "sw_frame_waitable_timer": "高精度等待定时器 (FRAME_WAITABLE_TIMER)",
        "sw_reflex_cpu_auto": "Reflex CPU 瓶颈自动暂停 (REFLEX_CPU_SLEEP)",
        "inflate_cache": "解压纹理缓存上限 (INFLATE_CACHE_MB)",
        "inflate_cache_opts": ["自动 (推荐 · 8GB显存=256MB)", "禁用 (0 MB)", "192 MB", "256 MB", "512 MB", "768 MB"],
        "wc_keep": "写合并回读保留池 (WC_KEEP)",
        "wc_keep_opts": ["64 MB (默认)", "0 MB (禁用)", "32 MB", "128 MB"],
        "cores_mode": "CPU 核心调度策略 (VICTORY_CORES)",
        "cores_mode_opts": ["free (默认 · 均衡无锁)", "fast (实验 · 激进调度)"],
        "pipeline_drop": "空闲管线回收延迟 (PIPELINE_DROP_MS)",
        "pipeline_drop_opts": ["3000 ms (延长保留 · 可能延迟弹出)", "0 ms (默认 · 防模型弹出)", "5000 ms (更长保留)"],
        "sw_keep_gfx": "保留已编译图形管线 (KEEP_GRAPHICS_PIPELINES)",
        "sw_async_res": "异步纹理驻留分页 (ASYNC_RESIDENT)",
        "sw_bufahead": "缓冲预读管线化 (BUFFER_AHEAD)",
        "sw_wcdemand_fast": "WC 按需回退加速 (WCDEMAND_FAST)",
        "sw_texheap_fast": "纹理堆快速查找 (TEXHEAP_FAST_SEARCH)",
        "sw_guest_read": "Guest 内存快速读取 (GUEST_READ_FAST)",
        "tips": {
            "victory": "【作用】指定 Victory 转译层主程序 (victory.exe) 路径。\n【调参指南】默认自动指向发布目录，仅在测试自编译版本或替换驱动时修改。",
            "game": "【作用】指定目标游戏主程序 (.exe) 路径。\n【调参指南】选择对应版本游戏可执行文件；启动器会结合它自动检测输出缩放与目录。",
            "console": "【作用】模拟的主机型号环境（Xbox Series X / PS5），决定游戏内按键图标与主机端渲染路径。\n【调参指南】Xbox Series X 为当前默认推荐；若偏好 PS5 图标提示或测试对应路径可切换。",
            "disp": "【作用】游戏窗口显示模式：无边框全屏或独占全屏。\n【调参指南】推荐使用“无边框全屏”，切屏稳定且配合 DLSS FG 兼容性最佳。",
            "res": "【作用】游戏虚拟输出分辨率（如 2560×1440 或 3840×2160）。\n【调参指南】建议与显示器实际像素一致以实现 1:1 点对点；8GB 显存显卡强烈建议不超过 1440p。",
            "fps": "【作用】限制主机端基础帧率上限。\n【调参指南】推荐 60 FPS（开启 2× 超帧即可输出 120 FPS）；选择 120 FPS 在部分场景可能触发帧率低谷。",
            "dlss": "【作用】NVIDIA DLSS 超分辨率缩放质量档位。\n【调参指南】推荐“质量 (Quality)”兼顾清晰度与性能；8GB 显存或高分辨率下可降为“平衡/性能”。",
            "fg": "【作用】DLSS 帧生成 (Frame Generation) 倍率。\n【调参指南】RTX 40 系推荐 2×，RTX 50 系支持 3×/4×；若追求最低延迟或排查卡顿可关闭。",
            "fg_type": "【作用】超帧插帧模型版本（v2 与 v1）。\n【调参指南】v2 画质更清晰、伪影更少，作为默认首选；仅在特定显卡出现异常时切回 v1。",
            "fg_backend": "【作用】帧生成底层调度后端（Streamline 或 NGX）。\n【调参指南】必须优先保持 Streamline，关闭或切换 NGX 容易导致部分系统闪退或帧率下降。",
            "sw_autofit": "【作用】当窗口客户区小于所选分辨率时自动适配并关闭居中。\n【调参指南】建议保持开启，可避免 Windows 缩放模糊与超帧节奏异常。",
            "sw_rt": "【作用】启用硬件级光线追踪反射与全局光照。\n【调参指南】画质核心开关；仅在 8GB 显存极度吃紧或排查渲染异常时尝试关闭。",
            "sw_fast": "【作用】加速首次运行时的着色器/管线编译（FAST_PIPELINE_WARMUP）。\n【调参指南】仅在首次进游戏严重卡顿时开启；日常已有缓存时保持关闭更稳定。",
            "sw_preload": "【作用】启动进入世界前预先编译全部已知着色器（PRELOAD_SHADERS）。\n【调参指南】可消除跑图初见卡顿，但会延长启动等待时间，按需开启。",
            "inflate_cache": "【作用】控制纹理流式解压缓存大小（VICTORY_INFLATE_CACHE_MB）。\n【调参指南】保持“自动”即可：≤8GB 显存自动限制为 256 MB 防止爆显存，大显存自动放宽。",
            "wc_keep": "【作用】CPU 写合并 (Write-Combined) 回读内存保留池上限（VICTORY_WC_KEEP）。\n【调参指南】默认 64 MB 平衡内存与卡顿；内存紧张可降为 32 MB，频繁上传大图可试 128 MB。",
            "cores_mode": "【作用】控制 Victory 任务线程的核心调度策略（VICTORY_CORES）。\n【调参指南】“free”为默认稳定模式；“fast”更激进但部分 CPU/场景可能引入波动，仅用于性能对比测试。",
            "pipeline_drop": "【作用】未使用的图形管线在内存中保留的延迟毫秒数（VICTORY_PIPELINE_DROP_MS）。\n【调参指南】5.0.0 默认 0 ms 以消除 3 秒模型突兀弹出；3000/5000 ms 可减少重游区域重建但可能导致模型延迟出现。",
            "sw_keep_gfx": "【作用】常驻保留已编译图形管线（VICTORY_KEEP_GRAPHICS_PIPELINES）。\n【调参指南】强烈建议保持开启，可显著减少视角快速转动或切场景时的管线重建卡顿。",
            "sw_async_res": "【作用】将纹理显存驻留分页移至后台异步执行（VICTORY_ASYNC_RESIDENT）。\n【调参指南】默认开启，配合 8GB 低显存保护避免主渲染线程等待；仅在排查纹理闪烁时关闭对比。",
            "sw_bufahead": "【作用】提前预读并管线化动态缓冲区上传（VICTORY_BUFFER_AHEAD）。\n【调参指南】默认开启以提升帧时间稳定性；除非排查缓冲区异常否则无需关闭。",
            "sw_wcdemand_fast": "【作用】加速 Write-Combined 内存按需回退拷贝路径（VICTORY_WCDEMAND_FAST）。\n【调参指南】默认开启可降低 CPU 等待 GPU 同步的开销。",
            "sw_texheap_fast": "【作用】启用纹理堆空闲块快速索引查找（VICTORY_TEXHEAP_FAST_SEARCH）。\n【调参指南】默认开启可大幅降低纹理池分配耗时。",
            "sw_guest_read": "【作用】使用优化后的 Guest 内存直读路径（VICTORY_GUEST_READ_FAST）。\n【调参指南】默认开启提升 HLE 内存读取吞吐；遇到极少数兼容问题时可尝试关闭。",
            "sw_copytop": "【作用】将顶层资源拷贝任务分发到高性能队列（COPY_TOP_LEVEL）。\n【调参指南】默认开启提升资源上传吞吐，一般无需改动。",
            "sw_objdirect": "【作用】绕过中间缓存直接提交主机端渲染对象（OBJECT_DIRECT）。\n【调参指南】默认开启可减少 CPU 拷贝与管理开销。",
            "sw_copies_gfx": "【作用】在图形队列上执行特定同步拷贝（COPIES_ON_GRAPHICS）。\n【调参指南】默认开启可减少跨队列屏障等待，提升帧率连贯性。",
            "sw_sendprep": "【作用】提前准备并批量提交已就绪命令组（SEND_AS_PREPARED）。\n【调参指南】默认开启降低驱动提交延迟。",
            "sw_v2dedup": "【作用】对重复的管线/描述符绑定状态进行去重（V2_BIND_DEDUP）。\n【调参指南】默认开启可减少冗余状态切换开销。",
            "sw_heapdirect": "【作用】按条带直写显存堆，降低小块分配碎片（HEAP_DIRECT）。\n【调参指南】默认开启提升大场景显存分配效率。",
            "tex_detail": "【作用】控制全局纹理 Mip 细节降档（VICTORY_TEXTURE_DETAIL）。\n【调参指南】保持“自动”即可：≤8GB 显存会自动降 1 档防爆显存；显存充足可强制设为 0（Full）。",
            "copy_par_threads": "【作用】并发录制拷贝命令列表的线程数量（VICTORY_COPY_PARALLEL_THREADS）。\n【调参指南】默认 4 线程吞吐最高；核心较少的老 CPU 可降为 2 线程减少争抢。",
            "wait_spin_us": "【作用】单对象同步等待前短自旋微秒数（VICTORY_WAIT_SPIN_US）。\n【调参指南】默认 0 关闭最省电；高刷或排查微小同步延迟时可试 50~150 μs。",
            "prio_boost": "【作用】控制游戏线程唤醒时的操作系统优先级提升（VICTORY_PRIORITY_BOOST）。\n【调参指南】默认跟随系统；若后台有重负载导致帧时间抖动，可设为 keep 保持唤醒提升。",
            "sw_keep_drawn": "【作用】保留之前绘制过的所有图形管线（VICTORY_KEEP_DRAWN_PIPELINES）。\n【调参指南】默认开启可减少回头重游区域时的二次编译卡顿。",
            "sw_opt_copy_batch": "【作用】合并相邻拷贝上传批次（VICTORY_OPT_COPY_BATCH）。\n【调参指南】默认开启，大幅降低零碎上传驱动开销。",
            "sw_opt_view_mirror": "【作用】启用描述符视图镜像快路径（VICTORY_OPT_VIEW_MIRROR）。\n【调参指南】默认开启，加速频繁描述符视图更新。",
            "sw_opt_list_reuse": "【作用】重置并循环复用已提交命令列表（VICTORY_OPT_LIST_REUSE）。\n【调参指南】默认开启，减少每帧命令分配器重建成本。",
            "sw_opt_release_held": "【作用】在帧预算内异步释放过渡持有资源（VICTORY_OPT_RELEASE_HELD）。\n【调参指南】默认开启，避免集中析构造成单帧掉帧。",
            "sw_opt_skip_lists": "【作用】跳过未产生修改的命令列表重录（VICTORY_OPT_SKIP_UNTOUCHED_LISTS）。\n【调参指南】默认开启，节省大量重复 CPU 录制时间。",
            "sw_fast_heap_tables": "【作用】缓存当前列表与描述符堆绑定表（VICTORY_FAST_HEAP_TABLES）。\n【调参指南】默认开启，减少高 DrawCall 场景的查表耗时。",
            "sw_heapfeed_dedup": "【作用】对重复的堆馈送写入进行去重（VICTORY_HEAPFEED_DEDUP）。\n【调参指南】默认开启，降低冗余描述符写入。",
            "sw_cull_first": "【作用】让剔除计算链优先等待其管线就绪（VICTORY_CULL_FIRST）。\n【调参指南】默认开启，防止剔除阶段被跳过导致异常渲染或闪烁。",
            "sw_desc_memo": "【作用】按记录词缓存描述符表（VICTORY_DESC_MEMO）。\n【调参指南】默认开启（约命中 55% 表项），显著减少重复翻译。",
            "sw_desc_list_reuse": "【作用】按表内容进一步全局复用描述符列表（VICTORY_DESC_LIST_REUSE）。\n【调参指南】默认关闭（DESC_MEMO 已覆盖多数场景）；追求极限 CPU 节省可开启对比。",
            "sw_copy_memo": "【作用】启用每命令列表弱影拷贝记忆缓存（VICTORY_COPY_MEMO）。\n【调参指南】默认关闭以节省 TLS/缓存开销；拷贝极度密集时可尝试开启。",
            "sw_mips_read_pool": "【作用】复用纹理 Mip 回读暂存缓冲池（VICTORY_MIPS_READ_POOL）。\n【调参指南】默认开启，减少纹理流式回读时的临时显存/内存分配开销。",
            "sw_f16_native": "【作用】使用原生 16 位浮点窄化指令序列（VICTORY_F16_NATIVE）。\n【调参指南】默认开启（仅 19~24 条指令）；关闭会退回 43 条模拟指令，仅作兼容排查。",
            "sw_gfx_reg_opt": "【作用】启用图形着色器寄存器/调度额外优化（VICTORY_GFX_REG_OPT）。\n【调参指南】默认关闭以保证最佳稳定性；实验性对比可开启。",
            "sw_opt_rt_prebuild": "【作用】缓存光追加速结构预构建尺寸信息（VICTORY_OPT_RT_PREBUILD_MEMO）。\n【调参指南】默认开启，避免每帧重复查询驱动。",
            "sw_opt_rt_kept": "【作用】复用常驻加速结构的显存缓冲与跨度（VICTORY_OPT_RT_KEPT_PLACE）。\n【调参指南】默认开启，大幅降低光追场景内存抖动。",
            "sw_opt_rt_oneread": "【作用】合并单次读取 RT 头部与几何描述符（VICTORY_OPT_RT_ONE_READ）。\n【调参指南】默认开启，减少跨内存读取往返次数。",
            "sw_opt_rt_local": "【作用】为光追加速结构遍历启用线程局部缓存（VICTORY_OPT_RT_SAID_LOCAL）。\n【调参指南】默认开启，减少多线程锁竞争。",
            "sw_rt_fast_read": "【作用】对光追几何数据使用 VEH 保护直读（VICTORY_RT_FAST_READ）。\n【调参指南】默认开启，显著加快 RT 构建期数据读取。",
            "sw_rt_fast_trace": "【作用】提升 TLAS 加速结构追踪优先级（VICTORY_RT_FAST_TRACE）。\n【调参指南】默认开启，降低光追场景 CPU 准备耗时。",
            "sw_async_copy_sub": "【作用】在独立拷贝队列异步提交传输任务（VICTORY_ASYNC_COPY_SUBMIT）。\n【调参指南】默认开启，减少主图形队列等待拷贝阻塞。",
            "sw_copy_parallel": "【作用】启用多线程并行录制拷贝命令列表（VICTORY_COPY_PARALLEL）。\n【调参指南】默认开启，明显加快大贴图加载与场景切换速度。",
            "sw_copy_slabs": "【作用】使用大块 Slab 池合并零碎拷贝缓冲（VICTORY_COPY_SLABS）。\n【调参指南】默认开启，降低显存碎片与创建开销。",
            "sw_submit_thread": "【作用】将 GPU 队列提交卸载到专用提交线程（VICTORY_SUBMIT_THREAD）。\n【调参指南】默认开启，释放主渲染线程；仅在排查时序问题时关闭。",
            "sw_reflex_sleep": "【作用】执行 NVIDIA Reflex 帧前 CPU 休眠降延迟（VICTORY_REFLEX_SLEEP）。\n【调参指南】默认开启；若发现超帧步调受限或帧率偏低，可尝试关闭（仍保留 PCL 标记）。",
            "sw_no_tearing": "【作用】禁用 DXGI ALLOW_TEARING 并强制合成无边框模式（VICTORY_NO_TEARING）。\n【调参指南】默认关闭以保持低延迟 VRR/独立翻转；仅在切换全屏出现黑屏/无信号或撕裂异常时开启。",
            "sw_simd_fma": "【作用】在音频/数学 SIMD 内核中启用 FMA 融合乘加（VICTORY_SIMD_FMA）。\n【调参指南】默认关闭以保持按位一致；支持 AVX2/FMA 的 CPU 可开启略微提升音频/向量吞吐。",
            "sw_barrier_merge": "【作用】合并同同步点冗余 D3D12 资源屏障并取访问权限并集（VICTORY_BARRIER_MERGE）。\n【调参指南】默认开启，减少驱动屏障开销；仅在排查画面同步异常时关闭。",
            "sw_aniso_16": "【作用】将静态采样器各向异性过滤提升至 16x（VICTORY_ANISO_16）。\n【调参指南】默认开启，显著改善斜角地面与道路清晰度，RTX 显卡性能损耗几乎为零。",
            "sw_gpu_detile": "【作用】将 BC1–BC7 贴图解瓦片从 CPU 卸载至 GPU Compute Shader + 16 MiB 复用池（VICTORY_GPU_DETILE）。\n【调参指南】默认开启，可显著降低高速驾驶时的 CPU 尖峰；多核高端 CPU（如 i9-13900K）可尝试关闭以对比极限峰值帧率与 CPU 解瓦片。",
            "sw_batch_detile": "【作用】将同一波次的 GPU 解瓦片派发合并为 3 条屏障（VICTORY_BATCH_DETILE）。\n【调参指南】默认开启（需同时开启 GPU_DETILE），大幅减少屏障切换次数。",
            "sw_dstorage_barrier_prio": "【作用】对等待超过 50 ms 的实时 DirectStorage 屏障尾部请求提权（VICTORY_DSTORAGE_BARRIER_PRIO）。\n【调参指南】默认开启，缩短高速移动时的区块/贴图加载尾延迟。",
            "sw_dstorage_land_protect": "【作用】在主工作线程同步落地 Mip 上传时短暂提升优先级（VICTORY_DSTORAGE_LAND_PROTECT）。\n【调参指南】默认开启，防止高 CPU 负载下流送落地被抢占造成贴图延迟变清。",
            "sw_opus_lib": "【作用】使用 C 参考库 libopus 1.5.2 + 运行时 AVX2/FMA SILK 解码 Opus 音频（VICTORY_OPUS=lib）。\n【调参指南】默认开启，显著降低多路语音/电台并发 CPU 占用；关闭后回退纯 Rust opus-pure。",
            "sw_frame_pacing": "【作用】启用自适应阻塞翻转帧步调控制器（VICTORY_FRAME_PACING）。\n【调参指南】默认开启；开启 2x/3x 帧生成（含 Streamline FG）时会自动让权不介入，仅在原生渲染时平滑帧间隔。",
            "sw_frame_waitable_timer": "【作用】使用每线程 Windows 高精度 waitable timer + 600 μs 短自旋尾（VICTORY_FRAME_WAITABLE_TIMER）。\n【调参指南】默认开启，消除传统 Sleep 的毫秒级过冲抖动。",
            "sw_reflex_cpu_auto": "【作用】在原生 NVAPI Reflex 模式下检测到 CPU 瓶颈时自动暂停帧前休眠（VICTORY_REFLEX_CPU_SLEEP=auto）。\n【调参指南】默认开启（Streamline FG 下自动保留标记与睡眠）；关闭后强制设为 always。",
        },
        "wp_title": "壁纸库与动态主题配色",
        "wp_badge": "主题色",
        "wp_add": "+ 添加本地图片",
        "wp_folder": "打开壁纸目录",
        "wp_count": "共 {n} 张壁纸 · 自动提取主题主色",
        "tools_title": "工具、日志与高级命令行",
        "btn_logs": "打开日志目录",
        "btn_saves": "打开存档目录",
        "btn_zip": "一键打包日志",
        "btn_save": "保存当前配置",
        "btn_disclaimer": "查看免责声明",
        "btn_copy_cmd": "复制命令",
        "disc_title": "VIvidia 重要免责声明",
        "disc_hint": "请向下滚动通读全部声明条款后，方可点击“同意并继续”。",
        "disc_progress": "阅读进度 {pct}%",
        "disc_unlocked": "已阅读完整条款，可继续使用",
        "disc_agree": "我已阅读并同意上述全部条款",
        "disc_decline": "不同意并退出",
        "disc_close": "返回启动器",
        "extra_lbl": "额外启动参数（可选，例如 --set VICTORY_X=1）",
        "preview_lbl": "实际启动命令预览",
        "scale_exact": "1:1 点对点无缩放 ({sw}×{sh} {mode})",
        "scale_fit": "窗口防缩放已启用 ({fw}×{fh})",
        "scale_warn": "窗口输出大于客户区，可能缩放降帧",
        "mode_borderless": "无边框全屏",
        "mode_fullscreen": "独占全屏",
        "rt_on": "光追 开",
        "rt_off": "光追 关",
        "fg_off": "超帧 关",
        "fg_x": "{fg}× 超帧",
        "wp_active": "使用中",
        "hw_ready": "就绪 · 点击右侧一键启动游戏",
        "err_save_title": "保存失败",
        "err_save_msg": "无法保存配置到 {path}:\n{exc}",
        "err_no_victory_title": "找不到 victory.exe",
        "err_no_victory_msg": "无效路径：\n{path}",
        "err_no_game_title": "缺少游戏程序",
        "err_no_game_msg": "请先在“画面与参数”里选择游戏主程序 (.exe)。",
        "err_launch_title": "启动失败",
        "err_param": "参数错误: {exc}",
        "nv_heap_title": "检测到 NVIDIA 着色器堆仍为默认 512 MiB",
        "nv_heap_msg": (
            "检测到当前 NVIDIA 驱动的 Shader Heap 仍为默认 512 MiB，跑图几分钟后极易触发 0x887A0005 掉卡。\n\n"
            "点击“是”将通过管理员权限一键设为 2048 MiB（推荐，设置完成后请再点一次启动游戏）；\n"
            "点击“否”跳过本次提示并直接启动。"
        ),
        "vram_guard_title": "检测到显存受限（中端显卡自动优化）",
        "vram_guard_msg": (
            "检测到当前显卡显存为 {vram_gb:.1f} GB（{gpu}，低于 10 GB）。\n\n"
            "为防止爆显存导致的严重掉帧、贴图撕裂或闪退，VIvidia 将在保持完整光追的前提下，"
            "自动启用中端显卡保护并微调部分渲染画质（32 MB 紧凑纹理堆、4,000 MB 流式池、"
            "WDDM 溢出清理与流式纹理 Mip 自动降 1 级，肉眼几乎无感）。"
        ),
        "vram_guard_badge": "中端显存保护已开启",
        "vram_guard_ok": "我知道了",
        "fps120_badge": "帧率上限提示",
        "fps120_title": "120 FPS 上限可能导致帧数低谷",
        "fps120_msg": (
            "选择 120 FPS 上限在部分场景下可能会引发帧率低谷或超帧同步瞬卡。\n\n"
            "通常更推荐使用 60 FPS 上限（开启 2× 超帧即可稳定输出 120 FPS）；"
            "不过您仍可按自己的需要保留 120 FPS 上限。"
        ),
        "fps120_use60": "改用 60 FPS（推荐）",
        "fps120_keep120": "仍使用 120 FPS",
        "info_zip_title": "日志打包",
        "dlg_wp": "选择本地壁纸",
        "dlg_victory": "选择 victory.exe",
        "dlg_game": "选择游戏主程序 (.exe)",
        "presets": ["推荐平衡", "画质优先", "高帧流畅", "4K 体验", "省显存模式"],
        "preset_descs": [
            "1440p · DLSS 平衡 · 2× 超帧 · 60 FPS · 光追开（综合最佳）",
            "1440p · DLSS 质量 · 2× 超帧 · 60 FPS · 光追开（更锐利画面）",
            "1440p · DLSS 平衡 · 2× 超帧 · 60 FPS · 关闭光追（更稳帧）",
            "4K 输出 · DLSS 性能 · 2× 超帧 · 60 FPS · 无边框全屏",
            "Series S 档位 · 1440p · 关闭超帧与光追（低显存显卡推荐）",
        ],
        "console_opts": ["Xbox Series X（高画质）", "Xbox Series S（低显存）"],
        "res_opts": ["2560 × 1440 (1440p)", "1080p 渲染升频 1440p", "3840 × 2160 (4K)"],
        "disp_opts": ["无边框全屏（推荐，防缩放）", "独占全屏", "窗口模式"],
        "fps_opts": ["60 FPS（推荐）", "40 FPS", "30 FPS（原版）", "120 FPS"],
        "dlss_opts": ["平衡 Balanced（推荐）", "质量 Quality（高画质）", "性能 Performance（高帧）", "DLAA 原生抗锯齿"],
        "fg_opts": ["2x 超帧（推荐）", "3x 超帧", "4x 超帧", "5x 超帧", "6x 超帧（需支持 MVFG）", "关闭超帧"],
        "fg_type_opts": ["自动（RTX 40/50 用 DLSS）", "NVIDIA DLSS 帧生成", "AMD FSR 3 帧生成"],
        "fg_backend_opts": ["Streamline 硬件步调（推荐）", "NGX 软步调（兼容回退）"],
    },
    "en": {
        "nav_home": "Launch",
        "nav_settings": "Graphics & Settings",
        "nav_wallpapers": "Wallpapers & Theme",
        "nav_tools": "Tools & Logs",
        "next_wp": "Wallpaper ↻",
        "lang_btn": "EN / 中",
        "home_badge": "COMPAT LAYER",
        "home_sub": "Click a preset to apply instantly · Hover for details",
        "launch": "▶  Launch Game",
        "launching": "Running...",
        "home_hint": "F1/F10 Menu · F9 Overlay · Alt+Enter Fullscreen",
        "running_pid": "Running · PID {pid}",
        "exited_code": "Exited (code {code})",
        "saved": "Configuration saved",
        "reset_done": "Restored recommended defaults",
        "copied": "Launch command copied to clipboard",
        "wp_added": "Wallpaper added and applied",
        "settings_title": "Graphics & Runtime Settings",
        "sec_paths": "Executables",
        "sec_graphics": "Display, Upscaling & Frame Generation",
        "sec_switches": "Runtime Switches",
        "btn_reset": "Reset Defaults",
        "victory_exe": "VIvidia Executable",
        "game_exe": "Game Executable",
        "browse": "Browse",
        "console": "Console Profile",
        "disp": "Display Mode",
        "res": "Output Resolution",
        "fps": "Frame Rate Cap",
        "dlss": "DLSS Upscaling",
        "fg": "Frame Generation",
        "fg_type": "Frame Generator",
        "fg_backend": "FG Pacing Backend",
        "sw_autofit": "Anti-Scaling (Auto-fit display / client area)",
        "sw_rt": "Ray Tracing (disable to reduce frame drops)",
        "sw_copytop": "Copy Top Optimization (COPY_TOP)",
        "sw_objdirect": "Direct Object Writes (OBJECT_DIRECT)",
        "sw_copies_gfx": "Graphics-Queue Copies (COPIES_ON_GRAPHICS)",
        "sw_sendprep": "Early Prepared Submit (SEND_AS_PREPARED)",
        "sw_v2dedup": "Binding State Dedup (V2_BIND_DEDUP)",
        "sw_heapdirect": "Direct Heap Stripes (HEAP_DIRECT)",
        "sw_fast": "Fast First-Run Pipeline Compile",
        "sw_preload": "Full Shader Preload on Start",
        "subtab_basic": "Basic",
        "subtab_pipeline": "Pipeline & RT",
        "subtab_memory": "Memory & Copy",
        "subtab_threading": "Threads & Latency",
        "sec_pipe_gpu": "GPU Commands, Descriptors & Shader Optimizations",
        "sec_pipe_rt": "Ray Tracing (RT) CPU Optimizations",
        "sec_mem_tuning": "Memory, Texture & Copy Tuning",
        "sec_mem_switches": "Residency, Paging & Copy Switches",
        "sec_thr_tuning": "CPU Scheduling, Spin & Drop Delays",
        "sec_thr_switches": "Submit Thread, Reflex & SIMD Switches",
        "tex_detail": "Texture Detail Level (TEXTURE_DETAIL)",
        "tex_detail_opts": ["Auto (8GB VRAM Guard)", "0 · Full Detail", "1 · 1 Level Down", "2 · 2 Levels Down"],
        "copy_par_threads": "Parallel Copy Threads (COPY_PARALLEL_THREADS)",
        "copy_par_threads_opts": ["4 Threads (Default)", "2 Threads", "1 Thread"],
        "wait_spin_us": "Wait Poll Spin (WAIT_SPIN_US)",
        "wait_spin_us_opts": ["0 μs (Default Off)", "50 μs", "150 μs", "500 μs"],
        "prio_boost": "Process Wake Priority Boost (PRIORITY_BOOST)",
        "prio_boost_opts": ["Default (OS Controlled)", "keep (Preserve Wake Boost)", "off (Disable Boost)"],
        "sw_keep_drawn": "Keep Drawn Pipelines (KEEP_DRAWN_PIPELINES)",
        "sw_opt_copy_batch": "Copy Upload Batching (OPT_COPY_BATCH)",
        "sw_opt_view_mirror": "Descriptor View Mirror (OPT_VIEW_MIRROR)",
        "sw_opt_list_reuse": "Command List Reuse (OPT_LIST_REUSE)",
        "sw_opt_release_held": "Release Held Resources (OPT_RELEASE_HELD)",
        "sw_opt_skip_lists": "Skip Untouched Lists (OPT_SKIP_UNTOUCHED_LISTS)",
        "sw_fast_heap_tables": "Fast Heap Table Cache (FAST_HEAP_TABLES)",
        "sw_heapfeed_dedup": "Heapfeed Dedup (HEAPFEED_DEDUP)",
        "sw_cull_first": "Cull Chain Priority (CULL_FIRST)",
        "sw_desc_memo": "Descriptor Word Memo (DESC_MEMO)",
        "sw_desc_list_reuse": "Descriptor Content Reuse (DESC_LIST_REUSE)",
        "sw_copy_memo": "Weak Shadow Copy Memo (COPY_MEMO)",
        "sw_mips_read_pool": "Pooled Mip Read Buffers (MIPS_READ_POOL)",
        "sw_f16_native": "Native F16 Narrowing (F16_NATIVE)",
        "sw_gfx_reg_opt": "Gfx Register Opt (GFX_REG_OPT)",
        "sw_opt_rt_prebuild": "RT PrebuildInfo Cache (OPT_RT_PREBUILD_MEMO)",
        "sw_opt_rt_kept": "Reuse Kept RT Buffers (OPT_RT_KEPT_PLACE)",
        "sw_opt_rt_oneread": "Coalesced RT Header Read (OPT_RT_ONE_READ)",
        "sw_opt_rt_local": "RT Thread-Local Cache (OPT_RT_SAID_LOCAL)",
        "sw_rt_fast_read": "RT VEH Fast Read (RT_FAST_READ)",
        "sw_rt_fast_trace": "TLAS Fast Trace (RT_FAST_TRACE)",
        "sw_async_copy_sub": "Async Copy Submit (ASYNC_COPY_SUBMIT)",
        "sw_copy_parallel": "Parallel Copy Recording (COPY_PARALLEL)",
        "sw_copy_slabs": "Copy Slab Pooling (COPY_SLABS)",
        "sw_submit_thread": "Dedicated Submit Thread (SUBMIT_THREAD)",
        "sw_reflex_sleep": "Reflex Pre-Tick Sleep (REFLEX_SLEEP)",
        "sw_no_tearing": "Disable Tearing / Force Composed (NO_TEARING)",
        "sw_simd_fma": "SIMD FMA Instructions (SIMD_FMA)",
        "sw_barrier_merge": "Barrier Merging (BARRIER_MERGE)",
        "sw_aniso_16": "Force 16x Anisotropic Filtering (ANISO_16)",
        "sw_gpu_detile": "GPU Compute Detiling (GPU_DETILE)",
        "sw_batch_detile": "Batched GPU Detile Dispatch (BATCH_DETILE)",
        "sw_dstorage_barrier_prio": "DStorage Barrier Tail Boost (DSTORAGE_BARRIER_PRIO)",
        "sw_dstorage_land_protect": "Mip Landing Priority Guard (DSTORAGE_LAND_PROTECT)",
        "sw_opus_lib": "libopus 1.5.2 AVX2 Decoder (OPUS=lib)",
        "sw_frame_pacing": "Adaptive Smooth Frame Pacing (FRAME_PACING)",
        "sw_frame_waitable_timer": "High-Res Waitable Timers (FRAME_WAITABLE_TIMER)",
        "sw_reflex_cpu_auto": "Reflex CPU-Bound Auto-Pause (REFLEX_CPU_SLEEP)",
        "inflate_cache": "Inflate Texture Cache Cap (INFLATE_CACHE_MB)",
        "inflate_cache_opts": ["Auto (Recommended · 256MB on ≤8GB)", "Disabled (0 MB)", "192 MB", "256 MB", "512 MB", "768 MB"],
        "wc_keep": "WC Readback Keep Pool (WC_KEEP)",
        "wc_keep_opts": ["64 MB (Default)", "0 MB (Disabled)", "32 MB", "128 MB"],
        "cores_mode": "CPU Core Scheduling (VICTORY_CORES)",
        "cores_mode_opts": ["free (Default · Balanced)", "fast (Experimental · Aggressive)"],
        "pipeline_drop": "Idle Pipeline Drop Delay (PIPELINE_DROP_MS)",
        "pipeline_drop_opts": ["3000 ms (Longer · May Pop In)", "0 ms (Default · No Pop-In)", "5000 ms (Extended)"],
        "sw_keep_gfx": "Keep Compiled Graphics Pipelines (KEEP_GRAPHICS_PIPELINES)",
        "sw_async_res": "Async Texture Residency Paging (ASYNC_RESIDENT)",
        "sw_bufahead": "Buffer-Ahead Upload Pipelining (BUFFER_AHEAD)",
        "sw_wcdemand_fast": "Fast WC On-Demand Fallback (WCDEMAND_FAST)",
        "sw_texheap_fast": "Fast Texture Heap Lookup (TEXHEAP_FAST_SEARCH)",
        "sw_guest_read": "Fast Guest Memory Read (GUEST_READ_FAST)",
        "tips": {
            "victory": "[Function] Path to the Victory translation layer executable (victory.exe).\n[Tuning] Leave at default unless testing a custom build or swapped driver.",
            "game": "[Function] Path to the target game executable (.exe).\n[Tuning] Select your game binary; used for launch and automatic scaling checks.",
            "console": "[Function] Emulated console profile (Xbox Series X / PS5), affecting in-game prompts and console paths.\n[Tuning] Xbox Series X is recommended; switch to PS5 for DualSense glyphs or testing.",
            "disp": "[Function] Window presentation mode: Borderless or Exclusive Fullscreen.\n[Tuning] Borderless is recommended for smooth alt-tabbing and best DLSS FG compatibility.",
            "res": "[Function] Virtual console output resolution.\n[Tuning] Match your monitor for 1:1 pixel clarity; ≤1440p is strongly advised on 8 GB GPUs.",
            "fps": "[Function] Base console frame-rate cap.\n[Tuning] 60 FPS is recommended (2x FG yields 120 FPS); 120 FPS may cause frame-time dips in heavy scenes.",
            "dlss": "[Function] NVIDIA DLSS Super Resolution quality preset.\n[Tuning] Quality is recommended; step down to Balanced/Performance on 8 GB GPUs or 4K.",
            "fg": "[Function] DLSS Frame Generation multiplier.\n[Tuning] 2x for RTX 40, up to 3x/4x for RTX 50; set Off to minimize input latency.",
            "fg_type": "[Function] Frame Generation interpolation model (v2 vs v1).\n[Tuning] Keep v2 for sharper motion and fewer artifacts unless troubleshooting.",
            "fg_backend": "[Function] Frame Generation backend (Streamline or NGX).\n[Tuning] Keep Streamline; NGX can cause crashes or lower FPS on some setups.",
            "sw_autofit": "[Function] Fits output to client area and disables centering when the window is smaller.\n[Tuning] Keep ON to avoid blurry Windows scaling and broken FG pacing.",
            "sw_rt": "[Function] Enables hardware Ray Tracing reflections and global illumination.\n[Tuning] Core visual feature; only disable if 8 GB VRAM is exhausted or debugging.",
            "sw_fast": "[Function] Speeds up first-run shader/pipeline compilation (FAST_PIPELINE_WARMUP).\n[Tuning] Enable only if first launch stutters heavily; keep OFF once cached.",
            "sw_preload": "[Function] Pre-compiles known shaders before entering the world (PRELOAD_SHADERS).\n[Tuning] Eliminates first-sight stutters at the cost of longer startup wait.",
            "inflate_cache": "[Function] Caps decompressed texture staging cache (VICTORY_INFLATE_CACHE_MB).\n[Tuning] Keep Auto (caps to 256 MB on ≤8 GB GPUs to prevent VRAM spills).",
            "wc_keep": "[Function] Write-Combined readback memory pool limit (VICTORY_WC_KEEP).\n[Tuning] 64 MB is balanced; lower to 32 MB if RAM is tight or try 128 MB for heavy streaming.",
            "cores_mode": "[Function] Controls Victory worker core scheduling policy (VICTORY_CORES).\n[Tuning] 'free' is the stable default; 'fast' is aggressive and may vary by CPU.",
            "pipeline_drop": "[Function] Delay before dropping idle graphics pipelines (VICTORY_PIPELINE_DROP_MS).\n[Tuning] 5.0.0 defaults to 0 ms to eliminate 3s model pop-in; 3000/5000 ms keeps pipelines longer at the risk of delayed spawns.",
            "sw_keep_gfx": "[Function] Retains compiled graphics pipelines in memory (VICTORY_KEEP_GRAPHICS_PIPELINES).\n[Tuning] Keep ON to avoid camera-pan and area-transition shader hitches.",
            "sw_async_res": "[Function] Offloads texture residency paging to background threads (VICTORY_ASYNC_RESIDENT).\n[Tuning] Keep ON for smoother frame pacing and 8 GB VRAM spill protection.",
            "sw_bufahead": "[Function] Pipelines buffer-ahead uploads (VICTORY_BUFFER_AHEAD).\n[Tuning] Keep ON for steadier frame times; disable only when diagnosing buffer issues.",
            "sw_wcdemand_fast": "[Function] Accelerates Write-Combined on-demand fallback copies (VICTORY_WCDEMAND_FAST).\n[Tuning] Keep ON to reduce CPU/GPU synchronization stalls.",
            "sw_texheap_fast": "[Function] Uses fast free-block lookup in texture heaps (VICTORY_TEXHEAP_FAST_SEARCH).\n[Tuning] Keep ON to cut texture pool allocation overhead.",
            "sw_guest_read": "[Function] Uses optimized fast guest memory read path (VICTORY_GUEST_READ_FAST).\n[Tuning] Keep ON for higher HLE memory throughput.",
            "sw_copytop": "[Function] Dispatches top-level copies efficiently (COPY_TOP_LEVEL).\n[Tuning] Keep ON for faster resource upload throughput.",
            "sw_objdirect": "[Function] Submits host render objects directly (OBJECT_DIRECT).\n[Tuning] Keep ON to reduce CPU staging overhead.",
            "sw_copies_gfx": "[Function] Runs eligible copies on the graphics queue (COPIES_ON_GRAPHICS).\n[Tuning] Keep ON to minimize cross-queue barrier waits.",
            "sw_sendprep": "[Function] Pre-prepares and batches command submissions (SEND_AS_PREPARED).\n[Tuning] Keep ON to lower driver submission latency.",
            "sw_v2dedup": "[Function] Deduplicates redundant binding states (V2_BIND_DEDUP).\n[Tuning] Keep ON to cut redundant descriptor/state switches.",
            "sw_heapdirect": "[Function] Uses direct heap stripes for allocations (HEAP_DIRECT).\n[Tuning] Keep ON to reduce fragmentation in dense scenes.",
            "tex_detail": "[Function] Controls global texture mip detail offset (VICTORY_TEXTURE_DETAIL).\n[Tuning] Keep Auto (8 GB GPUs automatically drop 1 mip level); set 0 (Full) on high-VRAM GPUs.",
            "copy_par_threads": "[Function] Number of concurrent copy-list recording threads (VICTORY_COPY_PARALLEL_THREADS).\n[Tuning] 4 is fastest; lower to 2 on low-core-count CPUs if contention occurs.",
            "wait_spin_us": "[Function] Short busy-spin duration before blocking on single-object waits (VICTORY_WAIT_SPIN_US).\n[Tuning] 0 (Off) saves power; try 50–150 μs to trim micro-synchronization latency.",
            "prio_boost": "[Function] Controls Windows process wake priority boost (VICTORY_PRIORITY_BOOST).\n[Tuning] Default follows OS; set 'keep' if background tasks cause frame-time spikes.",
            "sw_keep_drawn": "[Function] Keeps previously drawn graphics pipelines resident (VICTORY_KEEP_DRAWN_PIPELINES).\n[Tuning] Keep ON to prevent shader recompile stutters when revisiting areas.",
            "sw_opt_copy_batch": "[Function] Coalesces adjacent copy uploads into batches (VICTORY_OPT_COPY_BATCH).\n[Tuning] Keep ON to cut driver upload overhead.",
            "sw_opt_view_mirror": "[Function] Enables descriptor view mirror fast path (VICTORY_OPT_VIEW_MIRROR).\n[Tuning] Keep ON to speed up frequent descriptor view updates.",
            "sw_opt_list_reuse": "[Function] Resets and recycles command lists (VICTORY_OPT_LIST_REUSE).\n[Tuning] Keep ON to avoid per-frame allocator churn.",
            "sw_opt_release_held": "[Function] Releases held transient resources within frame budget (VICTORY_OPT_RELEASE_HELD).\n[Tuning] Keep ON to avoid bulk destruction frame drops.",
            "sw_opt_skip_lists": "[Function] Skips re-recording untouched command lists (VICTORY_OPT_SKIP_UNTOUCHED_LISTS).\n[Tuning] Keep ON to save significant CPU recording time.",
            "sw_fast_heap_tables": "[Function] Caches `(list, heaps)` descriptor table lookups (VICTORY_FAST_HEAP_TABLES).\n[Tuning] Keep ON for draw-call-heavy scenes.",
            "sw_heapfeed_dedup": "[Function] Deduplicates redundant heapfeed writes (VICTORY_HEAPFEED_DEDUP).\n[Tuning] Keep ON to reduce descriptor write overhead.",
            "sw_cull_first": "[Function] Ensures culling chains wait for their pipelines instead of skipping (VICTORY_CULL_FIRST).\n[Tuning] Keep ON to prevent culling artifacts or flickering.",
            "sw_desc_memo": "[Function] Memoizes descriptor table words per record (VICTORY_DESC_MEMO).\n[Tuning] Keep ON (~55% hit rate) to cut redundant descriptor translation.",
            "sw_desc_list_reuse": "[Function] Reuses descriptor lists globally by content (VICTORY_DESC_LIST_REUSE).\n[Tuning] Off by default (DESC_MEMO covers most hits); try ON for extra CPU savings.",
            "sw_copy_memo": "[Function] Enables per-list weak shadow copy memo (VICTORY_COPY_MEMO).\n[Tuning] Off by default to avoid TLS overhead; try ON in copy-heavy scenes.",
            "sw_mips_read_pool": "[Function] Pools staging buffers for texture mip readbacks (VICTORY_MIPS_READ_POOL).\n[Tuning] Keep ON to cut staging allocation overhead during streaming.",
            "sw_f16_native": "[Function] Uses native 16-bit float narrowing sequences (VICTORY_F16_NATIVE).\n[Tuning] Keep ON (19–24 ops vs 43 emulated ops); disable only for debugging.",
            "sw_gfx_reg_opt": "[Function] Enables experimental graphics shader register/schedule pass (VICTORY_GFX_REG_OPT).\n[Tuning] Off by default for stability; toggle ON to benchmark.",
            "sw_opt_rt_prebuild": "[Function] Caches RT acceleration structure prebuild sizes (VICTORY_OPT_RT_PREBUILD_MEMO).\n[Tuning] Keep ON to avoid repeated driver queries.",
            "sw_opt_rt_kept": "[Function] Reuses standing RT acceleration structure buffers (VICTORY_OPT_RT_KEPT_PLACE).\n[Tuning] Keep ON to reduce RT memory churn.",
            "sw_opt_rt_oneread": "[Function] Coalesces RT header and geometry descriptor reads (VICTORY_OPT_RT_ONE_READ).\n[Tuning] Keep ON to cut memory read round-trips.",
            "sw_opt_rt_local": "[Function] Uses per-thread local cache for RT walks (VICTORY_OPT_RT_SAID_LOCAL).\n[Tuning] Keep ON to reduce lock contention.",
            "sw_rt_fast_read": "[Function] Uses VEH-protected fast memory read for RT geometry (VICTORY_RT_FAST_READ).\n[Tuning] Keep ON for faster RT build throughput.",
            "sw_rt_fast_trace": "[Function] Promotes TLAS fast-trace handling (VICTORY_RT_FAST_TRACE).\n[Tuning] Keep ON to lower RT CPU preparation cost.",
            "sw_async_copy_sub": "[Function] Submits copy uploads asynchronously on the copy queue (VICTORY_ASYNC_COPY_SUBMIT).\n[Tuning] Keep ON to avoid stalling the graphics queue.",
            "sw_copy_parallel": "[Function] Records copy command lists concurrently across threads (VICTORY_COPY_PARALLEL).\n[Tuning] Keep ON for faster asset streaming and world transitions.",
            "sw_copy_slabs": "[Function] Pools small uploads into copy slabs (VICTORY_COPY_SLABS).\n[Tuning] Keep ON to reduce allocation overhead and fragmentation.",
            "sw_submit_thread": "[Function] Offloads GPU queue submissions to a dedicated thread (VICTORY_SUBMIT_THREAD).\n[Tuning] Keep ON to free the main render thread.",
            "sw_reflex_sleep": "[Function] Invokes Reflex pre-tick CPU sleep (VICTORY_REFLEX_SLEEP).\n[Tuning] Keep ON for lowest latency; set OFF if FG pacing feels capped (keeps PCL markers).",
            "sw_no_tearing": "[Function] Disables DXGI ALLOW_TEARING and forces composed borderless presentation (VICTORY_NO_TEARING).\n[Tuning] Off by default for lowest latency & VRR; enable only if Alt+Enter causes No Signal or tearing issues.",
            "sw_simd_fma": "[Function] Enables FMA instructions in SIMD audio/math kernels (VICTORY_SIMD_FMA).\n[Tuning] Off by default for bit-exactness; enable on AVX2/FMA CPUs for slightly higher throughput.",
            "sw_barrier_merge": "[Function] Merges redundant D3D12 resource barriers at the same sync point with access union (VICTORY_BARRIER_MERGE).\n[Tuning] Default ON to reduce driver barrier overhead; disable only if debugging sync glitches.",
            "sw_aniso_16": "[Function] Forces 16x anisotropic filtering on eligible static samplers (VICTORY_ANISO_16).\n[Tuning] Default ON for crisp oblique ground/road textures at near-zero RTX cost.",
            "sw_gpu_detile": "[Function] Offloads BC1–BC7 mip detiling to a GPU compute shader with a 16 MiB scratch pool (VICTORY_GPU_DETILE).\n[Tuning] Default ON to cut driving CPU spikes; high-core-count CPUs (e.g. i9-13900K) can toggle OFF to compare peak FPS vs CPU detiling.",
            "sw_batch_detile": "[Function] Batches GPU detile dispatches per wave down to 3 barriers (VICTORY_BATCH_DETILE).\n[Tuning] Default ON (requires GPU_DETILE) to cut barrier transitions.",
            "sw_dstorage_barrier_prio": "[Function] Prioritizes the tail of realtime DirectStorage barriers polled >50 ms (VICTORY_DSTORAGE_BARRIER_PRIO).\n[Tuning] Default ON to shorten streaming tail latency while moving fast.",
            "sw_dstorage_land_protect": "[Function] Briefly raises priority on worker 0 during synchronous mip landing (VICTORY_DSTORAGE_LAND_PROTECT).\n[Tuning] Default ON to prevent mip uploads from being preempted under heavy CPU load.",
            "sw_opus_lib": "[Function] Uses libopus 1.5.2 with runtime AVX2/FMA SILK dispatch (VICTORY_OPUS=lib).\n[Tuning] Default ON to cut multi-stream audio CPU cost; OFF falls back to pure-Rust opus-pure.",
            "sw_frame_pacing": "[Function] Adaptive blocking-flip frame pacing controller (VICTORY_FRAME_PACING).\n[Tuning] Default ON; automatically yields while native or Streamline FG is active.",
            "sw_frame_waitable_timer": "[Function] Per-thread Windows high-resolution waitable timer with 600 us spin tail (VICTORY_FRAME_WAITABLE_TIMER).\n[Tuning] Default ON to eliminate coarse Sleep overshoot jitter.",
            "sw_reflex_cpu_auto": "[Function] Automatically pauses raw NVAPI Reflex sleep during CPU-bound stretches (VICTORY_REFLEX_CPU_SLEEP=auto).\n[Tuning] Default ON (keeps Streamline FG markers/sleep intact); OFF forces always.",
        },
        "wp_title": "Wallpaper Gallery & Dynamic Theme",
        "wp_badge": "Accent",
        "wp_add": "+ Add Image",
        "wp_folder": "Open Folder",
        "wp_count": "{n} wallpapers · Adaptive accent extraction",
        "tools_title": "Tools, Logs & Advanced CLI",
        "btn_logs": "Open Logs Folder",
        "btn_saves": "Open Saves Folder",
        "btn_zip": "Bundle Logs",
        "btn_save": "Save Config",
        "btn_disclaimer": "View Disclaimer",
        "btn_copy_cmd": "Copy Command",
        "vram_guard_title": "Limited GPU VRAM Detected (Auto Optimization)",
        "vram_guard_msg": (
            "Detected {vram_gb:.1f} GB VRAM ({gpu}, under 10 GB).\n\n"
            "To prevent VRAM exhaustion, severe stuttering, or crashes while keeping full Ray Tracing enabled, "
            "VIvidia will automatically enable mid-range GPU optimizations and slightly lower streaming texture detail "
            "(32 MB texture heaps, 4,000 MB streaming pool, WDDM spill guard, and 1-band texture mip drop — "
            "virtually unnoticeable in gameplay)."
        ),
        "vram_guard_badge": "Mid-Range VRAM Guard",
        "vram_guard_ok": "Got it",
        "fps120_badge": "Frame Rate Cap Notice",
        "fps120_title": "120 FPS Cap May Cause Frame-Time Dips",
        "fps120_msg": (
            "Selecting a 120 FPS cap can cause frame-time dips or Frame Generation pacing stalls in some scenes.\n\n"
            "A 60 FPS cap is recommended (outputs a smooth 120 FPS with 2x Frame Gen), "
            "though you can still keep 120 FPS if you prefer."
        ),
        "fps120_use60": "Switch to 60 FPS (Recommended)",
        "fps120_keep120": "Keep 120 FPS",
        "disc_title": "VIvidia Important Disclaimer",
        "disc_hint": "Please scroll through and read all terms below before continuing.",
        "disc_progress": "Read {pct}%",
        "disc_unlocked": "All terms viewed · Ready to continue",
        "disc_agree": "I Have Read and Agree to All Terms",
        "disc_decline": "Decline & Exit",
        "disc_close": "Back to Launcher",
        "extra_lbl": "Extra Arguments (optional, e.g. --set VICTORY_X=1)",
        "preview_lbl": "Launch Command Preview",
        "scale_exact": "1:1 Pixel-Exact ({sw}×{sh} {mode})",
        "scale_fit": "Window Anti-Scaling Active ({fw}×{fh})",
        "scale_warn": "Output exceeds client area; scaling may hurt FG",
        "mode_borderless": "Borderless",
        "mode_fullscreen": "Fullscreen",
        "rt_on": "RT On",
        "rt_off": "RT Off",
        "fg_off": "FG Off",
        "fg_x": "{fg}× FG",
        "wp_active": "ACTIVE",
        "hw_ready": "Ready · Click Launch to Play",
        "err_save_title": "Save Failed",
        "err_save_msg": "Could not save configuration to {path}:\n{exc}",
        "err_no_victory_title": "victory.exe Not Found",
        "err_no_victory_msg": "Invalid path:\n{path}",
        "err_no_game_title": "Missing Game Executable",
        "err_no_game_msg": "Please select the game executable (.exe) in Graphics & Settings first.",
        "err_launch_title": "Launch Failed",
        "err_param": "Argument error: {exc}",
        "nv_heap_title": "NVIDIA Shader Heap Still at Default 512 MiB",
        "nv_heap_msg": (
            "Your NVIDIA driver Shader Heap is still at the default 512 MiB, which can cause 0x887A0005 Device Lost crashes after a few minutes.\n\n"
            "Click Yes to elevate and set it to 2048 MiB now (recommended, then click Launch again);\n"
            "Click No to skip and launch anyway."
        ),
        "info_zip_title": "Bundle Logs",
        "dlg_wp": "Select Wallpaper Image",
        "dlg_victory": "Select victory.exe",
        "dlg_game": "Select Game Executable (.exe)",
        "presets": ["Balanced", "Quality", "High FPS", "4K Mode", "Low VRAM"],
        "preset_descs": [
            "1440p · DLSS Balanced · 2× FG · 60 FPS · RT On (Recommended)",
            "1440p · DLSS Quality · 2× FG · 60 FPS · RT On (Sharper visuals)",
            "1440p · DLSS Balanced · 2× FG · 60 FPS · RT Off (Higher stability)",
            "4K Output · DLSS Performance · 2× FG · 60 FPS · Borderless",
            "Series S Profile · 1440p · FG & RT Off (Low VRAM GPUs)",
        ],
        "console_opts": ["Xbox Series X (High Quality)", "Xbox Series S (Low VRAM)"],
        "res_opts": ["2560 × 1440 (1440p)", "1080p Upscaled to 1440p", "3840 × 2160 (4K)"],
        "disp_opts": ["Borderless Fullscreen (Recommended)", "Exclusive Fullscreen", "Windowed"],
        "fps_opts": ["60 FPS (Recommended)", "40 FPS", "30 FPS (Stock)", "120 FPS"],
        "dlss_opts": ["Balanced (Recommended)", "Quality (Sharper)", "Performance (Faster)", "DLAA (Native AA)"],
        "fg_opts": ["2x FG (Recommended)", "3x FG", "4x FG", "5x FG", "6x FG (MVFG)", "Off"],
        "fg_type_opts": ["Auto (DLSS on RTX 40/50)", "NVIDIA DLSS Frame Gen", "AMD FSR 3 Frame Gen"],
        "fg_backend_opts": ["Streamline Hardware Pacing (Recommended)", "NGX Software Pacing (Fallback)"],
    },
}


PRESETS = [
    ("推荐平衡", {
        "console": "series-x", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "balanced", "framegen": "2", "fg_type": "auto", "ray_tracing": True, "copy_top": True,
        "object_direct": True, "copies_on_graphics": True, "send_as_prepared": True, "v2_bind_dedup": True, "heap_direct": True,
    }),
    ("画质优先", {
        "console": "series-x", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "quality", "framegen": "2", "fg_type": "auto", "ray_tracing": True, "copy_top": True,
        "object_direct": True, "copies_on_graphics": True, "send_as_prepared": True, "v2_bind_dedup": True, "heap_direct": True,
    }),
    ("高帧流畅", {
        "console": "series-x", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "balanced", "framegen": "2", "fg_type": "auto", "ray_tracing": False, "copy_top": True,
        "object_direct": True, "copies_on_graphics": True, "send_as_prepared": True, "v2_bind_dedup": True, "heap_direct": True,
    }),
    ("4K 体验", {
        "console": "series-x", "resolution": "4k", "display_mode": "borderless",
        "fps": "60", "dlss": "performance", "framegen": "2", "fg_type": "auto", "ray_tracing": True, "copy_top": True,
        "object_direct": True, "copies_on_graphics": True, "send_as_prepared": True, "v2_bind_dedup": True, "heap_direct": True,
    }),
    ("省显存模式", {
        "console": "series-s", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "balanced", "framegen": "off", "fg_type": "auto", "ray_tracing": False, "copy_top": True,
        "object_direct": True, "copies_on_graphics": True, "send_as_prepared": True, "v2_bind_dedup": True, "heap_direct": True,
    }),
]


CONSOLE_MAP = [("Xbox Series X", "series-x"), ("Xbox Series S", "series-s")]
RES_MAP = [("1440p", "1440"), ("1080→1440p", "1080to1440"), ("4K", "4k")]
DISP_MAP = [("borderless", "borderless"), ("fullscreen", "fullscreen"), ("windowed", "windowed")]
FPS_MAP = [("60", "60"), ("40", "40"), ("30", "30"), ("120", "120")]
DLSS_MAP = [("balanced", "balanced"), ("quality", "quality"), ("performance", "performance"), ("dlaa", "dlaa")]
FG_MAP = [("2", "2"), ("3", "3"), ("4", "4"), ("5", "5"), ("6", "6"), ("off", "off")]
FG_TYPE_MAP = [("auto", "auto"), ("dlss", "dlss"), ("fsr", "fsr")]
FG_BACKEND_MAP = [("streamline", "streamline"), ("ngx", "ngx")]
INFLATE_CACHE_MAP = [
    ("auto", "auto"),
    ("0", "0"),
    ("192", "192"),
    ("256", "256"),
    ("512", "512"),
    ("768", "768"),
]
WC_KEEP_MAP = [("64", "64"), ("0", "0"), ("32", "32"), ("128", "128")]
CORES_MODE_MAP = [("free", "free"), ("fast", "fast")]
PIPELINE_DROP_MAP = [("3000", "3000"), ("0", "0"), ("5000", "5000")]
TEX_DETAIL_MAP = [("auto", "auto"), ("0", "0"), ("1", "1"), ("2", "2")]
COPY_PAR_THREADS_MAP = [("4", "4"), ("2", "2"), ("1", "1")]
WAIT_SPIN_MAP = [("0", "0"), ("50", "50"), ("150", "150"), ("500", "500")]
PRIO_BOOST_MAP = [("default", "default"), ("keep", "keep"), ("off", "off")]


def get_work_area() -> tuple[int, int, int, int]:
    try:
        work = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0):
            return (int(work.left), int(work.top), int(work.right - work.left), int(work.bottom - work.top))
    except Exception:
        pass
    return (0, 0, 1920, 1040)


def get_screen_and_window_limits() -> tuple[tuple[int, int], tuple[int, int]]:
    try:
        user32 = ctypes.windll.user32
        sw, sh = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
        work = wintypes.RECT()
        if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0):
            ww, wh = max(640, int(work.right - work.left)), max(480, int(work.bottom - work.top))
        else:
            ww, wh = sw, sh
        adj = wintypes.RECT(0, 0, 1280, 720)
        if user32.AdjustWindowRectEx(ctypes.byref(adj), 0x00CF0000, False, 0):
            cw, ch = max(0, int((adj.right - adj.left) - 1280)), max(0, int((adj.bottom - adj.top) - 720))
        else:
            cw, ch = 16, 39
        return (sw, sh), (max(640, min(sw, ww - cw)), max(480, min(sh, wh - ch)))
    except Exception:
        return (2560, 1440), (2544, 1371)


def target_output_size(res: str) -> tuple[int, int]:
    return (3840, 2160) if res == "4k" else (2560, 1440)


def build_command(cfg: dict) -> list[str]:
    victory_exe = cfg["victory_exe"].strip()
    game_exe = cfg["game_exe"].strip()
    cmd = [victory_exe, "play"]
    if game_exe:
        cmd.append(game_exe)
    if cfg.get("console") == "series-s":
        cmd.append("--series-s")
    res = cfg.get("resolution", "1440")
    cmd.extend(["--res", res, "--dlss", cfg.get("dlss", "balanced")])

    fg = cfg.get("framegen", "2")
    if fg != "off" and cfg.get("dlss", "balanced") != "off":
        fg_type = cfg.get("fg_type", "auto")
        cmd.extend(["--framegen", str(fg), "--fg-type", fg_type])
        if fg_type in ("auto", "dlss"):
            fg_backend = cfg.get("fg_backend", "streamline")
            if fg_backend in ("streamline", "ngx"):
                cmd.extend(["--set", f"VICTORY_FG_BACKEND={fg_backend}"])

    cmd.extend(["--fps", str(cfg.get("fps", "60"))])

    dm = cfg.get("display_mode", "borderless")
    if dm:
        cmd.extend(["--set", f"VICTORY_DISPLAY_MODE={dm}"])
    if dm in ("borderless", "fullscreen"):
        cmd.extend(["--set", "VICTORY_BORDERLESS_EXACT=1"])
    elif dm == "windowed" and cfg.get("auto_fit_window", True):
        _, (max_cw, max_ch) = get_screen_and_window_limits()
        tw, th = target_output_size(res)
        fw, fh = min(tw, max_cw), min(th, max_ch)
        if (fw, fh) != (tw, th):
            cmd.extend(["--set", f"VICTORY_RESOLUTION={fw}x{fh}"])

    if not cfg.get("ray_tracing", True):
        cmd.extend(["--set", "VICTORY_RT=0"])
    extra = cfg.get("extra_args", "").strip()
    if cfg.get("copy_top", True):
        cmd.extend(["--set", "VICTORY_COPY_TOP=1"])
    for key, env_name in (
        ("object_direct", "VICTORY_OBJECT_DIRECT"),
        ("copies_on_graphics", "VICTORY_COPIES_ON_GRAPHICS"),
        ("send_as_prepared", "VICTORY_SEND_AS_PREPARED"),
        ("v2_bind_dedup", "VICTORY_V2_BIND_DEDUP"),
        ("heap_direct", "VICTORY_HEAP_DIRECT"),
    ):
        if env_name not in extra:
            val = "1" if cfg.get(key, True) else "0"
            cmd.extend(["--set", f"{env_name}={val}"])
    for cfg_key, env_name in (
        ("keep_gfx_pipelines", "VICTORY_KEEP_GRAPHICS_PIPELINES"),
        ("async_resident", "VICTORY_ASYNC_RESIDENT"),
        ("bufahead", "VICTORY_BUFFER_AHEAD"),
        ("wcdemand_fast", "VICTORY_WCDEMAND_FAST"),
        ("texheap_fast_search", "VICTORY_TEXHEAP_FAST_SEARCH"),
        ("guest_read_fast", "VICTORY_GUEST_READ_FAST"),
    ):
        if env_name not in extra:
            val = "1" if cfg.get(cfg_key, True) else "0"
            cmd.extend(["--set", f"{env_name}={val}"])

    inflate_val = str(cfg.get("inflate_cache_mb", "auto"))
    if inflate_val != "auto" and "VICTORY_INFLATE_CACHE_MB" not in extra:
        cmd.extend(["--set", f"VICTORY_INFLATE_CACHE_MB={inflate_val}"])

    wc_keep_val = str(cfg.get("wc_keep_mb", "64"))
    if wc_keep_val != "64" and "VICTORY_WC_KEEP" not in extra:
        cmd.extend(["--set", f"VICTORY_WC_KEEP={wc_keep_val}"])

    cores_val = str(cfg.get("cores_mode", "free"))
    if cores_val == "fast" and "VICTORY_CORES" not in extra:
        cmd.extend(["--set", "VICTORY_CORES=fast"])

    pdrop_val = str(cfg.get("pipeline_drop_ms", "0"))
    if pdrop_val != "0" and "VICTORY_PIPELINE_DROP_MS" not in extra:
        cmd.extend(["--set", f"VICTORY_PIPELINE_DROP_MS={pdrop_val}"])

    tex_detail_val = str(cfg.get("tex_detail", "auto"))
    if tex_detail_val != "auto" and "VICTORY_TEXTURE_DETAIL" not in extra:
        cmd.extend(["--set", f"VICTORY_TEXTURE_DETAIL={tex_detail_val}"])

    copy_threads_val = str(cfg.get("copy_par_threads", "4"))
    if copy_threads_val != "4" and "VICTORY_COPY_PARALLEL_THREADS" not in extra:
        cmd.extend(["--set", f"VICTORY_COPY_PARALLEL_THREADS={copy_threads_val}"])

    wait_spin_val = str(cfg.get("wait_spin_us", "0"))
    if wait_spin_val != "0" and "VICTORY_WAIT_SPIN_US" not in extra:
        cmd.extend(["--set", f"VICTORY_WAIT_SPIN_US={wait_spin_val}"])

    prio_boost_val = str(cfg.get("prio_boost", "default"))
    if prio_boost_val != "default" and "VICTORY_PRIORITY_BOOST" not in extra:
        cmd.extend(["--set", f"VICTORY_PRIORITY_BOOST={prio_boost_val}"])

    for cfg_key, env_name, default_on in (
        ("keep_drawn_pipelines", "VICTORY_KEEP_DRAWN_PIPELINES", True),
        ("opt_copy_batch", "VICTORY_OPT_COPY_BATCH", True),
        ("opt_view_mirror", "VICTORY_OPT_VIEW_MIRROR", True),
        ("opt_list_reuse", "VICTORY_OPT_LIST_REUSE", True),
        ("opt_release_held", "VICTORY_OPT_RELEASE_HELD", True),
        ("opt_skip_untouched_lists", "VICTORY_OPT_SKIP_UNTOUCHED_LISTS", True),
        ("fast_heap_tables", "VICTORY_FAST_HEAP_TABLES", True),
        ("heapfeed_dedup", "VICTORY_HEAPFEED_DEDUP", True),
        ("cull_first", "VICTORY_CULL_FIRST", True),
        ("desc_memo", "VICTORY_DESC_MEMO", True),
        ("desc_list_reuse", "VICTORY_DESC_LIST_REUSE", False),
        ("copy_memo", "VICTORY_COPY_MEMO", False),
        ("mips_read_pool", "VICTORY_MIPS_READ_POOL", True),
        ("f16_native", "VICTORY_F16_NATIVE", True),
        ("gfx_reg_opt", "VICTORY_GFX_REG_OPT", False),
        ("opt_rt_prebuild", "VICTORY_OPT_RT_PREBUILD_MEMO", True),
        ("opt_rt_kept", "VICTORY_OPT_RT_KEPT_PLACE", True),
        ("opt_rt_oneread", "VICTORY_OPT_RT_ONE_READ", True),
        ("opt_rt_local", "VICTORY_OPT_RT_SAID_LOCAL", True),
        ("rt_fast_read", "VICTORY_RT_FAST_READ", True),
        ("rt_fast_trace", "VICTORY_RT_FAST_TRACE", True),
        ("async_copy_submit", "VICTORY_ASYNC_COPY_SUBMIT", True),
        ("copy_parallel", "VICTORY_COPY_PARALLEL", True),
        ("copy_slabs", "VICTORY_COPY_SLABS", True),
        ("submit_thread", "VICTORY_SUBMIT_THREAD", True),
        ("reflex_sleep", "VICTORY_REFLEX_SLEEP", True),
        ("no_tearing", "VICTORY_NO_TEARING", False),
        ("simd_fma", "VICTORY_SIMD_FMA", False),
        ("barrier_merge", "VICTORY_BARRIER_MERGE", True),
        ("aniso_16", "VICTORY_ANISO_16", True),
        ("gpu_detile", "VICTORY_GPU_DETILE", True),
        ("batch_detile", "VICTORY_BATCH_DETILE", True),
        ("dstorage_barrier_prio", "VICTORY_DSTORAGE_BARRIER_PRIO", True),
        ("dstorage_land_protect", "VICTORY_DSTORAGE_LAND_PROTECT", True),
        ("frame_pacing", "VICTORY_FRAME_PACING", True),
        ("frame_waitable_timer", "VICTORY_FRAME_WAITABLE_TIMER", True),
    ):
        cur = bool(cfg.get(cfg_key, default_on))
        if cur != default_on and env_name not in extra:
            cmd.extend(["--set", f"{env_name}={'1' if cur else '0'}"])

    if not cfg.get("opus_lib", True) and "VICTORY_OPUS" not in extra:
        cmd.extend(["--set", "VICTORY_OPUS=pure"])
    if not cfg.get("reflex_cpu_auto", True) and "VICTORY_REFLEX_CPU_SLEEP" not in extra:
        cmd.extend(["--set", "VICTORY_REFLEX_CPU_SLEEP=always"])

    for env_name in (
        "VICTORY_TIER_STAGE2",
        "VICTORY_TIER_STAGE3",
        "VICTORY_TIER_STAGE4",
        "VICTORY_TIER_STAGE5",
        "VICTORY_EARLY_DEPTH_RECOVER",
    ):
        if env_name not in extra:
            cmd.extend(["--set", f"{env_name}=1"])
    if cfg.get("fast_warmup", False):
        cmd.extend(["--set", "VICTORY_PIPELINE_HOLD_PRIORITY=normal"])
    if cfg.get("preload", False):
        cmd.append("--preload")

    if extra:
        cmd.extend(shlex.split(extra, posix=False))
    return cmd


_MASK_CACHE: dict[tuple[int, int, int], Image.Image] = {}
_ICON_CACHE: dict[tuple[int, int, str], Image.Image] = {}
_SHADOW_TEMPLATE: Image.Image | None = None
_SHADOW_CACHE: dict[tuple[int, int], ImageTk.PhotoImage] = {}


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _rounded_mask(w: int, h: int, r: int) -> Image.Image:
    w, h = max(2, int(w)), max(2, int(h))
    r = max(0, min(int(r), w // 2, h // 2))
    key = (w, h, r)
    mask = _MASK_CACHE.get(key)
    if mask is None:
        if len(_MASK_CACHE) > 300:
            _MASK_CACHE.clear()
        if r == 0:
            mask = Image.new("L", (w, h), 255)
        else:
            ss = 4
            big = Image.new("L", (w * ss, h * ss), 0)
            ImageDraw.Draw(big).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=r * ss, fill=255)
            mask = big.resize((w, h), Image.Resampling.LANCZOS)
        _MASK_CACHE[key] = mask
    return mask


def pill_image(w: int, h: int, r: int, rgba: tuple[int, int, int, int]) -> Image.Image:
    mask = _rounded_mask(w, h, r)
    if rgba[3] < 255:
        mask = mask.point(lambda p, f=rgba[3]: p * f // 255)
    img = Image.new("RGBA", mask.size, (rgba[0], rgba[1], rgba[2], 255))
    img.putalpha(mask)
    return img


def pill_gradient_image(w: int, h: int, r: int, c1: tuple[int, int, int], c2: tuple[int, int, int]) -> Image.Image:
    mask = _rounded_mask(w, h, r)
    grad = Image.new("RGB", (2, 1))
    grad.putpixel((0, 0), c1)
    grad.putpixel((1, 0), c2)
    img = grad.resize(mask.size, Image.Resampling.BILINEAR).convert("RGBA")
    img.putalpha(mask)
    return img


def get_card_shadow(w: int, h: int, pad: int = 18) -> ImageTk.PhotoImage:
    """柔和深邃的悬浮投影，让干净的黑曜石卡片轻盈浮于壁纸之上。"""
    global _SHADOW_TEMPLATE
    sw, sh = max(24, int(w + pad * 2)), max(24, int(h + pad * 2))
    key = (sw, sh)
    ph = _SHADOW_CACHE.get(key)
    if ph is not None:
        return ph
    if len(_SHADOW_CACHE) > 32:
        _SHADOW_CACHE.clear()
    if _SHADOW_TEMPLATE is None:
        tpl = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
        ImageDraw.Draw(tpl).rectangle((12, 12, 83, 83), fill=(0, 0, 0, 155))
        _SHADOW_TEMPLATE = tpl.filter(ImageFilter.GaussianBlur(7))
    ph = ImageTk.PhotoImage(_SHADOW_TEMPLATE.resize((sw, sh), Image.Resampling.BILINEAR))
    _SHADOW_CACHE[key] = ph
    return ph


def _icon_mask(w: int, h: int, icon: str) -> Image.Image:
    key = (w, h, icon)
    mask = _ICON_CACHE.get(key)
    if mask is None:
        ss = 4
        big = Image.new("L", (w * ss, h * ss), 0)
        d = ImageDraw.Draw(big)
        cx, cy, s, lw = w * ss / 2, h * ss / 2, 5.0 * ss, int(1.7 * ss)
        if icon == "close":
            d.line((cx - s, cy - s, cx + s, cy + s), fill=255, width=lw)
            d.line((cx - s, cy + s, cx + s, cy - s), fill=255, width=lw)
        else:
            d.line((cx - s, cy, cx + s, cy), fill=255, width=lw)
        mask = big.resize((w, h), Image.Resampling.LANCZOS)
        _ICON_CACHE[key] = mask
    return mask


def _smooth_smoked_glass(region: Image.Image, opacity: float = 0.84, sat: float = 0.65) -> Image.Image:
    """
    极净黑曜石烟熏玻璃：
    降采样 1/4 后强高斯模糊（等效 ~36px 丝滑散景，彻底消除杂乱脏色块）+
    轻降饱和度 + 高比例纯净中性黑蓝压底，只透出极柔和干净的氛围光晕。
    """
    cw, ch = region.size
    sw = max(4, cw // 4)
    sh = max(4, ch // 4)
    soft = region.resize((sw, sh), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(9))
    soft = soft.resize((cw, ch), Image.Resampling.BILINEAR)
    soft = ImageEnhance.Color(soft).enhance(sat)
    base_rgb = hex_to_rgb(SURFACE_BG)
    return Image.blend(soft, Image.new("RGB", (cw, ch), base_rgb), opacity)


def bake_backdrop(img: Image.Image) -> Image.Image:
    """为壁纸烘焙克制的上下渐变暗角与极净烟熏黑顶栏。"""
    w, h = img.size
    out = img.copy()

    # 极克制的上下渐变暗角，保留壁纸原本的清澈通透
    grad_h = min(h, 256)
    alpha_strip = Image.new("L", (1, grad_h), 0)
    apx = alpha_strip.load()
    for y in range(grad_h):
        ny = y / max(1, grad_h - 1)
        top_a = max(0.0, 1.0 - ny / 0.14) ** 2.0 * 92.0
        bot_a = max(0.0, (ny - 0.62) / 0.38) ** 1.8 * 106.0
        apx[0, y] = int(min(130, max(top_a, bot_a)))
    vignette_mask = alpha_strip.resize((w, h), Image.Resampling.BILINEAR)
    out.paste((6, 8, 13), (0, 0, w, h), vignette_mask)

    # 极净烟熏黑顶栏（零脏斑、1px 极细冷白微光边）
    x0, y0, x1, y1 = 14, 10, w - 14, 62
    bw, bh = x1 - x0, y1 - y0
    if bw >= 200 and h >= 80:
        region = _smooth_smoked_glass(out.crop((x0, y0, x1, y1)), opacity=0.84, sat=0.60)
        out.paste(region, (x0, y0))
        ring = Image.new("L", (bw, bh), 0)
        rd = ImageDraw.Draw(ring)
        rd.rectangle((0, 0, bw - 1, bh - 1), outline=26, width=1)
        rd.line((1, 0, bw - 2, 0), fill=42, width=1)
        out.paste((255, 255, 255), (x0, y0, x1, y1), ring)
    return out


def bake_smoked_crop(bg: Image.Image, x: int, y: int, w: int, h: int) -> tuple[Image.Image, str]:
    """裁剪壁纸对应区域生成极净烟熏黑玻璃底图（无发灰白雾、无泥色混染、极细冷光边）。"""
    bw, bh = bg.size
    x0 = max(0, min(bw - 2, int(x)))
    y0 = max(0, min(bh - 2, int(y)))
    x1 = max(x0 + 2, min(bw, x0 + int(w)))
    y1 = max(y0 + 2, min(bh, y0 + int(h)))
    cw, ch = x1 - x0, y1 - y0

    glass = _smooth_smoked_glass(bg.crop((x0, y0, x1, y1)), opacity=0.84, sat=0.62)

    # 极克制的 1px 顶部微光折射边（彻底不泛白、不发灰）
    edge = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(edge).line((0, 0, cw - 1, 0), fill=28, width=1)
    glass.paste((255, 255, 255), (0, 0, cw, ch), edge)

    avg = glass.resize((1, 1), Image.Resampling.BILINEAR).getpixel((0, 0))
    return glass, rgb_to_hex((int(avg[0]), int(avg[1]), int(avg[2])))


class FrostedPanel(tk.Canvas):
    """基于 Canvas 的极净烟熏玻璃悬浮卡片：文字直接绘制在干净底板上，边缘利落无割裂。"""

    def __init__(
        self,
        master,
        border_color: str = BORDER_SUBTLE,
        bg: str = SURFACE_BG,
        padx: int = 20,
        pady: int = 16,
    ) -> None:
        super().__init__(master, bg=bg, highlightthickness=1, highlightbackground=border_color, bd=0)
        self.padx = padx
        self.pady = pady
        self._bg_photo: ImageTk.PhotoImage | None = None
        self._bg_item = self.create_image(0, 0, anchor="nw", tags="frosted_bg")
        self._frosted_pil: Image.Image | None = None
        self._frosted_sig: tuple[int, str] | None = None
        self._defer_backdrop = False
        self._local_tint = bg
        self._backdrop_widgets: list[tuple[tk.Widget, int, int, int, int]] = []
        self._layout_fn = None

    def set_layout_fn(self, fn) -> None:
        self._layout_fn = fn

    def clear_backdrops(self) -> None:
        self._backdrop_widgets.clear()

    def register_backdrop(self, widget: tk.Widget, x: int, y: int, w: int, h: int) -> None:
        self._backdrop_widgets.append((widget, int(x), int(y), int(w), int(h)))
        if not self._defer_backdrop and self._frosted_pil is not None and hasattr(widget, "set_backdrop"):
            self._apply_widget_backdrop(widget, int(x), int(y), int(w), int(h))

    def bind_var(self, item_id: int, var: tk.StringVar) -> None:
        def _sync(*_args) -> None:
            if self.winfo_exists():
                try:
                    self.itemconfigure(item_id, text=var.get())
                except Exception:
                    pass

        _sync()
        var.trace_add("write", _sync)

    def reset(self) -> None:
        for ch in self.winfo_children():
            ch.destroy()
        self.delete("all")
        self._bg_item = self.create_image(0, 0, anchor="nw", tags="frosted_bg")
        self._backdrop_widgets.clear()

    def _apply_widget_backdrop(self, widget: tk.Widget, wx: int, wy: int, ww: int, wh: int) -> None:
        if self._frosted_pil is None or not widget.winfo_exists():
            return
        crop_key = (id(self._frosted_pil), wx, wy, ww, wh)
        if getattr(widget, "_last_crop_key", None) == crop_key:
            return
        fw, fh = self._frosted_pil.size
        x0 = max(0, min(fw - 2, wx))
        y0 = max(0, min(fh - 2, wy))
        x1 = max(x0 + 2, min(fw, wx + ww))
        y1 = max(y0 + 2, min(fh, wy + wh))
        crop = self._frosted_pil.crop((x0, y0, x1, y1))
        widget._last_crop_key = crop_key  # type: ignore[attr-defined]
        widget.set_backdrop(crop)  # type: ignore[attr-defined]

    def set_frosted(self, frosted: Image.Image, local_tint: str) -> None:
        sig = (id(frosted), local_tint)
        self._frosted_pil = frosted
        if self._frosted_sig != sig:
            self._frosted_sig = sig
            self._local_tint = local_tint
            self._bg_photo = ImageTk.PhotoImage(frosted)
            self.itemconfigure(self._bg_item, image=self._bg_photo)
            self.tag_lower(self._bg_item)
            self.configure(bg=local_tint)
        for widget, wx, wy, ww, wh in self._backdrop_widgets:
            if hasattr(widget, "set_backdrop"):
                self._apply_widget_backdrop(widget, wx, wy, ww, wh)


class InfoTooltip:
    """平滑悬浮提示卡片：单实例复用、延迟防抖、屏幕边缘自适应，无闪烁。"""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._win: tk.Toplevel | None = None
        self._title_lbl: tk.Label | None = None
        self._body_lbl: tk.Label | None = None
        self._show_job: str | None = None
        self._hide_job: str | None = None
        self._active_key: str | None = None
        self._visible = False

    def _ensure_window(self, accent: str) -> None:
        if self._win is not None and self._win.winfo_exists():
            if self._title_lbl is not None:
                self._title_lbl.configure(fg=accent)
            return
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        win.configure(bg=BORDER_SUBTLE)
        inner = tk.Frame(win, bg="#0F172A", padx=12, pady=9)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self._title_lbl = tk.Label(
            inner,
            text="",
            bg="#0F172A",
            fg=accent,
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self._title_lbl.pack(fill="x", anchor="w", pady=(0, 4))
        self._body_lbl = tk.Label(
            inner,
            text="",
            bg="#0F172A",
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self._body_lbl.pack(fill="x", anchor="w")
        self._win = win

    def schedule_show(self, key: str, title: str, body: str, rx: int, ry: int, accent: str) -> None:
        if self._hide_job is not None:
            try:
                self.root.after_cancel(self._hide_job)
            except Exception:
                pass
            self._hide_job = None
        if self._show_job is not None:
            try:
                self.root.after_cancel(self._show_job)
            except Exception:
                pass
            self._show_job = None
        delay = 15 if self._visible else 75
        self._active_key = key
        self._show_job = self.root.after(delay, lambda: self._show_now(key, title, body, rx, ry, accent))

    def _show_now(self, key: str, title: str, body: str, rx: int, ry: int, accent: str) -> None:
        self._show_job = None
        if self._active_key != key:
            return
        self._ensure_window(accent)
        assert self._win is not None and self._title_lbl is not None and self._body_lbl is not None
        self._title_lbl.configure(text=title, fg=accent)
        self._body_lbl.configure(text=body)
        self._win.update_idletasks()
        tw = self._win.winfo_reqwidth()
        th = self._win.winfo_reqheight()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = rx + 14
        y = ry + 14
        if x + tw > sw - 12:
            x = max(12, rx - tw - 10)
        if y + th > sh - 12:
            y = max(12, ry - th - 10)
        self._win.geometry(f"+{x}+{y}")
        self._win.deiconify()
        self._win.lift()
        self._visible = True

    def schedule_hide(self) -> None:
        if self._show_job is not None:
            try:
                self.root.after_cancel(self._show_job)
            except Exception:
                pass
            self._show_job = None
        self._active_key = None
        if self._hide_job is not None:
            try:
                self.root.after_cancel(self._hide_job)
            except Exception:
                pass
        self._hide_job = self.root.after(110, self.hide_now)

    def hide_now(self) -> None:
        for job_attr in ("_show_job", "_hide_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, job_attr, None)
        self._active_key = None
        self._visible = False
        if self._win is not None and self._win.winfo_exists():
            self._win.withdraw()


class BarButton:
    """顶栏画布按钮：极简克制风格，悬停按真实时间缓动渐变。"""

    def __init__(
        self,
        app: "LauncherApp",
        key: str,
        text: str,
        command,
        font,
        kind: str = "ghost",
        icon: str | None = None,
        h: int = 32,
        radius: int = 0,
        padx: int = 14,
    ) -> None:
        self.app, self.cv = app, app.canvas
        self.key, self.text, self.command = key, text, command
        self.kind, self.icon, self.h, self.radius, self.padx = kind, icon, h, radius, padx
        self.font = tkfont.Font(font=font)
        self.tag = f"bb_{key}"
        self.w = 34 if icon else self.font.measure(text) + 2 * padx
        self.cx = self.cy = 0.0
        self.t = self.target = 0.0
        self.cover = 0.0
        self.job = None
        self.last = 0.0
        self.pressed = False
        self._q: tuple[int, int] | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self.img_item = self.cv.create_image(-200, -200, anchor="center", tags=("barbtn", self.tag))
        self.txt_item = (
            None
            if icon
            else self.cv.create_text(-200, -200, text=text, font=self.font, anchor="center", tags=("barbtn", self.tag))
        )
        for ev, fn in (
            ("<Enter>", self._enter),
            ("<Leave>", self._leave),
            ("<ButtonPress-1>", self._press),
            ("<ButtonRelease-1>", self._release),
        ):
            self.cv.tag_bind(self.tag, ev, fn)
        self.render(force=True)

    def configure(self, **kw) -> None:
        if "text" in kw and self.txt_item is not None:
            self.text = kw["text"]
            self.w = self.font.measure(self.text) + 2 * self.padx
            self.cv.itemconfigure(self.txt_item, text=self.text)
            self.render(force=True)

    def place(self, cx: float, cy: float) -> None:
        self.cx, self.cy = cx, cy
        self.cv.coords(self.img_item, cx, cy)
        if self.txt_item is not None:
            self.cv.coords(self.txt_item, cx, cy)
        self.render(force=True)

    def set_cover(self, c: float) -> None:
        c = round(max(0.0, min(1.0, c)) * 12) / 12
        if c != self.cover:
            self.cover = c
            self.render()

    def _palette(self):
        if self.kind == "nav":
            return (255, 255, 255, 0), (255, 255, 255, 24), "#94A3B8", "#FFFFFF"
        if self.kind == "close":
            return (255, 255, 255, 14), (220, 38, 38, 235), "#CBD5E1", "#FFFFFF"
        return (255, 255, 255, 14), (255, 255, 255, 36), "#CBD5E1", "#FFFFFF"

    def render(self, force: bool = False) -> None:
        e = _smoothstep(self.t)
        q = (round(e * 12), round(self.cover * 12))
        if q == self._q and not force:
            return
        self._q = q
        k = q[0] / 12
        base, hover, tb, tt = self._palette()
        rgba = [int(base[i] + (hover[i] - base[i]) * k) for i in range(4)]
        rgba[3] = int(rgba[3] * (1.0 - self.cover))
        tcol = mix_rgb(hex_to_rgb(tb), hex_to_rgb(tt), k)
        if self.kind == "nav" and self.cover > 0.0:
            tcol = mix_rgb(tcol, hex_to_rgb(self.app.theme["accent_fg"]), self.cover)
        img = pill_image(self.w, self.h, self.radius, (rgba[0], rgba[1], rgba[2], rgba[3]))
        if self.icon:
            glyph = Image.new("RGBA", img.size, (*tcol, 255))
            glyph.putalpha(_icon_mask(img.size[0], img.size[1], self.icon))
            img = Image.alpha_composite(img, glyph)
        elif self.txt_item is not None:
            self.cv.itemconfigure(self.txt_item, fill=rgb_to_hex(tcol))
        self._photo = ImageTk.PhotoImage(img)
        self.cv.itemconfigure(self.img_item, image=self._photo)

    def _enter(self, _e=None) -> None:
        self.cv.configure(cursor="hand2")
        self._go(1.0)

    def _leave(self, _e=None) -> None:
        self.cv.configure(cursor="")
        self.pressed = False
        self._go(0.0)

    def _press(self, _e=None) -> None:
        self.pressed = True

    def _release(self, _e=None) -> None:
        if self.pressed:
            self.pressed = False
            self.command()

    def _go(self, target: float) -> None:
        self.target = target
        if self.job is None:
            self.last = time.perf_counter()
            self.job = self.cv.after(8, self._step)

    def _step(self) -> None:
        self.job = None
        now = time.perf_counter()
        delta = (now - self.last) / 0.16
        self.last = now
        if self.t < self.target:
            self.t = min(self.target, self.t + delta)
        else:
            self.t = max(self.target, self.t - delta)
        self.render()
        if self.t != self.target:
            self.job = self.cv.after(8, self._step)


class PillButton(tk.Canvas):
    """面板内干净利落按钮：纯色/微渐变、细描边与自然按压反馈。"""

    def __init__(
        self,
        parent,
        text: str,
        command=None,
        bg: str = SURFACE_BTN,
        bg_end: str | None = None,
        fg: str = "#F8FAFC",
        border: str | None = None,
        font=("Microsoft YaHei UI", 9, "bold"),
        radius: int = 0,
        padx: int = 14,
        pady: int = 7,
        surface: str | None = None,
    ) -> None:
        surface = surface or str(parent.cget("bg"))
        super().__init__(parent, bg=surface, highlightthickness=0, bd=0, cursor="hand2")
        self._surface, self._fill, self._fill_end = surface, bg, bg_end
        self._fg, self._border, self._text, self._command = fg, border, text, command
        self._font = tkfont.Font(font=font)
        self._radius, self._padx, self._pady = radius, padx, pady
        self._state = "normal"
        self._pressed = False
        self._sheen_pos: float | None = None
        self._backdrop: Image.Image | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._img_item: int | None = None
        self._txt_item: int | None = None
        self._remeasure()
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _remeasure(self) -> None:
        tw = self._font.measure(self._text)
        lh = self._font.metrics("linespace")
        tk.Canvas.configure(self, width=tw + 2 * self._padx, height=lh + 2 * self._pady)
        self._draw()

    def set_surface(self, color: str) -> None:
        self._surface = color
        tk.Canvas.configure(self, bg=color)
        self._draw()

    def set_backdrop(self, img: Image.Image) -> None:
        self._backdrop = img
        self._draw()

    def set_sheen(self, pos: float | None) -> None:
        self._sheen_pos = pos
        self._draw()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        remeasure = redraw = False
        for key in list(kw):
            val = kw[key]
            if key == "text":
                self._text, remeasure = val, True
            elif key == "bg":
                self._fill, redraw = val, True
            elif key == "bg_end":
                self._fill_end, redraw = val, True
            elif key == "fg":
                self._fg, redraw = val, True
            elif key == "border":
                self._border, redraw = val, True
            elif key == "state":
                self._state, redraw = val, True
                tk.Canvas.configure(self, cursor="arrow" if val == "disabled" else "hand2")
            elif key == "command":
                self._command = val
            elif key == "padx":
                self._padx, remeasure = int(val), True
            elif key == "pady":
                self._pady, remeasure = int(val), True
            elif key in ("activebackground", "activeforeground"):
                pass
            else:
                continue
            kw.pop(key)
        if kw:
            tk.Canvas.configure(self, **kw)
        if remeasure:
            self._remeasure()
        elif redraw:
            self._draw()

    config = configure

    def cget(self, key: str):
        return {
            "bg": self._fill,
            "fg": self._fg,
            "state": self._state,
            "text": self._text,
        }.get(key) or tk.Canvas.cget(self, key)

    def __getitem__(self, key: str):
        return self.cget(key)

    def _draw(self) -> None:
        w = max(4, self.winfo_width() if self.winfo_width() > 4 else self.winfo_reqwidth())
        h = max(4, self.winfo_height() if self.winfo_height() > 4 else self.winfo_reqheight())
        enabled = self._state != "disabled"
        fill, fg = hex_to_rgb(self._fill), hex_to_rgb(self._fg)
        inset = 1 if (self._pressed and enabled) else 0
        bw, bh = max(2, w - 2 * inset), max(2, h - 2 * inset)

        if self._fill_end and enabled:
            img = pill_gradient_image(bw, bh, self._radius, fill, hex_to_rgb(self._fill_end))
        else:
            alpha = 248 if enabled else 145
            if not enabled:
                surf = hex_to_rgb(self._surface)
                fg = mix_rgb(fg, surf, 0.40)
            img = pill_image(bw, bh, self._radius, (*fill, alpha))

        # 柔和斜向扫光（主启动按钮）
        if enabled and self._sheen_pos is not None and -0.4 <= self._sheen_pos <= 1.4:
            sheen = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sheen)
            sx = self._sheen_pos * bw
            band = max(18.0, bw * 0.14)
            sd.polygon(
                [(sx - band, 0), (sx + band, 0), (sx - bh * 0.65 + band, bh), (sx - bh * 0.65 - band, bh)],
                fill=(255, 255, 255, 52),
            )
            img = Image.alpha_composite(img, sheen)

        if self._border:
            bd = ImageDraw.Draw(img)
            br, bg_c, bb = hex_to_rgb(self._border)
            bd.rectangle((0, 0, bw - 1, bh - 1), outline=(br, bg_c, bb, 185 if enabled else 80), width=1)

        if self._backdrop is not None:
            out_img = self._backdrop.resize((w, h), Image.Resampling.BILINEAR).convert("RGBA")
            out_img.alpha_composite(img, (inset, inset))
        else:
            out_img = img

        self._photo = ImageTk.PhotoImage(out_img)
        tx, ty = w / 2, h / 2 + (1 if inset else 0)
        if self._img_item is None or self._txt_item is None:
            self.delete("all")
            self._img_item = self.create_image(w / 2, h / 2, image=self._photo, anchor="center")
            self._txt_item = self.create_text(tx, ty, text=self._text, fill=rgb_to_hex(fg), font=self._font, anchor="center")
        else:
            self.coords(self._img_item, w / 2, h / 2)
            self.itemconfigure(self._img_item, image=self._photo)
            self.coords(self._txt_item, tx, ty)
            self.itemconfigure(self._txt_item, text=self._text, fill=rgb_to_hex(fg), font=self._font)

    def _on_press(self, _e) -> None:
        if self._state != "disabled":
            self._pressed = True
            self._draw()

    def _on_release(self, e) -> None:
        was = self._pressed
        self._pressed = False
        if was:
            self._draw()
            if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self._command:
                self._command()


class SmoothHoverMixin:
    """为 PillButton 提供 60fps 平滑悬停颜色渐变动画。"""

    @staticmethod
    def attach(btn: tk.Widget, base_fn, hover_fn) -> None:
        state = {"t": 0.0, "target": 0.0, "anim": None}

        def step() -> None:
            state["anim"] = None
            diff = state["target"] - state["t"]
            if abs(diff) < 0.06:
                state["t"] = state["target"]
            else:
                state["t"] += diff * 0.28
                state["anim"] = btn.after(16, step)
            try:
                if str(btn["state"]) != "disabled":
                    c = mix_rgb(hex_to_rgb(base_fn()), hex_to_rgb(hover_fn()), state["t"])
                    btn.configure(bg=rgb_to_hex(c))
            except Exception:
                pass

        def go(target: float) -> None:
            state["target"] = target
            if state["anim"] is not None:
                btn.after_cancel(state["anim"])
            state["anim"] = btn.after(16, step)

        btn.bind("<Enter>", lambda *_args: go(1.0), add="+")
        btn.bind("<Leave>", lambda *_args: go(0.0), add="+")


class GlassEntry(tk.Frame):
    """纯净深色输入框：聚焦主题高亮边框、内边距与文件状态灯。"""

    def __init__(
        self,
        parent: tk.Widget,
        var: tk.StringVar,
        theme_fn,
        font=("Consolas", 9),
        status_dot: bool = False,
        on_change=None,
    ) -> None:
        self._theme_fn = theme_fn
        self._focused = False
        self._hover = False
        self._status: bool | None = None
        t = theme_fn()
        super().__init__(parent, bg=BORDER_SUBTLE, padx=1, pady=1)

        self._inner = tk.Frame(self, bg=SURFACE_DEEP)
        self._inner.pack(fill="both", expand=True)

        self._dot_cv: tk.Canvas | None = None
        if status_dot:
            self._dot_cv = tk.Canvas(self._inner, width=18, height=18, bg=SURFACE_DEEP, highlightthickness=0, bd=0)
            self._dot_cv.pack(side="left", padx=(6, 0))

        self.entry = tk.Entry(
            self._inner,
            textvariable=var,
            bg=SURFACE_DEEP,
            fg="#F8FAFC",
            insertbackground=t["accent"],
            selectbackground=t["accent"],
            selectforeground=t["accent_fg"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=font,
        )
        self.entry.pack(side="left", fill="both", expand=True, padx=(8 if not status_dot else 2, 8), pady=4)
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.entry.bind("<Enter>", lambda _e: self._set_hover(True))
        self.entry.bind("<Leave>", lambda _e: self._set_hover(False))
        if on_change is not None:
            self.entry.bind("<KeyRelease>", lambda _e: on_change())
        self._refresh_border()
        self._draw_dot()

    def set_status(self, ok: bool | None) -> None:
        self._status = ok
        self._draw_dot()

    def set_theme(self) -> None:
        t = self._theme_fn()
        self.entry.configure(insertbackground=t["accent"], selectbackground=t["accent"], selectforeground=t["accent_fg"])
        self._refresh_border()

    def _set_hover(self, on: bool) -> None:
        self._hover = on
        self._refresh_border()

    def _on_focus_in(self, _e=None) -> None:
        self._focused = True
        self._refresh_border()

    def _on_focus_out(self, _e=None) -> None:
        self._focused = False
        self._refresh_border()

    def _refresh_border(self) -> None:
        t = self._theme_fn()
        if self._focused:
            col = t["accent"]
        elif self._hover:
            col = BORDER_LIGHT
        else:
            col = BORDER_SUBTLE
        self.configure(bg=col)

    def _draw_dot(self) -> None:
        if self._dot_cv is None:
            return
        self._dot_cv.delete("all")
        if self._status is True:
            col = "#22C55E"
        elif self._status is False:
            col = "#F59E0B"
        else:
            col = "#475569"
        self._dot_cv.create_oval(5, 5, 13, 13, fill=col, outline="")


class GlassDropdown(tk.Canvas):
    """极净暗色下拉选择器：高对比、干净边框、无边框暗色弹层。"""

    def __init__(
        self,
        parent: tk.Widget,
        app: "LauncherApp",
        var: tk.StringVar,
        values: list[str],
        on_change=None,
        font=("Microsoft YaHei UI", 9),
    ) -> None:
        self.app = app
        self.var = var
        self.values = list(values)
        self.on_change = on_change
        self._font = tkfont.Font(font=font)
        self._state = "normal"
        self._hover = False
        self._open = False
        self._popup: tk.Toplevel | None = None
        super().__init__(parent, bg=SURFACE_DEEP, height=32, highlightthickness=0, bd=0, cursor="hand2")
        self.var.trace_add("write", lambda *_: self._draw())
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", self._toggle_popup)
        self._draw()

    def set_values(self, values: list[str]) -> None:
        self.values = list(values)
        self._draw()

    def set_state(self, state: str) -> None:
        if self._state == state:
            return
        self._state = state
        if state == "disabled":
            self.close_popup()
            self.configure(cursor="arrow")
        else:
            self.configure(cursor="hand2")
        self._draw()

    def set_theme(self) -> None:
        self._draw()

    def _set_hover(self, on: bool) -> None:
        self._hover = on
        self._draw()

    def _draw(self) -> None:
        if not self.winfo_exists():
            return
        w = max(20, self.winfo_width() if self.winfo_width() > 10 else 260)
        h = max(20, self.winfo_height() if self.winfo_height() > 10 else 32)
        t = self.app.theme
        enabled = self._state != "disabled"

        if not enabled:
            bg_col = "#0C0F16"
            bd_col = "#1A202C"
        elif self._open:
            bg_col = "#121722"
            bd_col = t["accent"]
        elif self._hover:
            bg_col = "#111621"
            bd_col = BORDER_LIGHT
        else:
            bg_col = SURFACE_DEEP
            bd_col = BORDER_SUBTLE

        self.delete("all")
        self.create_rectangle(0, 0, w - 1, h - 1, fill=bg_col, outline=bd_col, width=1)

        txt = self.var.get()
        fg = "#F1F5F9" if enabled else "#4B5563"
        max_tw = max(40, w - 36)
        if self._font.measure(txt) > max_tw:
            while len(txt) > 3 and self._font.measure(txt + "…") > max_tw:
                txt = txt[:-1]
            txt += "…"
        self.create_text(10, h / 2, text=txt, fill=fg, font=self._font, anchor="w")

        ax, ay = w - 15, h / 2
        arrow_col = t["accent"] if (enabled and (self._hover or self._open)) else ("#94A3B8" if enabled else "#374151")
        if self._open:
            self.create_line(ax - 4, ay + 2, ax, ay - 2, ax + 4, ay + 2, fill=arrow_col, width=1.6)
        else:
            self.create_line(ax - 4, ay - 2, ax, ay + 2, ax + 4, ay - 2, fill=arrow_col, width=1.6)

    def _toggle_popup(self, _e=None) -> str:
        if self._state == "disabled":
            return "break"
        if self._open:
            self.close_popup()
        else:
            self.open_popup()
        return "break"

    def open_popup(self) -> None:
        if self._state == "disabled" or not self.values:
            return
        self.app._set_open_dropdown(self)
        self._open = True
        self._draw()

        popup = tk.Toplevel(self.app)
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        t = self.app.theme
        popup.configure(bg=BORDER_LIGHT)
        self._popup = popup

        inner = tk.Frame(popup, bg=SURFACE_DEEP)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        cur_val = self.var.get()
        row_h = 30
        w = max(140, self.winfo_width())
        total_h = len(self.values) * row_h + 2

        for val in self.values:
            is_sel = val == cur_val
            row = tk.Frame(inner, bg=t["accent_dark"] if is_sel else SURFACE_DEEP, height=row_h, cursor="hand2")
            row.pack(fill="x")
            row.pack_propagate(False)

            ind = tk.Frame(row, bg=t["accent"] if is_sel else SURFACE_DEEP, width=3)
            ind.pack(side="left", fill="y")

            lbl = tk.Label(
                row,
                text=val,
                bg=t["accent_dark"] if is_sel else SURFACE_DEEP,
                fg="#FFFFFF" if is_sel else "#CBD5E1",
                font=("Microsoft YaHei UI", 9, "bold" if is_sel else "normal"),
                anchor="w",
                padx=9,
                cursor="hand2",
            )
            lbl.pack(side="left", fill="both", expand=True)

            def on_enter(_e, r=row, l=lbl, i=ind, sel=is_sel):
                bg_h = t["accent"] if sel else SURFACE_BTN_HOVER
                fg_h = t["accent_fg"] if sel else "#FFFFFF"
                r.configure(bg=bg_h)
                l.configure(bg=bg_h, fg=fg_h)
                i.configure(bg=t["accent"])

            def on_leave(_e, r=row, l=lbl, i=ind, sel=is_sel):
                bg_n = t["accent_dark"] if sel else SURFACE_DEEP
                fg_n = "#FFFFFF" if sel else "#CBD5E1"
                r.configure(bg=bg_n)
                l.configure(bg=bg_n, fg=fg_n)
                i.configure(bg=t["accent"] if sel else SURFACE_DEEP)

            def on_pick(_e, chosen=val):
                self.var.set(chosen)
                self.close_popup()
                if self.on_change:
                    self.on_change()

            for widget in (row, lbl, ind):
                widget.bind("<Enter>", on_enter)
                widget.bind("<Leave>", on_leave)
                widget.bind("<Button-1>", on_pick)

        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 2
        sh = max(self.winfo_screenheight(), get_work_area()[3])
        if y + total_h > sh - 16:
            y = max(10, self.winfo_rooty() - total_h - 2)
        popup.geometry(f"{w}x{total_h}+{x}+{y}")
        popup.deiconify()
        popup.lift()
        popup.update_idletasks()
        popup.bind("<Escape>", lambda _e: self.close_popup())

    def close_popup(self) -> None:
        self._open = False
        if self._popup is not None:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None
        if self.app._open_dropdown is self:
            self.app._open_dropdown = None
        if self.winfo_exists():
            self._draw()


class AnimatedToggle(tk.Canvas):
    """锐利直角滑动开关（纯净暗色轨道 + 主题色开启态）。"""

    def __init__(self, parent: tk.Widget, var: tk.BooleanVar, theme: dict[str, str], command=None, bg: str = SURFACE_BG) -> None:
        super().__init__(parent, width=44, height=22, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.var = var
        self.theme = theme
        self.command = command
        self.pos = 1.0 if var.get() else 0.0
        self.anim_id = None
        self._backdrop_photo: ImageTk.PhotoImage | None = None
        self._bg_item: int | None = None
        self._track_item: int | None = None
        self._knob_item: int | None = None
        self.bind("<Button-1>", self.toggle)
        self.var.trace_add("write", lambda *_: self._animate_to(1.0 if self.var.get() else 0.0))
        self._draw()

    def set_theme(self, theme: dict[str, str], bg: str) -> None:
        self.theme = theme
        self.configure(bg=bg)
        self._draw()

    def set_backdrop(self, img: Image.Image) -> None:
        self._backdrop_photo = ImageTk.PhotoImage(img.resize((44, 22), Image.Resampling.BILINEAR))
        self._draw()

    def toggle(self, _e=None) -> None:
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def _animate_to(self, target: float) -> None:
        if self.anim_id is not None:
            self.after_cancel(self.anim_id)
            self.anim_id = None
        diff = target - self.pos
        if abs(diff) < 0.08:
            self.pos = target
            self._draw()
            return
        self.pos += diff * 0.36
        self._draw()
        self.anim_id = self.after(8, lambda: self._animate_to(target))

    def _draw(self) -> None:
        if not self.winfo_exists():
            return
        off_col = (24, 30, 42)
        on_col = hex_to_rgb(self.theme["accent"])
        track = rgb_to_hex(mix_rgb(off_col, on_col, self.pos))
        border = rgb_to_hex(mix_rgb((52, 62, 82), on_col, self.pos))
        knob = rgb_to_hex(mix_rgb((186, 198, 214), (255, 255, 255), self.pos))
        kx = int(round(4 + self.pos * 22))
        if self._track_item is None or self._knob_item is None:
            self.delete("all")
            if self._backdrop_photo is not None:
                self._bg_item = self.create_image(0, 0, image=self._backdrop_photo, anchor="nw")
            self._track_item = self.create_rectangle(1, 1, 42, 20, fill=track, outline=border, width=1)
            self._knob_item = self.create_rectangle(kx, 4, kx + 14, 17, fill=knob, outline="")
        else:
            if self._backdrop_photo is not None:
                if self._bg_item is None:
                    self._bg_item = self.create_image(0, 0, image=self._backdrop_photo, anchor="nw")
                    self.tag_lower(self._bg_item)
                else:
                    self.itemconfigure(self._bg_item, image=self._backdrop_photo)
            self.itemconfigure(self._track_item, fill=track, outline=border)
            self.coords(self._knob_item, kx, 4, kx + 14, 17)
            self.itemconfigure(self._knob_item, fill=knob)


class ModernScrollbar(tk.Canvas):
    """细长深色直角现代滚动条（无箭头，悬停/拖动平滑高亮）。"""

    def __init__(self, parent: tk.Widget, command, theme_fn, bg: str = SURFACE_BG, width: int = 8) -> None:
        super().__init__(parent, width=width, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._command = command
        self._theme_fn = theme_fn
        self._first = 0.0
        self._last = 1.0
        self._hover = False
        self._dragging = False
        self._drag_offset = 0.0
        self._hover_t = 0.0
        self._anim = None
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first, last) -> None:
        self._first = max(0.0, min(1.0, float(first)))
        self._last = max(self._first, min(1.0, float(last)))
        self._draw()

    def set_surface(self, bg: str) -> None:
        self.configure(bg=bg)
        self._draw()

    def _set_hover(self, on: bool) -> None:
        self._hover = on
        self._kick_anim()

    def _kick_anim(self) -> None:
        if self._anim is None:
            self._anim = self.after(12, self._step_anim)

    def _step_anim(self) -> None:
        self._anim = None
        target = 1.0 if (self._hover or self._dragging) else 0.0
        diff = target - self._hover_t
        if abs(diff) < 0.08:
            self._hover_t = target
        else:
            self._hover_t += diff * 0.35
            self._anim = self.after(12, self._step_anim)
        self._draw()

    def _thumb_span(self) -> tuple[float, float, float]:
        h = max(20.0, float(self.winfo_height() if self.winfo_height() > 10 else 200))
        if self._last - self._first >= 0.999:
            return h, 0.0, h
        thumb_h = max(28.0, (self._last - self._first) * h)
        travel = max(1.0, h - thumb_h)
        y0 = (self._first / max(1e-6, 1.0 - (self._last - self._first))) * travel
        return h, y0, min(h, y0 + thumb_h)

    def _draw(self) -> None:
        if not self.winfo_exists():
            return
        self.delete("all")
        w = max(4, self.winfo_width() if self.winfo_width() > 2 else 8)
        h = max(20, self.winfo_height() if self.winfo_height() > 10 else 200)
        t = self._theme_fn()
        self.create_rectangle(1, 0, w - 1, h, fill="#0D1119", outline="")
        if self._last - self._first >= 0.999:
            return
        _, y0, y1 = self._thumb_span()
        idle_rgb = (55, 65, 84)
        active_rgb = hex_to_rgb(t["accent"])
        thumb_col = rgb_to_hex(mix_rgb(idle_rgb, active_rgb, 0.12 + 0.88 * self._hover_t))
        self.create_rectangle(1, int(round(y0)), w - 1, int(round(y1)), fill=thumb_col, outline="")

    def _on_press(self, event) -> None:
        if self._last - self._first >= 0.999:
            return
        h, y0, y1 = self._thumb_span()
        if y0 <= event.y <= y1:
            self._dragging = True
            self._drag_offset = event.y - y0
        else:
            self._dragging = True
            self._drag_offset = (y1 - y0) / 2.0
            self._move_to(event.y - self._drag_offset, h, y1 - y0)
        self._kick_anim()

    def _on_drag(self, event) -> None:
        if not self._dragging:
            return
        h, y0, y1 = self._thumb_span()
        self._move_to(event.y - self._drag_offset, h, y1 - y0)

    def _on_release(self, _event) -> None:
        self._dragging = False
        self._kick_anim()

    def _move_to(self, top_y: float, h: float, thumb_h: float) -> None:
        travel = max(1.0, h - thumb_h)
        frac_travel = max(0.0, min(1.0, top_y / travel))
        span = max(0.0, self._last - self._first)
        pos = frac_travel * max(0.0, 1.0 - span)
        if self._command:
            self._command("moveto", f"{pos:.6f}")


class LauncherApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        wl, wt, ww, wh = get_work_area()
        init_w = min(1280, max(1024, ww - 48))
        init_h = min(720, max(576, wh - 48))
        wx = wl + max(0, (ww - init_w) // 2)
        wy = wt + max(0, (wh - init_h) // 2)
        self._init_size = (init_w, init_h)
        self.geometry(f"{init_w}x{init_h}+{wx}+{wy}")
        self.minsize(1024, 576)
        self.overrideredirect(True)
        self.configure(bg=SURFACE_BG)

        ico_file = resolve_asset(LOGO_ICO, "vividia_logo.ico")
        png_file = resolve_asset(LOGO_PNG, "vividia_logo.png")
        if ico_file.is_file():
            try:
                self.iconbitmap(str(ico_file))
            except Exception:
                pass
        self._logo_photo: ImageTk.PhotoImage | None = None
        self._logo_pil: Image.Image | None = None
        if png_file.is_file():
            try:
                raw_logo = Image.open(png_file).convert("RGBA")
                self._logo_pil = raw_logo.resize((256, 256), Image.Resampling.LANCZOS)
                lim = raw_logo.resize((30, 30), Image.Resampling.LANCZOS)
                self._logo_photo = ImageTk.PhotoImage(lim)
            except Exception:
                pass

        self.cfg = self._load_config()
        self.wallpapers = list_wallpapers()
        self.game_proc: subprocess.Popen | None = None
        self.current_tab = "home"
        self._settings_subtab = "basic"
        self._tooltip = InfoTooltip(self)
        self.theme = {
            "accent": "#76B900",
            "accent_hover": "#8AE000",
            "accent_dark": "#182411",
            "accent_fg": "#090C12",
            "glass_tint": SURFACE_BG,
            "border": BORDER_SUBTLE,
        }

        self._raw_bg: Image.Image | None = None
        self._fitted_bg: Image.Image | None = None
        self._baked_bg: Image.Image | None = None
        self._baked_src: Image.Image | None = None
        self._fitted_size = (0, 0)
        self._prev_baked: Image.Image | None = None
        self._bg_photo: ImageTk.PhotoImage | None = None
        self._bg_photo_src: Image.Image | None = None
        self._bg_item = None
        self._smoked_cache: dict[tuple[int, int, int, int, int], tuple[Image.Image, str]] = {}
        self._resize_job: str | None = None
        self._fade_step = 1.0
        self._pulse_phase = 0.0
        self._sheen_timer = 0.0
        self._launch_hover = False
        self._launch_hover_t = 0.0
        self._tab_slide = 0.0
        self._tab_slide_start = 0.0
        self._tab_slide_dist = 0.0
        self._tab_slide_dur = 0.24
        self._tab_slide_gen = 0
        self._shadow_entries: list[tuple[int, float, float]] = []
        self._disclaimer_active = False
        self._disclaimer_panel: FrostedPanel | None = None
        self._vram_notice_active = False
        self._vram_notice_panel: FrostedPanel | None = None
        self._vram_notice_shown = False
        self._fps120_notice_active = False
        self._fps120_notice_panel: FrostedPanel | None = None
        self._prev_fps_val = str(self.cfg.get("fps", "60"))
        self._open_dropdown: GlassDropdown | None = None
        self._toast_photo: ImageTk.PhotoImage | None = None
        self._toast_item: int | None = None
        self._toast_job = None
        self._win_size = (0, 0)
        self._resize_origin: tuple[int, int, int, int] | None = None
        self._thumb_photos: list[ImageTk.PhotoImage] = []
        self._thumb_pil_cache: dict[Path, Image.Image] = {}
        self._thumb_labels: dict[Path, tk.Label] = {}
        self._thumb_preloading = False
        self._wp_cells: dict[Path, tuple[tk.Frame, tk.Label | None]] = {}
        self._wp_cols = 4
        self._hw_info: tuple[str, str, str] | None = None
        self._toggles: list[AnimatedToggle] = []
        self._dropdowns: list[GlassDropdown] = []
        self._entries: list[GlassEntry] = []
        self._wp_grid_populated = False

        # 极简 60 FPS VIvidia Logo 开屏动画
        self._splash_canvas: tk.Canvas | None = tk.Canvas(self, bg=SURFACE_BG, highlightthickness=0, bd=0)
        self._splash_canvas.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
        self._splash_start = time.perf_counter()
        self._splash_ready = False
        self._splash_shell_ready = False
        self._splash_bg_ready = False
        self._splash_bg_result: tuple[
            Image.Image | None,
            dict[str, str] | None,
            Image.Image | None,
            list[Image.Image] | None,
        ] = (None, None, None, None)
        self._splash_skip = False
        self._splash_outro_start: float | None = None
        self._splash_done = False
        self._splash_bg_fade_photos: list[ImageTk.PhotoImage] = []
        (
            self._splash_enter_photos,
            self._splash_sheen_photos,
            self._splash_outro_logo_photos,
        ) = self._build_splash_assets()
        self._splash_bg_item = self._splash_canvas.create_image(0, 0, anchor="nw")
        self._splash_logo_item = self._splash_canvas.create_image(
            init_w // 2,
            init_h // 2,
            image=self._splash_enter_photos[0],
            anchor="center",
        )
        self._splash_last_bg_idx = -1
        self._splash_last_logo_photo: ImageTk.PhotoImage | None = self._splash_enter_photos[0]

        self.update_idletasks()
        self._enable_appwindow_taskbar()
        self._preload_wallpaper_async()
        self.after(10, self._init_shell_under_splash)
        self._start_splash()

    def _enable_appwindow_taskbar(self) -> None:
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            gwl_exstyle = -20
            ws_ex_appwindow = 0x00040000
            ws_ex_toolwindow = 0x00000080
            style = user32.GetWindowLongW(hwnd, gwl_exstyle)
            style = (style & ~ws_ex_toolwindow) | ws_ex_appwindow
            user32.SetWindowLongW(hwnd, gwl_exstyle, style)
            try:
                pref = ctypes.c_int(1)  # Win11 锐利直角
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            except Exception:
                pass
            self.withdraw()
            self.after(10, self.deiconify)
        except Exception:
            pass

    def _quit_app(self) -> None:
        self._close_open_dropdown()
        try:
            if hasattr(self, "victory_var"):
                self._save_config(silent=True)
        except Exception:
            pass
        self.destroy()

    def _minimize_window(self) -> None:
        self._close_open_dropdown()
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            user32.ShowWindow(hwnd, 6)
        except Exception:
            self.iconify()

    def _set_open_dropdown(self, dd: GlassDropdown | None) -> None:
        if self._open_dropdown is not None and self._open_dropdown is not dd:
            self._open_dropdown.close_popup()
        self._open_dropdown = dd

    def _close_open_dropdown(self) -> None:
        if self._open_dropdown is not None:
            self._open_dropdown.close_popup()

    def _on_global_click(self, event) -> None:
        dd = self._open_dropdown
        if dd is None:
            return
        w = event.widget
        if w is dd:
            return
        if dd._popup is not None and str(w).startswith(str(dd._popup)):
            return
        dd.close_popup()

    def _start_drag(self, event) -> None:
        self._close_open_dropdown()
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if event.x >= w - 18 and event.y >= h - 18:
            self._resize_origin = (event.x_root, event.y_root, self.winfo_width(), self.winfo_height())
            self._drag_origin = None
            return
        self._resize_origin = None
        current = self.canvas.find_withtag("current")
        on_button = bool(current) and "barbtn" in self.canvas.gettags(current[0])
        if event.y <= 64 and not on_button:
            self._drag_origin = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())
        else:
            self._drag_origin = None

    def _on_drag(self, event) -> None:
        if self._resize_origin is not None:
            rx, ry, ow, oh = self._resize_origin
            nw = max(1024, ow + (event.x_root - rx))
            nh = max(576, oh + (event.y_root - ry))
            self.geometry(f"{nw}x{nh}")
            return
        origin = getattr(self, "_drag_origin", None)
        if origin is not None:
            nx = event.x_root - origin[0]
            ny = event.y_root - origin[1]
            self.geometry(f"+{nx}+{ny}")

    def _end_drag(self, _event) -> None:
        self._drag_origin = None
        self._resize_origin = None

    def _on_canvas_motion(self, event) -> None:
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if event.x >= w - 18 and event.y >= h - 18:
            self.canvas.configure(cursor="size_nw_se")
        else:
            current = self.canvas.find_withtag("current")
            on_button = bool(current) and "barbtn" in self.canvas.gettags(current[0])
            if not on_button:
                self.canvas.configure(cursor="")

    def _build_splash_assets(
        self,
    ) -> tuple[list[ImageTk.PhotoImage], list[ImageTk.PhotoImage], list[ImageTk.PhotoImage]]:
        size = 220
        glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse((18, 36, 134, 174), fill=(255, 90, 168, 72))
        gd.ellipse((54, 24, 166, 172), fill=(155, 92, 255, 64))
        gd.ellipse((86, 36, 202, 174), fill=(62, 198, 255, 72))
        glow = glow.filter(ImageFilter.GaussianBlur(28))

        if self._logo_pil is not None:
            logo_base = self._logo_pil.resize((136, 136), Image.Resampling.LANCZOS)
        else:
            logo_base = Image.new("RGBA", (136, 136), (0, 0, 0, 0))
            ld = ImageDraw.Draw(logo_base)
            ld.polygon(
                [(16, 20), (44, 20), (68, 98), (92, 20), (120, 20), (80, 122), (56, 122)],
                fill=(155, 92, 255, 255),
            )

        bg_rgba = (*hex_to_rgb(SURFACE_BG), 255)
        enter_photos: list[ImageTk.PhotoImage] = []
        n_enter = 24
        for i in range(n_enter):
            t = i / (n_enter - 1)
            ease = 1.0 - (1.0 - t) ** 3
            scale = 0.82 + 0.18 * ease
            alpha_l = 0.08 + 0.92 * min(1.0, t / 0.72)
            alpha_g = (0.12 + 0.88 * ease) * 0.85

            frame = Image.new("RGBA", (size, size), bg_rgba)
            g = glow.copy()
            g.putalpha(g.getchannel("A").point(lambda p, f=alpha_g: int(p * f)))
            frame = Image.alpha_composite(frame, g)

            lw = max(8, int(136 * scale))
            lg = logo_base.resize((lw, lw), Image.Resampling.LANCZOS)
            if alpha_l < 0.99:
                lg.putalpha(lg.getchannel("A").point(lambda p, f=alpha_l: int(p * f)))
            off = (size - lw) // 2
            frame.alpha_composite(lg, (off, off))
            enter_photos.append(ImageTk.PhotoImage(frame))

        sheen_photos: list[ImageTk.PhotoImage] = []
        n_sheen = 18
        lw = 136
        logo_mask = logo_base.getchannel("A")
        zero_l = Image.new("L", (lw, lw), 0)
        off = (size - lw) // 2
        for i in range(n_sheen):
            st = i / (n_sheen - 1)
            alpha_g = 0.85 + 0.15 * math.sin(st * math.pi)
            frame = Image.new("RGBA", (size, size), bg_rgba)
            g = glow.copy()
            g.putalpha(g.getchannel("A").point(lambda p, f=alpha_g: int(p * f)))
            frame = Image.alpha_composite(frame, g)

            sheen_x = -lw * 0.55 + st * (lw * 2.1)
            sheen_layer = Image.new("RGBA", (lw, lw), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sheen_layer)
            bw = lw * 0.20
            sd.polygon(
                [
                    (sheen_x - bw, 0),
                    (sheen_x + bw, 0),
                    (sheen_x - lw * 0.45 + bw, lw),
                    (sheen_x - lw * 0.45 - bw, lw),
                ],
                fill=(255, 255, 255, 115),
            )
            clipped_a = Image.composite(sheen_layer.getchannel("A"), zero_l, logo_mask)
            sheen_layer.putalpha(clipped_a)
            lg = Image.alpha_composite(logo_base, sheen_layer)
            frame.alpha_composite(lg, (off, off))
            sheen_photos.append(ImageTk.PhotoImage(frame))

        outro_photos: list[ImageTk.PhotoImage] = []
        n_outro = 12
        for i in range(n_outro):
            ot = i / (n_outro - 1)
            fade = max(0.0, 1.0 - ot) ** 1.5
            scale = 1.0 + 0.04 * ot
            frame = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            if fade > 0.02:
                lw_o = max(8, int(136 * scale))
                lg = logo_base.resize((lw_o, lw_o), Image.Resampling.BILINEAR)
                lg.putalpha(lg.getchannel("A").point(lambda p, f=fade: int(p * f)))
                off_o = (size - lw_o) // 2
                frame.alpha_composite(lg, (off_o, off_o))
            outro_photos.append(ImageTk.PhotoImage(frame))

        return enter_photos, sheen_photos, outro_photos

    def _preload_wallpaper_async(self) -> None:
        w, h = self._init_size

        def worker() -> None:
            wp = Path(self.cfg.get("wallpaper", "")) if self.cfg.get("wallpaper") else None
            if not wp or not wp.is_file():
                wp = self.wallpapers[0] if self.wallpapers else None
            if wp and wp.is_file():
                self.cfg["wallpaper"] = str(wp)
                try:
                    img = Image.open(wp).convert("RGB")
                    theme = extract_theme_colors(img)
                    sw, sh = img.size
                    scale = max(w / sw, h / sh)
                    nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
                    resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
                    left, top = max(0, (nw - w) // 2), max(0, (nh - h) // 2)
                    fitted = ImageEnhance.Brightness(resized.crop((left, top, left + w, top + h))).enhance(0.95)
                    dark = Image.new("RGB", (w, h), hex_to_rgb(SURFACE_BG))
                    fitted_baked = bake_backdrop(fitted)
                    fade_frames: list[Image.Image] = []
                    n_fade = 12
                    for i in range(n_fade):
                        t = (i + 1) / n_fade
                        ease = t * t * (3.0 - 2.0 * t)
                        fade_frames.append(Image.blend(dark, fitted_baked, ease))
                    self._splash_bg_result = (img, theme, fitted, fade_frames)
                    self._splash_bg_ready = True
                    return
                except Exception:
                    pass
            self._splash_bg_result = (None, None, None, None)
            self._splash_bg_ready = True

        threading.Thread(target=worker, daemon=True).start()

    def _init_shell_under_splash(self) -> None:
        self._build_shell()
        self._bind_shortcuts()
        self._sync_from_cfg()
        self.current_tab = "home"
        self._tab_slide = 34.0
        self._refresh_nav_styles()
        self._render_background(relayout=True)
        self._splash_shell_ready = True
        self._splash_start = time.perf_counter()
        if self._splash_canvas is not None and not self._splash_done:
            tk.Misc.lift(self._splash_canvas)

    def _apply_preloaded_wallpaper(self) -> None:
        if self._splash_ready:
            return
        img, theme, fitted, fade_frames = self._splash_bg_result
        if img is not None and theme is not None:
            self._raw_bg = img
            self.theme = theme
            if fitted is not None:
                self._fitted_bg = fitted
                self._fitted_size = fitted.size
            else:
                self._fitted_size = (0, 0)
            self._apply_theme_to_ui()
            if fade_frames:
                self._splash_bg_fade_photos = [ImageTk.PhotoImage(f) for f in fade_frames]
        self._render_background(relayout=True)
        if self._splash_canvas is not None and not self._splash_done:
            tk.Misc.lift(self._splash_canvas)
        self._splash_ready = True

    def _start_splash(self) -> None:
        if self._splash_canvas is None:
            return
        for seq in ("<Button-1>", "<Escape>", "<space>"):
            self._splash_canvas.bind(seq, lambda _e: setattr(self, "_splash_skip", True))
        self.bind("<Escape>", lambda _e: setattr(self, "_splash_skip", True))
        self.after(8, self._tick_splash)

    def _finish_splash(self) -> None:
        if self._splash_done:
            return
        self._splash_done = True
        self.unbind("<Escape>")
        self._splash_bg_fade_photos.clear()
        self._splash_enter_photos.clear()
        self._splash_sheen_photos.clear()
        self._splash_outro_logo_photos.clear()
        self._splash_last_logo_photo = None
        if self._splash_canvas is not None:
            try:
                self._splash_canvas.destroy()
            except Exception:
                pass
            self._splash_canvas = None
        det_gpu, det_vram = detect_primary_gpu_vram_mb()
        self._detected_gpu_name, self._detected_vram_mb = det_gpu, det_vram
        if not self.cfg.get("disclaimer_accepted", False):
            self._show_disclaimer(required=True)
        elif 0 < det_vram < 10240 and not self.cfg.get("vram_notice_ack", False):
            self._vram_notice_shown = True
            self._show_vram_notice()
        else:
            self._start_tab_slide(distance=24.0, duration=0.26)
        self.after(280, self._detect_hw_and_last_run_async)
        self.after(340, self._prewarm_wallpaper_thumbs_async)
        self.after(1000, self._poll_process)
        self.after(33, self._tick_pulse)

    def _tick_splash(self) -> None:
        sc = self._splash_canvas
        if sc is None or self._splash_done:
            return
        tk.Misc.lift(sc)

        if self._splash_shell_ready and self._splash_bg_ready and not self._splash_ready:
            self._apply_preloaded_wallpaper()

        now = time.perf_counter()
        elapsed = now - self._splash_start

        if self._splash_ready and self._splash_outro_start is None:
            if elapsed >= 0.85 or self._splash_skip:
                self._splash_outro_start = now

        outro_t = 0.0
        if self._splash_outro_start is not None:
            outro_t = min(1.0, (now - self._splash_outro_start) / 0.30)
            if outro_t >= 1.0:
                self._finish_splash()
                return

        self._render_splash_frame(elapsed, outro_t)
        self.after(8, self._tick_splash)

    def _render_splash_frame(self, elapsed: float, outro_t: float) -> None:
        sc = self._splash_canvas
        if sc is None or self._splash_done:
            return
        w = sc.winfo_width() if sc.winfo_width() > 100 else self._init_size[0]
        h = sc.winfo_height() if sc.winfo_height() > 100 else self._init_size[1]
        sc.coords(self._splash_logo_item, w // 2, h // 2)

        if outro_t > 0.0:
            if self._splash_bg_fade_photos:
                b_idx = min(len(self._splash_bg_fade_photos) - 1, int(outro_t * (len(self._splash_bg_fade_photos) - 1)))
                if b_idx != self._splash_last_bg_idx:
                    self._splash_last_bg_idx = b_idx
                    sc.itemconfigure(self._splash_bg_item, image=self._splash_bg_fade_photos[b_idx])
            lt = min(1.0, outro_t / 0.65)
            l_idx = min(len(self._splash_outro_logo_photos) - 1, int(lt * (len(self._splash_outro_logo_photos) - 1)))
            target_logo = self._splash_outro_logo_photos[l_idx]
        elif elapsed < 0.45:
            t = max(0.0, min(1.0, elapsed / 0.45))
            idx = min(len(self._splash_enter_photos) - 1, int(t * (len(self._splash_enter_photos) - 1)))
            target_logo = self._splash_enter_photos[idx]
        else:
            st = max(0.0, min(1.0, (elapsed - 0.45) / 0.40))
            idx = min(len(self._splash_sheen_photos) - 1, int(st * (len(self._splash_sheen_photos) - 1)))
            target_logo = self._splash_sheen_photos[idx]

        if target_logo is not self._splash_last_logo_photo:
            self._splash_last_logo_photo = target_logo
            sc.itemconfigure(self._splash_logo_item, image=target_logo)

    def _bind_shortcuts(self) -> None:
        self.bind_all("<Button-1>", self._on_global_click, add="+")
        self.bind("<Control-Key-1>", lambda _e: self._show_tab("home"))
        self.bind("<Control-Key-2>", lambda _e: self._show_tab("settings"))
        self.bind("<Control-Key-3>", lambda _e: self._show_tab("wallpapers"))
        self.bind("<Control-Key-4>", lambda _e: self._show_tab("tools"))
        self.bind("<Control-s>", lambda _e: self._save_clicked())
        self.bind("<Control-S>", lambda _e: self._save_clicked())
        self.bind("<F5>", lambda _e: self._next_wallpaper())
        self.bind("<Escape>", lambda _e: self._close_open_dropdown())

    def show_toast(self, message: str, kind: str = "info", duration_ms: int = 2300) -> None:
        """顶部极净悬浮轻提示。"""
        if not hasattr(self, "canvas"):
            return
        if self._toast_job is not None:
            self.after_cancel(self._toast_job)
            self._toast_job = None
        if self._toast_item is not None:
            self.canvas.delete("toast")
            self._toast_item = None

        f = tkfont.Font(font=("Microsoft YaHei UI", 9, "bold"))
        tw = f.measure(message)
        w = max(160, tw + 46)
        h = 34

        accent_map = {
            "success": "#22C55E",
            "warn": "#F59E0B",
            "error": "#EF4444",
            "info": self.theme["accent"],
        }
        bar_col = hex_to_rgb(accent_map.get(kind, self.theme["accent"]))
        bdr_col = hex_to_rgb(BORDER_LIGHT)

        img = Image.new("RGBA", (w, h), (11, 14, 21, 244))
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, w - 1, h - 1), outline=(*bdr_col, 230), width=1)
        d.rectangle((0, 0, 3, h - 1), fill=(*bar_col, 255))

        self._toast_photo = ImageTk.PhotoImage(img)
        cw = self.canvas.winfo_width() if self.canvas.winfo_width() > 100 else self._init_size[0]
        cx, cy = cw / 2, 86
        bg_id = self.canvas.create_image(cx, cy, image=self._toast_photo, anchor="center", tags="toast")
        self.canvas.create_text(cx + 2, cy, text=message, fill="#F8FAFC", font=f, anchor="center", tags="toast")
        self._toast_item = bg_id
        self.canvas.tag_raise("toast")

        def clear_toast() -> None:
            self._toast_job = None
            self.canvas.delete("toast")
            self._toast_item = None
            self._toast_photo = None

        self._toast_job = self.after(duration_ms, clear_toast)

    def _load_config(self) -> dict:
        cfg = dict(DEFAULT_CONFIG)
        if CONFIG_PATH.is_file():
            try:
                loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    cfg.update(loaded)
            except Exception:
                pass
        if not cfg["victory_exe"] or not Path(cfg["victory_exe"]).is_file():
            cfg["victory_exe"] = find_default_victory_exe()
        if not cfg["game_exe"] or not Path(cfg["game_exe"]).is_file():
            found = find_default_game_exe()
            if found:
                cfg["game_exe"] = found
        return cfg

    def _save_config(self, silent: bool = False) -> bool:
        self._collect_to_cfg()
        try:
            VICTORY_HOME.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            return True
        except Exception as exc:
            if not silent:
                messagebox.showwarning(
                    self._t("err_save_title"),
                    self._t("err_save_msg").format(path=CONFIG_PATH, exc=exc),
                )
            return False

    def _build_shell(self) -> None:
        self.canvas = tk.Canvas(self, bg=SURFACE_BG, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._end_drag)
        self.canvas.bind("<Motion>", self._on_canvas_motion)

        # 悬浮顶栏
        self._nav_item = self.canvas.create_image(-300, -300, anchor="center")
        self._nav_photo: ImageTk.PhotoImage | None = None
        self._nav_ind: tuple[float, float] | None = None
        self._nav_anim: tuple[float, tuple[float, float], tuple[float, float]] | None = None
        self._nav_gen = 0
        self.nav_buttons: dict[str, BarButton] = {}
        for key, label_key in [
            ("home", "nav_home"),
            ("settings", "nav_settings"),
            ("wallpapers", "nav_wallpapers"),
            ("tools", "nav_tools"),
        ]:
            self.nav_buttons[key] = BarButton(
                self,
                f"nav_{key}",
                self._t(label_key),
                lambda k=key: self._show_tab(k),
                ("Microsoft YaHei UI", 10, "bold"),
                kind="nav",
                padx=18,
            )
        self.next_wp_btn = BarButton(
            self, "next_wp", self._t("next_wp"), self._next_wallpaper, ("Microsoft YaHei UI", 9), kind="ghost", padx=14
        )
        self.lang_btn = BarButton(
            self, "lang", self._t("lang_btn"), self._toggle_language, ("Microsoft YaHei UI", 9, "bold"), kind="ghost", padx=14
        )
        self.min_btn = BarButton(self, "min", "", self._minimize_window, ("Microsoft YaHei UI", 9), kind="ghost", icon="min")
        self.close_btn = BarButton(self, "close", "", self._quit_app, ("Microsoft YaHei UI", 9), kind="close", icon="close")
        self._bar_buttons = [*self.nav_buttons.values(), self.next_wp_btn, self.lang_btn, self.min_btn, self.close_btn]
        self.canvas.tag_raise("barbtn")

        # 各页极净烟熏黑玻璃面板
        self.home_left = FrostedPanel(self.canvas, border_color=BORDER_SUBTLE, bg=SURFACE_BG, padx=22, pady=18)
        self.home_right = FrostedPanel(self.canvas, border_color=BORDER_SUBTLE, bg=SURFACE_BG, padx=20, pady=16)
        self.settings_panel = FrostedPanel(self.canvas, border_color=BORDER_SUBTLE, bg=SURFACE_BG, padx=24, pady=18)
        self.wp_panel = FrostedPanel(self.canvas, border_color=BORDER_SUBTLE, bg=SURFACE_BG, padx=22, pady=16)
        self.tools_panel = FrostedPanel(self.canvas, border_color=BORDER_SUBTLE, bg=SURFACE_BG, padx=24, pady=18)

        self._build_home_widgets()
        self._build_settings_widgets()
        self._build_wallpapers_widgets()
        self._build_tools_widgets()

    def _build_home_widgets(self) -> None:
        t = self.theme
        p = self.home_left
        p.clear_backdrops()

        f_title = tkfont.Font(font=("Microsoft YaHei UI", 16, "bold"))
        f_badge = tkfont.Font(font=("Microsoft YaHei UI", 8, "bold"))
        f_sub = tkfont.Font(font=("Microsoft YaHei UI", 9))
        f_scale = tkfont.Font(font=("Microsoft YaHei UI", 8, "bold"))
        f_hw = tkfont.Font(font=("Microsoft YaHei UI", 8))

        title_str = "Grand Theft Auto VI"
        p.create_text(22, 16, text=title_str, fill="#FFFFFF", font=f_title, anchor="nw")

        badge_txt = self._t("home_badge")
        bw_badge = f_badge.measure(badge_txt) + 14
        bx_badge = 22 + f_title.measure(title_str) + 12
        self._home_badge_rect = p.create_rectangle(
            bx_badge, 22, bx_badge + bw_badge, 41, fill=t["accent_dark"], outline=t["accent"], width=1
        )
        self._home_badge_txt = p.create_text(
            bx_badge + bw_badge / 2, 31.5, text=badge_txt, fill=t["accent"], font=f_badge, anchor="center"
        )

        self.home_sub_var = tk.StringVar(value=self._t("home_sub"))
        self._home_sub_item = p.create_text(22, 50, text=self.home_sub_var.get(), fill="#94A3B8", font=f_sub, anchor="nw")
        p.bind_var(self._home_sub_item, self.home_sub_var)

        self.home_preset_btns: dict[str, PillButton] = {}
        preset_labels = self._t("presets")
        preset_descs = self._t("preset_descs")
        bx = 22
        by = 78
        for idx, (name, _) in enumerate(PRESETS):
            b = PillButton(
                p,
                text=preset_labels[idx],
                command=lambda n=name: self._apply_preset(n),
                bg=SURFACE_BTN,
                fg="#E2E8F0",
                border=BORDER_SUBTLE,
                font=("Microsoft YaHei UI", 9, "bold"),
                radius=0,
                padx=13,
                pady=6,
                surface=SURFACE_BG,
            )
            bw, bh = b.winfo_reqwidth(), b.winfo_reqheight()
            p.create_window(bx, by, window=b, width=bw, height=bh, anchor="nw")
            p.register_backdrop(b, bx, by, bw, bh)
            SmoothHoverMixin.attach(
                b,
                lambda n=name: self.theme["accent"] if n == self._matched_preset() else SURFACE_BTN,
                lambda n=name: self.theme["accent_hover"] if n == self._matched_preset() else SURFACE_BTN_HOVER,
            )
            desc = preset_descs[idx] if idx < len(preset_descs) else self._t("home_sub")
            b.bind("<Enter>", lambda _e, d=desc: self.home_sub_var.set(d), add="+")
            b.bind("<Leave>", lambda _e: self.home_sub_var.set(self._t("home_sub")), add="+")
            self.home_preset_btns[name] = b
            bx += bw + 7

        self._home_chip_y = 119
        self._home_chip_items: list[int] = []

        self._home_scale_dot = p.create_oval(22, 152, 30, 160, fill="#22C55E", outline="")
        self.home_scale_var = tk.StringVar()
        self._home_scale_item = p.create_text(38, 156, text="", fill="#86EFAC", font=f_scale, anchor="w")
        p.bind_var(self._home_scale_item, self.home_scale_var)

        self.home_hw_var = tk.StringVar(value=self._format_hw_summary())
        self._home_hw_item = p.create_text(22, 177, text=self.home_hw_var.get(), fill="#64748B", font=f_hw, anchor="nw")
        p.bind_var(self._home_hw_item, self.home_hw_var)

        left_w = max(
            520,
            bx - 7 + 22,
            bx_badge + bw_badge + 24,
            f_sub.measure(max(preset_descs, key=len)) + 44,
        )
        left_h = 208
        self._home_left_size = (left_w, left_h)

        # 右下主启动卡片
        pr = self.home_right
        pr.clear_backdrops()
        self.launch_btn = PillButton(
            pr,
            text=self._t("launch"),
            command=self._launch,
            bg=t["accent"],
            bg_end=t["accent_hover"],
            fg=t["accent_fg"],
            font=("Microsoft YaHei UI", 14, "bold"),
            radius=0,
            padx=38,
            pady=14,
            surface=SURFACE_BG,
        )
        self.launch_btn.bind("<Enter>", lambda _e: setattr(self, "_launch_hover", True))
        self.launch_btn.bind("<Leave>", lambda _e: setattr(self, "_launch_hover", False))

        self.home_status_var = tk.StringVar(value=self._t("home_hint"))
        f_st = tkfont.Font(font=("Microsoft YaHei UI", 8))
        btn_req_w, btn_req_h = self.launch_btn.winfo_reqwidth(), self.launch_btn.winfo_reqheight()
        st_w = max(f_st.measure(self._t("home_hint")), f_st.measure(self._t("exited_code").format(code=0)))
        right_w = max(296, btn_req_w + 40, st_w + 52)
        btn_w = right_w - 40
        right_h = 16 + btn_req_h + 14 + 20 + 14

        pr.create_window(20, 16, window=self.launch_btn, width=btn_w, height=btn_req_h, anchor="nw")
        pr.register_backdrop(self.launch_btn, 20, 16, btn_w, btn_req_h)

        sy = 16 + btn_req_h + 20
        self._home_status_dot = pr.create_oval(22, sy - 4, 30, sy + 4, fill=t["accent"], outline="")
        status_id = pr.create_text(38, sy, text=self.home_status_var.get(), fill="#94A3B8", font=f_st, anchor="w")
        pr.bind_var(status_id, self.home_status_var)
        self._home_right_size = (right_w, right_h)

    def _redraw_home_chips(self, chips: list[tuple[str, bool]]) -> None:
        p = self.home_left
        for item in getattr(self, "_home_chip_items", []):
            p.delete(item)
        self._home_chip_items = []
        t = self.theme
        f_chip = tkfont.Font(font=("Microsoft YaHei UI", 8, "bold"))
        x = 22
        y = self._home_chip_y
        h = 22
        for text, highlight in chips:
            w = f_chip.measure(text) + 16
            fill = t["accent_dark"] if highlight else "#10141D"
            outline = t["accent"] if highlight else BORDER_SUBTLE
            fg = "#F8FAFC" if highlight else "#94A3B8"
            r_id = p.create_rectangle(x, y, x + w, y + h, fill=fill, outline=outline, width=1)
            t_id = p.create_text(x + w / 2, y + h / 2, text=text, fill=fg, font=f_chip, anchor="center")
            self._home_chip_items.extend([r_id, t_id])
            x += w + 6

    def _attach_info_badge(self, p: FrostedPanel, key: str, title_getter):
        """在设置面板创建统一的 ⓘ 悬浮提示徽章，并返回 (oval_id, txt_id)。"""
        badge_tag = f"info_{key}"
        oval_id = p.create_oval(0, 0, 14, 14, outline="#64748B", fill="#141C2B", width=1, tags=badge_tag)
        txt_id = p.create_text(7, 7, text="i", fill="#94A3B8", font=("Consolas", 8, "bold"), tags=badge_tag)

        def on_enter(event) -> None:
            t = self.theme
            p.itemconfigure(oval_id, outline=t["accent"], fill=t["accent_dark"])
            p.itemconfigure(txt_id, fill=t["accent"])
            p.configure(cursor="hand2")
            tips = self._t("tips")
            body = tips.get(key, "") if isinstance(tips, dict) else ""
            if body:
                title = title_getter() if callable(title_getter) else str(title_getter)
                self._tooltip.schedule_show(key, title, body, event.x_root, event.y_root, t["accent"])

        def on_leave(_event) -> None:
            p.itemconfigure(oval_id, outline="#64748B", fill="#141C2B")
            p.itemconfigure(txt_id, fill="#94A3B8")
            p.configure(cursor="")
            self._tooltip.schedule_hide()

        p.tag_bind(badge_tag, "<Enter>", on_enter)
        p.tag_bind(badge_tag, "<Leave>", on_leave)
        return oval_id, txt_id

    @staticmethod
    def _place_info_badge(p: FrostedPanel, oval_id: int, txt_id: int, bx: float, cy: float, visible: bool = True) -> None:
        state = "normal" if visible else "hidden"
        p.itemconfigure(oval_id, state=state)
        p.itemconfigure(txt_id, state=state)
        if visible:
            r = 7
            p.coords(oval_id, bx, cy - r, bx + 2 * r, cy + r)
            p.coords(txt_id, bx + r, cy)

    def _switch_settings_subtab(self, subtab: str) -> None:
        if subtab == self._settings_subtab:
            return
        self._tooltip.hide_now()
        self._close_open_dropdown()
        self._settings_subtab = subtab
        self._refresh_settings_subtab_styles()
        self._relayout_settings_only()

    def _relayout_settings_only(self) -> None:
        if self.current_tab != "settings" or not hasattr(self, "settings_panel"):
            self._render_background(relayout=True)
            return
        w = max(200, self.canvas.winfo_width())
        h = max(200, self.canvas.winfo_height())
        if w <= 1 or h <= 1:
            w, h = self._init_size
        pw = min(860, max(660, w - 80))
        self.settings_panel._defer_backdrop = True
        try:
            ph = self.settings_panel._layout_fn(pw) if self.settings_panel._layout_fn else 510
        finally:
            self.settings_panel._defer_backdrop = False
        kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27, "anchor": "center", "width": pw, "height": ph}
        bg = self._baked_bg if self._baked_bg is not None else self._fitted_bg
        px, py, rw, rh = self._panel_rect(kw, w, h, include_slide=False)
        if bg is not None and bg.size == (w, h):
            smoked, local_tint = self._get_smoked_crop(bg, px, py, rw, rh)
            self.settings_panel.set_frosted(smoked, local_tint)
        self.settings_panel.place_configure(**kw)
        self._active_places = [(self.settings_panel, kw)]
        self.canvas.delete("shadow")
        sh_photo = get_card_shadow(rw, rh, pad=18)
        cx, base_cy = px + rw / 2, py + rh / 2 + 6
        sh_id = self.canvas.create_image(cx, base_cy, image=sh_photo, anchor="center", tags="shadow")
        self._shadow_entries = [(sh_id, cx, base_cy)]
        self.canvas.tag_lower("shadow", self.settings_panel) if False else None
        if self._bg_item is not None:
            self.canvas.tag_lower(self._bg_item)
        self.canvas.tag_raise("chrome")
        self.canvas.tag_raise(self._nav_item)
        self.canvas.tag_raise("barbtn")
        self.canvas.tag_raise("toast")

    def _refresh_settings_subtab_styles(self) -> None:
        t = self.theme
        btns = getattr(self, "_settings_subtab_btns", None)
        if not btns:
            return
        for key, btn in btns.items():
            if not btn.winfo_exists():
                continue
            active = key == self._settings_subtab
            if active:
                btn.configure(bg=t["accent"], fg=t["accent_fg"], border=t["accent"])
            else:
                btn.configure(bg=SURFACE_BTN, fg="#CBD5E1", border=BORDER_SUBTLE)

    def _build_settings_widgets(self) -> None:
        t = self.theme
        p = self.settings_panel
        p.clear_backdrops()

        if self._settings_subtab not in ("basic", "pipeline", "memory", "threading"):
            self._settings_subtab = "basic"
        title_id = p.create_text(24, 28, text=self._t("settings_title"), fill="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold"), anchor="w")

        self._settings_subtab_btns = {}
        subtab_specs = [
            ("basic", "subtab_basic"),
            ("pipeline", "subtab_pipeline"),
            ("memory", "subtab_memory"),
            ("threading", "subtab_threading"),
        ]
        subtab_wins = []
        for skey, slbl_key in subtab_specs:
            active = self._settings_subtab == skey
            sbtn = PillButton(
                p,
                text=self._t(slbl_key),
                command=lambda k=skey: self._switch_settings_subtab(k),
                bg=t["accent"] if active else SURFACE_BTN,
                fg=t["accent_fg"] if active else "#CBD5E1",
                border=t["accent"] if active else BORDER_SUBTLE,
                font=("Microsoft YaHei UI", 8, "bold"),
                radius=0,
                padx=10,
                pady=4,
                surface=SURFACE_BG,
            )
            self._settings_subtab_btns[skey] = sbtn
            sw_b, sh_b = sbtn.winfo_reqwidth(), sbtn.winfo_reqheight()
            swin = p.create_window(0, 0, window=sbtn, width=sw_b, height=sh_b, anchor="nw")
            subtab_wins.append((sbtn, swin, sw_b, sh_b))

        reset_btn = PillButton(
            p,
            text=self._t("btn_reset"),
            command=self._reset_defaults,
            bg=SURFACE_BTN,
            fg="#CBD5E1",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 8, "bold"),
            radius=0,
            padx=12,
            pady=4,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(reset_btn, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
        rw, rh = reset_btn.winfo_reqwidth(), reset_btn.winfo_reqheight()
        reset_win = p.create_window(0, 0, window=reset_btn, width=rw, height=rh, anchor="nw")

        self._field_dropdowns: dict[str, GlassDropdown] = {}
        self._path_entries: dict[str, GlassEntry] = {}

        def make_section(lbl_key: str) -> tuple[int, int]:
            sid = p.create_text(24, 58, text=self._t(lbl_key), fill=t["accent"], font=("Microsoft YaHei UI", 8, "bold"), anchor="w")
            lid = p.create_line(24, 68, 760, 68, fill=BORDER_SUBTLE, width=1)
            return sid, lid

        def make_dropdowns(specs: list[tuple[str, int, int, str, tk.StringVar, list[str]]]):
            out = []
            for fkey, r, c, lbl_key, var, vals in specs:
                lbl_id = p.create_text(24, 176, text=self._t(lbl_key), fill="#94A3B8", font=("Microsoft YaHei UI", 9), anchor="nw")
                info_oval, info_txt = self._attach_info_badge(p, fkey, lambda k=lbl_key: self._t(k))
                dd = GlassDropdown(p, self, var, vals, on_change=self._on_manual_change)
                self._dropdowns.append(dd)
                self._field_dropdowns[fkey] = dd
                dd_win = p.create_window(24, 196, window=dd, width=300, height=32, anchor="nw")
                out.append((r, c, lbl_id, info_oval, info_txt, dd_win))
            return out

        def make_toggles(group: str, specs: list[tuple[int, int, str, tk.BooleanVar]]):
            out = []
            for idx_sw, (r, c, lbl_key, var) in enumerate(specs):
                sw = AnimatedToggle(p, var, self.theme, command=self._on_manual_change, bg=SURFACE_BG)
                self._toggles.append(sw)
                sw_win = p.create_window(24, 440, window=sw, width=44, height=22, anchor="nw")
                tag = f"swlbl_{group}_{idx_sw}"
                lbl_id = p.create_text(78, 451, text=self._t(lbl_key), fill="#E2E8F0", font=("Microsoft YaHei UI", 9), anchor="w", tags=tag)
                p.tag_bind(tag, "<Button-1>", lambda _e, s=sw: s.toggle())
                p.tag_bind(tag, "<Enter>", lambda _e: p.configure(cursor="hand2"))
                p.tag_bind(tag, "<Leave>", lambda _e: p.configure(cursor=""))
                info_oval, info_txt = self._attach_info_badge(p, lbl_key, lambda k=lbl_key: self._t(k))
                out.append((r, c, sw, sw_win, lbl_id, info_oval, info_txt))
            return out

        # --- 1. 基础设置 (basic) ---
        sec1_id, sec1_line = make_section("sec_paths")
        self.victory_var = tk.StringVar()
        self.game_var = tk.StringVar()
        path_rows = []
        for key_name, lbl_key, var, cb in [
            ("victory", "victory_exe", self.victory_var, self._browse_victory),
            ("game", "game_exe", self.game_var, self._browse_game),
        ]:
            lbl_id = p.create_text(24, 86, text=self._t(lbl_key), fill="#CBD5E1", font=("Microsoft YaHei UI", 9), anchor="w")
            info_oval, info_txt = self._attach_info_badge(p, key_name, lambda k=lbl_key: self._t(k))
            ent = GlassEntry(p, var, lambda: self.theme, font=("Consolas", 9), status_dot=True, on_change=self._on_manual_change)
            self._entries.append(ent)
            self._path_entries[key_name] = ent
            btn = PillButton(
                p,
                text=self._t("browse"),
                command=cb,
                bg=SURFACE_BTN,
                fg="#F1F5F9",
                border=BORDER_SUBTLE,
                font=("Microsoft YaHei UI", 9),
                radius=0,
                padx=12,
                pady=5,
                surface=SURFACE_BG,
            )
            SmoothHoverMixin.attach(btn, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
            bw, bh = btn.winfo_reqwidth(), max(30, btn.winfo_reqheight())
            ent_win = p.create_window(150, 74, window=ent, width=300, height=30, anchor="nw")
            btn_win = p.create_window(500, 74, window=btn, width=bw, height=bh, anchor="nw")
            path_rows.append((lbl_id, info_oval, info_txt, ent_win, btn_win, btn, bw, bh))

        sec2_id, sec2_line = make_section("sec_graphics")
        self.console_var = tk.StringVar()
        self.res_var = tk.StringVar()
        self.disp_var = tk.StringVar()
        self.fps_var = tk.StringVar()
        self.dlss_var = tk.StringVar()
        self.fg_var = tk.StringVar()
        self.fg_type_var = tk.StringVar()
        self.fg_backend_var = tk.StringVar()
        combo_items = make_dropdowns([
            ("console", 0, 0, "console", self.console_var, self._t("console_opts")),
            ("disp", 0, 1, "disp", self.disp_var, self._t("disp_opts")),
            ("res", 1, 0, "res", self.res_var, self._t("res_opts")),
            ("fps", 1, 1, "fps", self.fps_var, self._t("fps_opts")),
            ("dlss", 2, 0, "dlss", self.dlss_var, self._t("dlss_opts")),
            ("fg", 2, 1, "fg", self.fg_var, self._t("fg_opts")),
            ("fg_type", 3, 0, "fg_type", self.fg_type_var, self._t("fg_type_opts")),
            ("fg_backend", 3, 1, "fg_backend", self.fg_backend_var, self._t("fg_backend_opts")),
        ])

        sec3_id, sec3_line = make_section("sec_switches")
        self.auto_fit_var = tk.BooleanVar()
        self.rt_var = tk.BooleanVar()
        self.fast_warmup_var = tk.BooleanVar()
        self.preload_var = tk.BooleanVar()
        basic_toggle_items = make_toggles("basic", [
            (0, 0, "sw_autofit", self.auto_fit_var),
            (0, 1, "sw_rt", self.rt_var),
            (1, 0, "sw_fast", self.fast_warmup_var),
            (1, 1, "sw_preload", self.preload_var),
        ])

        # --- 2. 管线与光追 (pipeline) ---
        pipe_sec1_id, pipe_sec1_line = make_section("sec_pipe_gpu")
        self.keep_gfx_var = tk.BooleanVar()
        self.keep_drawn_var = tk.BooleanVar()
        self.opt_copy_batch_var = tk.BooleanVar()
        self.opt_view_mirror_var = tk.BooleanVar()
        self.opt_list_reuse_var = tk.BooleanVar()
        self.opt_release_held_var = tk.BooleanVar()
        self.opt_skip_lists_var = tk.BooleanVar()
        self.fast_heap_tables_var = tk.BooleanVar()
        self.heapfeed_dedup_var = tk.BooleanVar()
        self.cull_first_var = tk.BooleanVar()
        self.desc_memo_var = tk.BooleanVar()
        self.desc_list_reuse_var = tk.BooleanVar()
        self.copy_memo_var = tk.BooleanVar()
        self.mips_read_pool_var = tk.BooleanVar()
        self.f16_native_var = tk.BooleanVar()
        self.gfx_reg_opt_var = tk.BooleanVar()
        self.barrier_merge_var = tk.BooleanVar()
        self.aniso_16_var = tk.BooleanVar()
        self.gpu_detile_var = tk.BooleanVar()
        self.batch_detile_var = tk.BooleanVar()
        pipe_gpu_toggles = make_toggles("pipe_gpu", [
            (0, 0, "sw_keep_gfx", self.keep_gfx_var),
            (0, 1, "sw_keep_drawn", self.keep_drawn_var),
            (1, 0, "sw_opt_copy_batch", self.opt_copy_batch_var),
            (1, 1, "sw_opt_view_mirror", self.opt_view_mirror_var),
            (2, 0, "sw_opt_list_reuse", self.opt_list_reuse_var),
            (2, 1, "sw_opt_release_held", self.opt_release_held_var),
            (3, 0, "sw_opt_skip_lists", self.opt_skip_lists_var),
            (3, 1, "sw_fast_heap_tables", self.fast_heap_tables_var),
            (4, 0, "sw_heapfeed_dedup", self.heapfeed_dedup_var),
            (4, 1, "sw_cull_first", self.cull_first_var),
            (5, 0, "sw_desc_memo", self.desc_memo_var),
            (5, 1, "sw_desc_list_reuse", self.desc_list_reuse_var),
            (6, 0, "sw_copy_memo", self.copy_memo_var),
            (6, 1, "sw_mips_read_pool", self.mips_read_pool_var),
            (7, 0, "sw_f16_native", self.f16_native_var),
            (7, 1, "sw_gfx_reg_opt", self.gfx_reg_opt_var),
            (8, 0, "sw_barrier_merge", self.barrier_merge_var),
            (8, 1, "sw_aniso_16", self.aniso_16_var),
            (9, 0, "sw_gpu_detile", self.gpu_detile_var),
            (9, 1, "sw_batch_detile", self.batch_detile_var),
        ])

        pipe_sec2_id, pipe_sec2_line = make_section("sec_pipe_rt")
        self.opt_rt_prebuild_var = tk.BooleanVar()
        self.opt_rt_kept_var = tk.BooleanVar()
        self.opt_rt_oneread_var = tk.BooleanVar()
        self.opt_rt_local_var = tk.BooleanVar()
        self.rt_fast_read_var = tk.BooleanVar()
        self.rt_fast_trace_var = tk.BooleanVar()
        pipe_rt_toggles = make_toggles("pipe_rt", [
            (0, 0, "sw_opt_rt_prebuild", self.opt_rt_prebuild_var),
            (0, 1, "sw_opt_rt_kept", self.opt_rt_kept_var),
            (1, 0, "sw_opt_rt_oneread", self.opt_rt_oneread_var),
            (1, 1, "sw_opt_rt_local", self.opt_rt_local_var),
            (2, 0, "sw_rt_fast_read", self.rt_fast_read_var),
            (2, 1, "sw_rt_fast_trace", self.rt_fast_trace_var),
        ])

        # --- 3. 显存与拷贝 (memory) ---
        mem_sec1_id, mem_sec1_line = make_section("sec_mem_tuning")
        self.inflate_cache_var = tk.StringVar()
        self.wc_keep_var = tk.StringVar()
        self.tex_detail_var = tk.StringVar()
        self.copy_par_threads_var = tk.StringVar()
        mem_combos = make_dropdowns([
            ("inflate_cache", 0, 0, "inflate_cache", self.inflate_cache_var, self._t("inflate_cache_opts")),
            ("wc_keep", 0, 1, "wc_keep", self.wc_keep_var, self._t("wc_keep_opts")),
            ("tex_detail", 1, 0, "tex_detail", self.tex_detail_var, self._t("tex_detail_opts")),
            ("copy_par_threads", 1, 1, "copy_par_threads", self.copy_par_threads_var, self._t("copy_par_threads_opts")),
        ])

        mem_sec2_id, mem_sec2_line = make_section("sec_mem_switches")
        self.async_res_var = tk.BooleanVar()
        self.bufahead_var = tk.BooleanVar()
        self.wcdemand_fast_var = tk.BooleanVar()
        self.texheap_fast_var = tk.BooleanVar()
        self.guest_read_var = tk.BooleanVar()
        self.async_copy_sub_var = tk.BooleanVar()
        self.copy_parallel_var = tk.BooleanVar()
        self.copy_slabs_var = tk.BooleanVar()
        self.copy_top_var = tk.BooleanVar()
        self.obj_direct_var = tk.BooleanVar()
        self.copies_gfx_var = tk.BooleanVar()
        self.send_prep_var = tk.BooleanVar()
        self.v2_dedup_var = tk.BooleanVar()
        self.heap_direct_var = tk.BooleanVar()
        self.dstorage_barrier_prio_var = tk.BooleanVar()
        self.dstorage_land_protect_var = tk.BooleanVar()
        mem_toggles = make_toggles("mem", [
            (0, 0, "sw_async_res", self.async_res_var),
            (0, 1, "sw_bufahead", self.bufahead_var),
            (1, 0, "sw_wcdemand_fast", self.wcdemand_fast_var),
            (1, 1, "sw_texheap_fast", self.texheap_fast_var),
            (2, 0, "sw_guest_read", self.guest_read_var),
            (2, 1, "sw_async_copy_sub", self.async_copy_sub_var),
            (3, 0, "sw_copy_parallel", self.copy_parallel_var),
            (3, 1, "sw_copy_slabs", self.copy_slabs_var),
            (4, 0, "sw_copytop", self.copy_top_var),
            (4, 1, "sw_objdirect", self.obj_direct_var),
            (5, 0, "sw_copies_gfx", self.copies_gfx_var),
            (5, 1, "sw_sendprep", self.send_prep_var),
            (6, 0, "sw_v2dedup", self.v2_dedup_var),
            (6, 1, "sw_heapdirect", self.heap_direct_var),
            (7, 0, "sw_dstorage_barrier_prio", self.dstorage_barrier_prio_var),
            (7, 1, "sw_dstorage_land_protect", self.dstorage_land_protect_var),
        ])

        # --- 4. 线程与延迟 (threading) ---
        thr_sec1_id, thr_sec1_line = make_section("sec_thr_tuning")
        self.cores_mode_var = tk.StringVar()
        self.pipeline_drop_var = tk.StringVar()
        self.wait_spin_var = tk.StringVar()
        self.prio_boost_var = tk.StringVar()
        thr_combos = make_dropdowns([
            ("cores_mode", 0, 0, "cores_mode", self.cores_mode_var, self._t("cores_mode_opts")),
            ("pipeline_drop", 0, 1, "pipeline_drop", self.pipeline_drop_var, self._t("pipeline_drop_opts")),
            ("wait_spin_us", 1, 0, "wait_spin_us", self.wait_spin_var, self._t("wait_spin_us_opts")),
            ("prio_boost", 1, 1, "prio_boost", self.prio_boost_var, self._t("prio_boost_opts")),
        ])

        thr_sec2_id, thr_sec2_line = make_section("sec_thr_switches")
        self.submit_thread_var = tk.BooleanVar()
        self.reflex_sleep_var = tk.BooleanVar()
        self.no_tearing_var = tk.BooleanVar()
        self.simd_fma_var = tk.BooleanVar()
        self.opus_lib_var = tk.BooleanVar()
        self.frame_pacing_var = tk.BooleanVar()
        self.frame_waitable_timer_var = tk.BooleanVar()
        self.reflex_cpu_auto_var = tk.BooleanVar()
        thr_toggles = make_toggles("thr", [
            (0, 0, "sw_submit_thread", self.submit_thread_var),
            (0, 1, "sw_reflex_sleep", self.reflex_sleep_var),
            (1, 0, "sw_no_tearing", self.no_tearing_var),
            (1, 1, "sw_simd_fma", self.simd_fma_var),
            (2, 0, "sw_opus_lib", self.opus_lib_var),
            (2, 1, "sw_frame_pacing", self.frame_pacing_var),
            (3, 0, "sw_frame_waitable_timer", self.frame_waitable_timer_var),
            (3, 1, "sw_reflex_cpu_auto", self.reflex_cpu_auto_var),
        ])

        self._settings_sec_ids = [
            sec1_id, sec2_id, sec3_id,
            pipe_sec1_id, pipe_sec2_id,
            mem_sec1_id, mem_sec2_id,
            thr_sec1_id, thr_sec2_id,
        ]
        self._settings_line_ids = [
            sec1_line, sec2_line, sec3_line,
            pipe_sec1_line, pipe_sec2_line,
            mem_sec1_line, mem_sec2_line,
            thr_sec1_line, thr_sec2_line,
        ]

        subtab_groups = {
            "basic": {
                "secs": [sec1_id, sec1_line, sec2_id, sec2_line, sec3_id, sec3_line],
                "paths": path_rows,
                "combos": combo_items,
                "toggles": basic_toggle_items,
            },
            "pipeline": {
                "secs": [pipe_sec1_id, pipe_sec1_line, pipe_sec2_id, pipe_sec2_line],
                "paths": [],
                "combos": [],
                "toggles": pipe_gpu_toggles + pipe_rt_toggles,
            },
            "memory": {
                "secs": [mem_sec1_id, mem_sec1_line, mem_sec2_id, mem_sec2_line],
                "paths": [],
                "combos": mem_combos,
                "toggles": mem_toggles,
            },
            "threading": {
                "secs": [thr_sec1_id, thr_sec1_line, thr_sec2_id, thr_sec2_line],
                "paths": [],
                "combos": thr_combos,
                "toggles": thr_toggles,
            },
        }

        def hide_group(grp: dict) -> None:
            for cid in grp["secs"]:
                p.itemconfigure(cid, state="hidden")
            for lbl_id, info_oval, info_txt, ent_win, btn_win, _btn, _bw, _bh in grp["paths"]:
                p.itemconfigure(lbl_id, state="hidden")
                self._place_info_badge(p, info_oval, info_txt, -2000, -2000, False)
                p.coords(ent_win, -2000, -2000)
                p.coords(btn_win, -2000, -2000)
            for _r, _c, lbl_id, info_oval, info_txt, dd_win in grp["combos"]:
                p.itemconfigure(lbl_id, state="hidden")
                self._place_info_badge(p, info_oval, info_txt, -2000, -2000, False)
                p.coords(dd_win, -2000, -2000)
            for _r, _c, _sw, sw_win, lbl_id, info_oval, info_txt in grp["toggles"]:
                p.itemconfigure(lbl_id, state="hidden")
                self._place_info_badge(p, info_oval, info_txt, -2000, -2000, False)
                p.coords(sw_win, -2000, -2000)

        def layout_combos(items, px: int, y: int, col_w: int, col_gap: int) -> int:
            max_r = -1
            for r, c, lbl_id, info_oval, info_txt, dd_win in items:
                max_r = max(max_r, r)
                p.itemconfigure(lbl_id, state="normal")
                cx = px + c * (col_w + col_gap)
                cy = y + r * 58
                p.coords(lbl_id, cx, cy)
                lb = p.bbox(lbl_id)
                bx_info = min(cx + col_w - 16, (lb[2] + 6) if lb else (cx + 140))
                self._place_info_badge(p, info_oval, info_txt, bx_info, cy + 8, True)
                p.coords(dd_win, cx, cy + 20)
                p.itemconfigure(dd_win, width=col_w, height=32)
            return y + (max_r + 1) * 58

        def layout_toggles(items, px: int, y: int, col_w: int, col_gap: int, step: int = 29) -> int:
            max_r = -1
            for r, c, sw, sw_win, lbl_id, info_oval, info_txt in items:
                max_r = max(max_r, r)
                p.itemconfigure(lbl_id, state="normal")
                cx = px + c * (col_w + col_gap)
                cy = y + r * step
                p.coords(sw_win, cx, cy + 4)
                p.register_backdrop(sw, cx, cy + 4, 44, 22)
                p.coords(lbl_id, cx + 54, cy + 15)
                lb = p.bbox(lbl_id)
                bx_info = min(cx + col_w - 16, (lb[2] + 6) if lb else (cx + 220))
                self._place_info_badge(p, info_oval, info_txt, bx_info, cy + 15, True)
            return y + (max_r + 1) * step

        def layout_settings(pw: int) -> int:
            px = 24
            inner_w = pw - 48
            cur = self._settings_subtab
            p.clear_backdrops()
            p.coords(title_id, px, 26)
            title_bbox = p.bbox(title_id)
            tab_x = (title_bbox[2] + 16) if title_bbox else (px + 130)
            for sbtn, swin, sw_b, sh_b in subtab_wins:
                p.coords(swin, tab_x, 14)
                p.itemconfigure(swin, width=sw_b, height=sh_b)
                p.register_backdrop(sbtn, tab_x, 14, sw_b, sh_b)
                tab_x += sw_b + 6

            rx = px + inner_w - rw
            p.coords(reset_win, rx, 14)
            p.itemconfigure(reset_win, width=rw, height=rh)
            p.register_backdrop(reset_btn, rx, 14, rw, rh)

            for gkey, grp in subtab_groups.items():
                if gkey != cur:
                    hide_group(grp)

            col_gap = 20
            col_w = (inner_w - col_gap) // 2
            y = 52

            if cur == "basic":
                for sid, lid in [(sec1_id, sec1_line), (sec2_id, sec2_line), (sec3_id, sec3_line)]:
                    p.itemconfigure(sid, state="normal")
                    p.itemconfigure(lid, state="normal")
                p.coords(sec1_id, px, y)
                p.coords(sec1_line, px, y + 11, px + inner_w, y + 11)
                y += 20
                lbl_w = 148
                for lbl_id, info_oval, info_txt, ent_win, btn_win, btn, bw, bh in path_rows:
                    p.itemconfigure(lbl_id, state="normal")
                    row_h = max(30, bh)
                    ew = max(160, inner_w - lbl_w - bw - 10)
                    p.coords(lbl_id, px, y + row_h / 2)
                    lb = p.bbox(lbl_id)
                    bx_info = min(px + lbl_w - 18, (lb[2] + 6) if lb else (px + 100))
                    self._place_info_badge(p, info_oval, info_txt, bx_info, y + row_h / 2, True)
                    p.coords(ent_win, px + lbl_w, y)
                    p.itemconfigure(ent_win, width=ew, height=30)
                    bx = px + inner_w - bw
                    p.coords(btn_win, bx, y)
                    p.itemconfigure(btn_win, width=bw, height=bh)
                    p.register_backdrop(btn, bx, y, bw, bh)
                    y += row_h + 8

                y += 8
                p.coords(sec2_id, px, y)
                p.coords(sec2_line, px, y + 11, px + inner_w, y + 11)
                y += 20
                y = layout_combos(combo_items, px, y, col_w, col_gap) + 10
                p.coords(sec3_id, px, y)
                p.coords(sec3_line, px, y + 11, px + inner_w, y + 11)
                y += 18
                return layout_toggles(basic_toggle_items, px, y, col_w, col_gap, step=30) + 16

            if cur == "pipeline":
                for sid, lid in [(pipe_sec1_id, pipe_sec1_line), (pipe_sec2_id, pipe_sec2_line)]:
                    p.itemconfigure(sid, state="normal")
                    p.itemconfigure(lid, state="normal")
                p.coords(pipe_sec1_id, px, y)
                p.coords(pipe_sec1_line, px, y + 11, px + inner_w, y + 11)
                y += 18
                y = layout_toggles(pipe_gpu_toggles, px, y, col_w, col_gap, step=28) + 10
                p.coords(pipe_sec2_id, px, y)
                p.coords(pipe_sec2_line, px, y + 11, px + inner_w, y + 11)
                y += 18
                return layout_toggles(pipe_rt_toggles, px, y, col_w, col_gap, step=28) + 16

            if cur == "memory":
                for sid, lid in [(mem_sec1_id, mem_sec1_line), (mem_sec2_id, mem_sec2_line)]:
                    p.itemconfigure(sid, state="normal")
                    p.itemconfigure(lid, state="normal")
                p.coords(mem_sec1_id, px, y)
                p.coords(mem_sec1_line, px, y + 11, px + inner_w, y + 11)
                y += 20
                y = layout_combos(mem_combos, px, y, col_w, col_gap) + 12
                p.coords(mem_sec2_id, px, y)
                p.coords(mem_sec2_line, px, y + 11, px + inner_w, y + 11)
                y += 18
                return layout_toggles(mem_toggles, px, y, col_w, col_gap, step=29) + 16

            for sid, lid in [(thr_sec1_id, thr_sec1_line), (thr_sec2_id, thr_sec2_line)]:
                p.itemconfigure(sid, state="normal")
                p.itemconfigure(lid, state="normal")
            p.coords(thr_sec1_id, px, y)
            p.coords(thr_sec1_line, px, y + 11, px + inner_w, y + 11)
            y += 20
            y = layout_combos(thr_combos, px, y, col_w, col_gap) + 12
            p.coords(thr_sec2_id, px, y)
            p.coords(thr_sec2_line, px, y + 11, px + inner_w, y + 11)
            y += 18
            return layout_toggles(thr_toggles, px, y, col_w, col_gap, step=30) + 16

        p.set_layout_fn(layout_settings)

    def _build_wallpapers_widgets(self) -> None:
        t = self.theme
        p = self.wp_panel
        p.clear_backdrops()

        title_id = p.create_text(22, 24, text=self._t("wp_title"), fill="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold"), anchor="w")
        self._wp_sub_id = p.create_text(
            22, 46, text=self._t("wp_count").format(n=len(self.wallpapers)), fill="#64748B", font=("Microsoft YaHei UI", 8), anchor="w"
        )

        f_hex = tkfont.Font(font=("Consolas", 8, "bold"))
        self._wp_palette_rects = [
            p.create_rectangle(0, 0, 14, 14, fill=t["accent"], outline="#E2E8F0", width=1),
            p.create_rectangle(0, 0, 14, 14, fill=t["accent_hover"], outline=""),
            p.create_rectangle(0, 0, 14, 14, fill=t["accent_dark"], outline=BORDER_SUBTLE, width=1),
        ]
        self._wp_hex_id = p.create_text(0, 0, text=t["accent"], fill="#CBD5E1", font=f_hex, anchor="w")

        wp_dir_btn = PillButton(
            p,
            text=self._t("wp_folder"),
            command=lambda: self._open_dir(WALLPAPER_DIR),
            bg=SURFACE_BTN,
            fg="#E2E8F0",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 9),
            radius=0,
            padx=11,
            pady=5,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(wp_dir_btn, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
        dir_w, dir_h = wp_dir_btn.winfo_reqwidth(), wp_dir_btn.winfo_reqheight()
        dir_win = p.create_window(0, 0, window=wp_dir_btn, width=dir_w, height=dir_h, anchor="nw")

        wp_add_btn = PillButton(
            p,
            text=self._t("wp_add"),
            command=self._add_custom_wallpaper,
            bg=t["accent"],
            fg=t["accent_fg"],
            font=("Microsoft YaHei UI", 9, "bold"),
            radius=0,
            padx=12,
            pady=5,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(wp_add_btn, lambda: self.theme["accent"], lambda: self.theme["accent_hover"])
        self._wp_add_btn = wp_add_btn
        add_w, add_h = wp_add_btn.winfo_reqwidth(), wp_add_btn.winfo_reqheight()
        add_win = p.create_window(0, 0, window=wp_add_btn, width=add_w, height=add_h, anchor="nw")

        self.wp_wrap = tk.Frame(p, bg=SURFACE_BG)
        self.wp_scroll = tk.Canvas(self.wp_wrap, bg=SURFACE_BG, highlightthickness=0, bd=0, height=380)
        self.wp_sb = ModernScrollbar(self.wp_wrap, command=self.wp_scroll.yview, theme_fn=lambda: self.theme, bg=SURFACE_BG, width=8)
        self.wp_grid = tk.Frame(self.wp_scroll, bg=SURFACE_BG)
        self.wp_grid.bind("<Configure>", lambda _e: self.wp_scroll.configure(scrollregion=self.wp_scroll.bbox("all")))
        self.wp_scroll.create_window((0, 0), window=self.wp_grid, anchor="nw")
        self.wp_scroll.configure(yscrollcommand=self.wp_sb.set)
        self.wp_scroll.pack(side="left", fill="both", expand=True)
        self.wp_sb.pack(side="right", fill="y", padx=(8, 0))
        self._on_wp_wheel = lambda e: self.wp_scroll.yview_scroll(int(-1 * (e.delta / 120)), "units")
        for w_scroll in (p, self.wp_wrap, self.wp_scroll, self.wp_grid):
            w_scroll.bind("<MouseWheel>", self._on_wp_wheel)
        wrap_win = p.create_window(22, 66, window=self.wp_wrap, width=780, height=380, anchor="nw")
        self._wp_grid_populated = False

        def layout_wp(pw: int, avail_h: int = 720) -> int:
            px = 22
            inner_w = pw - 44
            p.clear_backdrops()
            p.coords(title_id, px, 24)
            p.coords(self._wp_sub_id, px, 46)

            ax = px + inner_w - add_w
            p.coords(add_win, ax, 16)
            p.itemconfigure(add_win, width=add_w, height=add_h)
            p.register_backdrop(wp_add_btn, ax, 16, add_w, add_h)

            dx = ax - 8 - dir_w
            p.coords(dir_win, dx, 16)
            p.itemconfigure(dir_win, width=dir_w, height=dir_h)
            p.register_backdrop(wp_dir_btn, dx, 16, dir_w, dir_h)

            hex_w = f_hex.measure("#FFFFFF")
            pal_right = dx - 16
            hx = pal_right - hex_w
            p.coords(self._wp_hex_id, hx, 30)
            sx = hx - 8
            for rect_id in reversed(self._wp_palette_rects):
                sx -= 14
                p.coords(rect_id, sx, 23, sx + 14, 37)
                sx -= 4

            scroll_h = min(400, max(240, avail_h - 216))
            p.coords(wrap_win, px, 64)
            p.itemconfigure(wrap_win, width=inner_w, height=scroll_h)

            new_cols = max(3, min(5, (inner_w - 16) // 200))
            if new_cols != self._wp_cols and self._wp_grid_populated:
                self._wp_cols = new_cols
                self._populate_wallpaper_grid()
            else:
                self._wp_cols = new_cols
            return 64 + scroll_h + 18

        p.set_layout_fn(layout_wp)

    def _detect_hw_and_last_run_async(self) -> None:
        def worker() -> None:
            logs_dir = VICTORY_HOME / "logs"
            det_gpu, det_vram_mb = detect_primary_gpu_vram_mb()
            self._detected_gpu_name = det_gpu
            self._detected_vram_mb = det_vram_mb
            gpu = det_gpu
            fps_txt = ""
            vram_txt = ""
            try:
                if logs_dir.is_dir():
                    logs = sorted(logs_dir.glob("victory-play-*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
                    if logs:
                        lp = logs[0]
                        size = lp.stat().st_size
                        with lp.open("rb") as f:
                            head = f.read(min(size, 12288)).decode("utf-8", errors="ignore")
                            if size > 32768:
                                f.seek(size - 32768)
                            tail = f.read().decode("utf-8", errors="ignore")
                        m_gpu = re.search(r'adapter="([^"]+)"', head)
                        if m_gpu:
                            gpu = m_gpu.group(1).replace("NVIDIA GeForce ", "").strip()
                        fps_matches = re.findall(r"(\d+\.\d+)\s+fps,", tail)
                        if fps_matches:
                            vals = [float(x) for x in fps_matches[-8:] if float(x) > 5.0]
                            if vals:
                                avg_fps = sum(vals) / len(vals)
                                fg_on = "VICTORY_FRAMEGEN=1" in head
                                if fg_on:
                                    fps_txt = f"{avg_fps:.1f} FPS (2× FG ~{avg_fps * 2:.0f})"
                                else:
                                    fps_txt = f"{avg_fps:.1f} FPS"
                        m_vram = re.findall(r"the card's own in use (\d+) MB", tail)
                        if m_vram:
                            vram_gb = int(m_vram[-1]) / 1024.0
                            vram_txt = f"{vram_gb:.1f} GB"
            except Exception:
                pass
            self._hw_info = (gpu, fps_txt, vram_txt)
            self.after(0, self._refresh_hw_label)

        threading.Thread(target=worker, daemon=True).start()

    def _format_hw_summary(self) -> str:
        info = getattr(self, "_hw_info", None)
        if not info or not any(info):
            return self._t("hw_ready")
        gpu, fps_txt, vram_txt = info
        lang = self.cfg.get("lang", "zh")
        parts: list[str] = []
        if gpu:
            parts.append(gpu)
        if fps_txt:
            parts.append(("上局 " if lang == "zh" else "Last ") + fps_txt)
        if vram_txt:
            parts.append(("显存 " if lang == "zh" else "VRAM ") + vram_txt)
        det_vram = getattr(self, "_detected_vram_mb", 0)
        if 0 < det_vram < 10240:
            parts.append(self._t("vram_guard_badge"))
        return " · ".join(parts) if parts else self._t("hw_ready")

    def _refresh_hw_label(self) -> None:
        if hasattr(self, "home_hw_var"):
            self.home_hw_var.set(self._format_hw_summary())
        det_vram = getattr(self, "_detected_vram_mb", 0)
        if (
            0 < det_vram < 10240
            and not getattr(self, "_disclaimer_active", False)
            and not getattr(self, "_vram_notice_shown", False)
            and not self.cfg.get("vram_notice_ack", False)
        ):
            self._vram_notice_shown = True
            self._show_vram_notice()

    def _prewarm_wallpaper_thumbs_async(self) -> None:
        if self._thumb_preloading:
            return
        self._thumb_preloading = True
        paths = list(self.wallpapers or list_wallpapers())

        def worker() -> None:
            try:
                for p in paths:
                    if p in self._thumb_pil_cache:
                        continue
                    try:
                        im = Image.open(p).convert("RGB")
                        thumb = ImageOps.fit(im, (180, 101), method=Image.Resampling.BILINEAR)
                        self._thumb_pil_cache[p] = thumb
                        if self._thumb_labels:
                            self.after(0, lambda path=p, image=thumb: self._apply_thumb(path, image))
                    except Exception:
                        pass
            finally:
                self._thumb_preloading = False

        threading.Thread(target=worker, daemon=True).start()

    def _apply_thumb(self, path: Path, im: Image.Image) -> None:
        lbl = self._thumb_labels.pop(path, None)
        if lbl is None or not lbl.winfo_exists():
            return
        ph = ImageTk.PhotoImage(im)
        self._thumb_photos.append(ph)
        lbl.configure(image=ph, text="", width=0, height=0)

    def _is_active_wallpaper(self, path: Path) -> bool:
        cur = self.cfg.get("wallpaper", "")
        if not cur:
            return False
        try:
            return Path(cur).resolve() == path.resolve()
        except Exception:
            return str(cur) == str(path)

    def _refresh_wallpaper_selection(self) -> None:
        t = self.theme
        for path, (cell, badge) in list(self._wp_cells.items()):
            if not cell.winfo_exists():
                continue
            active = self._is_active_wallpaper(path)
            cell.configure(bg=t["accent"] if active else BORDER_SUBTLE)
            if badge is not None and badge.winfo_exists():
                if active:
                    badge.configure(text=self._t("wp_active"), bg=t["accent"], fg=t["accent_fg"])
                    badge.place(relx=1.0, rely=0.0, x=-4, y=4, anchor="ne")
                else:
                    badge.place_forget()

    def _populate_wallpaper_grid(self) -> None:
        for w in self.wp_grid.winfo_children():
            w.destroy()
        self._thumb_photos.clear()
        self._thumb_labels.clear()
        self._wp_cells.clear()
        self.wallpapers = list_wallpapers()
        if hasattr(self, "_wp_sub_id"):
            self.wp_panel.itemconfigure(self._wp_sub_id, text=self._t("wp_count").format(n=len(self.wallpapers)))

        cols = max(3, self._wp_cols)
        missing = False
        for idx, p in enumerate(self.wallpapers):
            r, c = divmod(idx, cols)
            active = self._is_active_wallpaper(p)
            cell = tk.Frame(
                self.wp_grid,
                bg=self.theme["accent"] if active else BORDER_SUBTLE,
                padx=1,
                pady=1,
                cursor="hand2",
            )
            cell.grid(row=r, column=c, padx=5, pady=5)
            inner = tk.Frame(cell, bg=SURFACE_DEEP, padx=4, pady=4, cursor="hand2")
            inner.pack()
            cached = self._thumb_pil_cache.get(p)
            if cached is not None:
                ph = ImageTk.PhotoImage(cached)
                self._thumb_photos.append(ph)
                lbl = tk.Label(inner, image=ph, bg=SURFACE_DEEP, cursor="hand2")
                lbl.pack()
            else:
                missing = True
                lbl = tk.Label(inner, text="...", width=24, height=6, bg=SURFACE_DEEP, fg="#475569", cursor="hand2")
                lbl.pack()
                self._thumb_labels[p] = lbl
            badge = tk.Label(
                inner,
                text=self._t("wp_active"),
                bg=self.theme["accent"],
                fg=self.theme["accent_fg"],
                font=("Microsoft YaHei UI", 7, "bold"),
                padx=6,
                pady=1,
            )
            if active:
                badge.place(relx=1.0, rely=0.0, x=-4, y=4, anchor="ne")
            short = p.stem.replace("_landscape", "").replace("_", " ")
            txt = tk.Label(
                inner,
                text=short[:22],
                bg=SURFACE_DEEP,
                fg="#FFFFFF" if active else "#94A3B8",
                font=("Microsoft YaHei UI", 8, "bold" if active else "normal"),
                cursor="hand2",
            )
            txt.pack(pady=(4, 1))
            self._wp_cells[p] = (cell, badge)
            for w in (cell, inner, lbl, txt, badge):
                w.bind("<Button-1>", lambda *_args, path=p: self._select_wallpaper(path))
                w.bind("<MouseWheel>", self._on_wp_wheel)
            cell.bind(
                "<Enter>",
                lambda _e, path=p, cl=cell: cl.configure(bg=self.theme["accent_hover"]) if not self._is_active_wallpaper(path) else None,
            )
            cell.bind(
                "<Leave>",
                lambda _e, path=p, cl=cell: cl.configure(
                    bg=self.theme["accent"] if self._is_active_wallpaper(path) else BORDER_SUBTLE
                ),
            )
        if missing:
            self._prewarm_wallpaper_thumbs_async()

    def _build_tools_widgets(self) -> None:
        t = self.theme
        p = self.tools_panel
        p.clear_backdrops()

        title_id = p.create_text(24, 18, text=self._t("tools_title"), fill="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold"), anchor="nw")

        tool_btns = []
        for txt, cb in [
            (self._t("btn_logs"), lambda: self._open_dir(VICTORY_HOME / "logs")),
            (self._t("btn_saves"), lambda: self._open_dir(VICTORY_HOME / "data")),
            (self._t("btn_zip"), self._zip_logs),
            (self._t("btn_save"), self._save_clicked),
            (self._t("btn_disclaimer"), lambda: self._show_disclaimer(required=False)),
        ]:
            tb = PillButton(
                p,
                text=txt,
                command=cb,
                bg=SURFACE_BTN,
                fg="#F1F5F9",
                border=BORDER_SUBTLE,
                font=("Microsoft YaHei UI", 9, "bold"),
                radius=0,
                padx=14,
                pady=8,
                surface=SURFACE_BG,
            )
            SmoothHoverMixin.attach(tb, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
            bw, bh = tb.winfo_reqwidth(), tb.winfo_reqheight()
            win = p.create_window(24, 54, window=tb, width=bw, height=bh, anchor="nw")
            tool_btns.append((tb, win, bw, bh))

        extra_lbl_id = p.create_text(24, 110, text=self._t("extra_lbl"), fill="#94A3B8", font=("Microsoft YaHei UI", 9), anchor="nw")
        self.extra_var = tk.StringVar()
        extra_ent = GlassEntry(p, self.extra_var, lambda: self.theme, font=("Consolas", 9), on_change=self._refresh_preview)
        self._entries.append(extra_ent)
        extra_win = p.create_window(24, 134, window=extra_ent, width=760, height=32, anchor="nw")

        preview_lbl_id = p.create_text(24, 184, text=self._t("preview_lbl"), fill="#94A3B8", font=("Microsoft YaHei UI", 9), anchor="w")
        copy_btn = PillButton(
            p,
            text=self._t("btn_copy_cmd"),
            command=self._copy_command,
            bg=SURFACE_BTN,
            fg="#F1F5F9",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 8, "bold"),
            radius=0,
            padx=12,
            pady=4,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(copy_btn, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
        cpw, cph = copy_btn.winfo_reqwidth(), copy_btn.winfo_reqheight()
        copy_win = p.create_window(600, 174, window=copy_btn, width=cpw, height=cph, anchor="nw")

        self._preview_box = tk.Frame(p, bg=BORDER_SUBTLE, padx=1, pady=1)
        prev_inner = tk.Frame(self._preview_box, bg=SURFACE_DEEP)
        prev_inner.pack(fill="both", expand=True)
        self._preview_txt = tk.Text(
            prev_inner,
            wrap="char",
            height=5,
            bg=SURFACE_DEEP,
            fg="#CBD5E1",
            selectbackground=t["accent"],
            selectforeground=t["accent_fg"],
            font=("Consolas", 9),
            relief="flat",
            bd=8,
            highlightthickness=0,
        )
        self._preview_sb = ModernScrollbar(prev_inner, command=self._preview_txt.yview, theme_fn=lambda: self.theme, bg=SURFACE_DEEP, width=8)
        self._preview_txt.configure(yscrollcommand=self._preview_sb.set, state="disabled")
        self._preview_txt.pack(side="left", fill="both", expand=True)
        self._preview_sb.pack(side="right", fill="y")
        self.preview_var = tk.StringVar()
        preview_box_win = p.create_window(24, 208, window=self._preview_box, width=760, height=116, anchor="nw")

        def layout_tools(pw: int) -> int:
            px = 24
            inner_w = pw - 48
            p.clear_backdrops()
            p.coords(title_id, px, 18)
            y = 54
            bx = px
            row_h = 0
            for tb, win, bw, bh in tool_btns:
                if bx > px and bx + bw > px + inner_w:
                    bx = px
                    y += row_h + 8
                    row_h = 0
                p.coords(win, bx, y)
                p.itemconfigure(win, width=bw, height=bh)
                p.register_backdrop(tb, bx, y, bw, bh)
                bx += bw + 8
                row_h = max(row_h, bh)
            y += row_h + 20
            p.coords(extra_lbl_id, px, y)
            y += 24
            p.coords(extra_win, px, y)
            p.itemconfigure(extra_win, width=inner_w, height=32)
            y += 48
            p.coords(preview_lbl_id, px, y + cph / 2)
            cpx = px + inner_w - cpw
            p.coords(copy_win, cpx, y)
            p.itemconfigure(copy_win, width=cpw, height=cph)
            p.register_backdrop(copy_btn, cpx, y, cpw, cph)
            y += cph + 10
            p.coords(preview_box_win, px, y)
            p.itemconfigure(preview_box_win, width=inner_w, height=120)
            return y + 120 + 20

        p.set_layout_fn(layout_tools)

    def _set_preview_text(self, text: str) -> None:
        self.preview_var.set(text)
        if hasattr(self, "_preview_txt") and self._preview_txt.winfo_exists():
            self._preview_txt.configure(state="normal")
            self._preview_txt.delete("1.0", "end")
            self._preview_txt.insert("1.0", text)
            self._preview_txt.configure(state="disabled")

    def _load_active_wallpaper(self, animate: bool = True) -> None:
        wp = Path(self.cfg.get("wallpaper", "")) if self.cfg.get("wallpaper") else None
        if not wp or not wp.is_file():
            wp = self.wallpapers[0] if self.wallpapers else None
        if wp and wp.is_file():
            self.cfg["wallpaper"] = str(wp)
            try:
                img = Image.open(wp).convert("RGB")
                if animate and self._baked_bg is not None:
                    self._prev_baked = self._baked_bg.copy()
                    self._fade_step = 0.0
                else:
                    self._prev_baked = None
                    self._fade_step = 1.0
                self._raw_bg = img
                self._fitted_size = (0, 0)
                self._baked_src = None
                self.theme = extract_theme_colors(img)
                self._render_background(relayout=False)
                self._apply_theme_to_ui()
                if animate and self._prev_baked is not None:
                    self._animate_fade()
            except Exception:
                pass

    def _animate_fade(self) -> None:
        if self._fade_step >= 1.0:
            self._fade_step = 1.0
            self._prev_baked = None
            self._render_background(relayout=False)
            w = max(200, self.canvas.winfo_width())
            h = max(200, self.canvas.winfo_height())
            self._apply_panel_smoked_glass(w, h)
            return
        self._fade_step = min(1.0, self._fade_step + 0.14)
        self._render_background(relayout=False)
        self.after(16, self._animate_fade)

    def _apply_theme_to_ui(self) -> None:
        t = self.theme
        if hasattr(self, "nav_buttons"):
            self._restyle_topbar()
        if self._disclaimer_active and self._disclaimer_panel is not None:
            if hasattr(self, "_disclaimer_hint_id"):
                self._disclaimer_panel.itemconfigure(self._disclaimer_hint_id, fill=t["accent"])
        if hasattr(self, "_home_badge_rect"):
            self.home_left.itemconfigure(self._home_badge_rect, fill=t["accent_dark"], outline=t["accent"])
            self.home_left.itemconfigure(self._home_badge_txt, fill=t["accent"])
        if hasattr(self, "_home_status_dot") and self.game_proc is None:
            self.home_right.itemconfigure(self._home_status_dot, fill=t["accent"])
        for sid in getattr(self, "_settings_sec_ids", []):
            self.settings_panel.itemconfigure(sid, fill=t["accent"])
        self._refresh_settings_subtab_styles()
        if hasattr(self, "_wp_palette_rects"):
            cols = [t["accent"], t["accent_hover"], t["accent_dark"]]
            for rid, col in zip(self._wp_palette_rects, cols):
                self.wp_panel.itemconfigure(rid, fill=col)
            self.wp_panel.itemconfigure(self._wp_hex_id, text=t["accent"])
        if hasattr(self, "_wp_add_btn") and self._wp_add_btn.winfo_exists():
            self._wp_add_btn.configure(bg=t["accent"], fg=t["accent_fg"])
        if hasattr(self, "_preview_txt") and self._preview_txt.winfo_exists():
            self._preview_txt.configure(selectbackground=t["accent"], selectforeground=t["accent_fg"])
            self._preview_sb._draw()
        if hasattr(self, "wp_sb") and self.wp_sb.winfo_exists():
            self.wp_sb._draw()
        self.launch_btn.configure(bg=t["accent"], bg_end=t["accent_hover"], fg=t["accent_fg"])
        for sw in self._toggles:
            if sw.winfo_exists():
                sw.set_theme(t, SURFACE_BG)
        for dd in self._dropdowns:
            if dd.winfo_exists():
                dd.set_theme()
        for ent in self._entries:
            if ent.winfo_exists():
                ent.set_theme()
        self._refresh_nav_styles()
        self._refresh_preset_buttons()
        self._refresh_preview()
        self._refresh_wallpaper_selection()
        if hasattr(self, "canvas") and self._fitted_bg is not None:
            w = max(200, self.canvas.winfo_width() if self.canvas.winfo_width() > 10 else self._init_size[0])
            h = max(200, self.canvas.winfo_height() if self.canvas.winfo_height() > 10 else self._init_size[1])
            self._apply_panel_smoked_glass(w, h)

    def _recolor_tree(self, widget: tk.Widget, bg: str) -> None:
        if widget is getattr(self, "wp_grid", None):
            try:
                widget.configure(bg=bg)
            except Exception:
                pass
            return
        if isinstance(widget, (PillButton, ModernScrollbar)):
            widget.set_surface(bg)
            return
        if isinstance(widget, (tk.Frame, tk.Label, tk.Canvas)):
            cur = str(widget.cget("bg"))
            if cur not in (SURFACE_DEEP, self.theme["accent"], self.theme["accent_dark"], BORDER_SUBTLE):
                try:
                    widget.configure(bg=bg)
                except Exception:
                    pass
        for ch in widget.winfo_children():
            self._recolor_tree(ch, bg)

    def _render_background(self, relayout: bool = True) -> None:
        w = max(200, self.canvas.winfo_width())
        h = max(200, self.canvas.winfo_height())
        if w <= 1 or h <= 1:
            w, h = self._init_size

        if self._raw_bg is not None:
            if self._fitted_bg is None or self._fitted_size != (w, h):
                sw, sh = self._raw_bg.size
                scale = max(w / sw, h / sh)
                nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
                resized = self._raw_bg.resize((nw, nh), Image.Resampling.BILINEAR)
                left = max(0, (nw - w) // 2)
                top = max(0, (nh - h) // 2)
                target = resized.crop((left, top, left + w, top + h))
                self._fitted_bg = ImageEnhance.Brightness(target).enhance(0.95)
                self._fitted_size = (w, h)
                self._baked_src = None

            if self._baked_src is not self._fitted_bg or self._baked_bg is None:
                self._baked_bg = bake_backdrop(self._fitted_bg)
                self._baked_src = self._fitted_bg

            if self._prev_baked is not None and self._prev_baked.size == self._baked_bg.size and self._fade_step < 1.0:
                ease = _smoothstep(self._fade_step)
                shown = Image.blend(self._prev_baked, self._baked_bg, ease)
            else:
                shown = self._baked_bg

            if shown is not self._bg_photo_src or self._bg_item is None:
                self._bg_photo = ImageTk.PhotoImage(shown)
                self._bg_photo_src = shown
                if self._bg_item is None:
                    self._bg_item = self.canvas.create_image(0, 0, image=self._bg_photo, anchor="nw", tags="bg_img")
                    self.canvas.tag_lower(self._bg_item)
                else:
                    self.canvas.itemconfigure(self._bg_item, image=self._bg_photo)

        if relayout:
            self._layout_canvas(w, h)

    def _on_resize(self, event) -> None:
        w, h = int(event.width), int(event.height)
        if (w, h) != self._win_size:
            self._win_size = (w, h)
            if not hasattr(self, "nav_buttons"):
                return
            self._close_open_dropdown()
            self._tooltip.hide_now()
            if self._resize_job is not None:
                try:
                    self.after_cancel(self._resize_job)
                except Exception:
                    pass
            self._resize_job = self.after(35, self._finish_resize)

    def _finish_resize(self) -> None:
        self._resize_job = None
        if not self.winfo_exists():
            return
        self._render_background()
        if getattr(self, "_splash_canvas", None) is not None and not getattr(self, "_splash_done", True):
            tk.Misc.lift(self._splash_canvas)

    def _panel_rect(self, kw: dict, w: int, h: int, include_slide: bool = False) -> tuple[int, int, int, int]:
        pw = max(120, int(kw.get("width") or 400))
        ph = max(80, int(kw.get("height") or 200))
        relx = float(kw.get("relx", 0.0))
        rely = float(kw.get("rely", 0.0))
        ox = int(kw.get("x", 0))
        oy = int(kw.get("y", 0))
        if not include_slide:
            oy -= int(self._tab_slide) if kw.get("_slides", True) else 0
        anchor = kw.get("anchor", "nw")
        ax = int(relx * w + ox)
        ay = int(rely * h + oy)
        if anchor == "center":
            px, py = ax - pw // 2, ay - ph // 2
        elif anchor == "sw":
            px, py = ax, ay - ph
        elif anchor == "se":
            px, py = ax - pw, ay - ph
        else:
            px, py = ax, ay
        return px, py, pw, ph

    def _layout_canvas(self, w: int, h: int) -> None:
        self.canvas.delete("chrome")
        self.canvas.delete("shadow")
        self._shadow_entries = []
        t = self.theme

        bar_y = 36
        if self._logo_photo is not None:
            self.canvas.create_image(42, bar_y, image=self._logo_photo, anchor="center", tags="chrome")
        else:
            self.canvas.create_rectangle(26, bar_y - 13, 58, bar_y + 13, fill=t["accent"], outline="", tags="chrome")
            self.canvas.create_text(42, bar_y, text="VI", fill=t["accent_fg"], font=("Microsoft YaHei UI", 10, "bold"), tags="chrome")
        self.canvas.create_text(66, bar_y, text="VIvidia", fill="#FFFFFF", font=("Microsoft YaHei UI", 14, "bold"), anchor="w", tags="chrome")

        for off in (4, 8, 12):
            self.canvas.create_line(w - off, h - 2, w - 2, h - off, fill="#475569", width=1, tags="chrome")

        self._layout_topbar(w)

        all_panels: list[FrostedPanel] = [
            self.home_left,
            self.home_right,
            self.settings_panel,
            self.wp_panel,
            self.tools_panel,
        ]
        if self._disclaimer_panel is not None:
            all_panels.append(self._disclaimer_panel)
        if self._vram_notice_panel is not None:
            all_panels.append(self._vram_notice_panel)
        if self._fps120_notice_panel is not None:
            all_panels.append(self._fps120_notice_panel)
        dy = 0
        self._active_places: list[tuple[FrostedPanel, dict]] = []
        if self._disclaimer_active and self._disclaimer_panel is not None:
            pw = min(780, max(540, w - 80))
            self._disclaimer_panel._defer_backdrop = True
            try:
                ph = self._disclaimer_panel._layout_fn(pw, h) if self._disclaimer_panel._layout_fn else 460
            finally:
                self._disclaimer_panel._defer_backdrop = False
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27, "anchor": "center", "width": pw, "height": ph}
            kw["_slides"] = False
            self._active_places.append((self._disclaimer_panel, kw))
        elif self._vram_notice_active and self._vram_notice_panel is not None:
            pw = min(640, max(480, w - 120))
            self._vram_notice_panel._defer_backdrop = True
            try:
                ph = self._vram_notice_panel._layout_fn(pw, h) if self._vram_notice_panel._layout_fn else 270
            finally:
                self._vram_notice_panel._defer_backdrop = False
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 20, "anchor": "center", "width": pw, "height": ph}
            kw["_slides"] = False
            self._active_places.append((self._vram_notice_panel, kw))
        elif self._fps120_notice_active and self._fps120_notice_panel is not None:
            pw = min(620, max(480, w - 120))
            self._fps120_notice_panel._defer_backdrop = True
            try:
                ph = self._fps120_notice_panel._layout_fn(pw, h) if self._fps120_notice_panel._layout_fn else 250
            finally:
                self._fps120_notice_panel._defer_backdrop = False
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 20, "anchor": "center", "width": pw, "height": ph}
            kw["_slides"] = False
            self._active_places.append((self._fps120_notice_panel, kw))
        elif self.current_tab == "home":
            lw, lh = self._home_left_size
            rw, rh = self._home_right_size
            max_lw = max(460, w - rw - 76)
            lw = min(lw, max_lw)
            kw1 = {"in_": self.canvas, "relx": 0.0, "rely": 1.0, "x": 28, "y": -28 + dy, "anchor": "sw", "width": lw, "height": lh}
            kw2 = {"in_": self.canvas, "relx": 1.0, "rely": 1.0, "x": -28, "y": -28 + dy, "anchor": "se", "width": rw, "height": rh}
            self._active_places.extend([(self.home_left, kw1), (self.home_right, kw2)])
        elif self.current_tab == "settings":
            pw = min(860, max(660, w - 80))
            self.settings_panel._defer_backdrop = True
            try:
                ph = self.settings_panel._layout_fn(pw) if self.settings_panel._layout_fn else 510
            finally:
                self.settings_panel._defer_backdrop = False
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": pw, "height": ph}
            self._active_places.append((self.settings_panel, kw))
        elif self.current_tab == "wallpapers":
            pw = min(900, max(660, w - 80))
            self.wp_panel._defer_backdrop = True
            try:
                ph = self.wp_panel._layout_fn(pw, h) if self.wp_panel._layout_fn else 470
            finally:
                self.wp_panel._defer_backdrop = False
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": pw, "height": ph}
            self._active_places.append((self.wp_panel, kw))
        elif self.current_tab == "tools":
            pw = min(860, max(660, w - 80))
            self.tools_panel._defer_backdrop = True
            try:
                ph = self.tools_panel._layout_fn(pw) if self.tools_panel._layout_fn else 370
            finally:
                self.tools_panel._defer_backdrop = False
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": pw, "height": ph}
            self._active_places.append((self.tools_panel, kw))

        active_set = {panel for panel, _ in self._active_places}
        for p in all_panels:
            if p not in active_set:
                p.place_forget()

        self._apply_panel_smoked_glass(w, h)
        for panel, kw in self._active_places:
            place_kw = {k: v for k, v in kw.items() if k != "_slides"}
            panel.place(**place_kw)

        for _panel, kw in self._active_places:
            px, py, pw, ph = self._panel_rect(kw, w, h, include_slide=False)
            sh_photo = get_card_shadow(pw, ph, pad=18)
            cx = px + pw / 2
            base_cy = py + ph / 2 + 6
            sh_id = self.canvas.create_image(cx, base_cy, image=sh_photo, anchor="center", tags="shadow")
            self._shadow_entries.append((sh_id, cx, base_cy))

        if self._bg_item is not None:
            self.canvas.tag_lower(self._bg_item)
        self.canvas.tag_raise("chrome")
        self.canvas.tag_raise(self._nav_item)
        self.canvas.tag_raise("barbtn")
        self.canvas.tag_raise("toast")

    def _get_smoked_crop(self, bg: Image.Image, px: int, py: int, pw: int, ph: int) -> tuple[Image.Image, str]:
        key = (id(bg), px, py, pw, ph)
        cached = self._smoked_cache.get(key)
        if cached is not None:
            return cached
        if len(self._smoked_cache) > 28:
            self._smoked_cache.clear()
        res = bake_smoked_crop(bg, px, py, pw, ph)
        self._smoked_cache[key] = res
        return res

    def _apply_panel_smoked_glass(self, w: int, h: int) -> None:
        """为当前显示卡片生成极净烟熏黑玻璃底板。"""
        bg = self._baked_bg if self._baked_bg is not None else self._fitted_bg
        if bg is None or bg.size != (w, h):
            return
        for panel, kw in getattr(self, "_active_places", []):
            if not panel.winfo_exists():
                continue
            px, py, pw, ph = self._panel_rect(kw, w, h, include_slide=False)
            smoked, local_tint = self._get_smoked_crop(bg, px, py, pw, ph)
            panel.set_frosted(smoked, local_tint)
            if panel is self.wp_panel:
                self._recolor_tree(self.wp_wrap, local_tint)

    def _t(self, key: str):
        lang = self.cfg.get("lang", "zh")
        return I18N.get(lang, I18N["zh"]).get(key, key)

    def _show_disclaimer(self, required: bool = True) -> bool:
        self._close_open_dropdown()
        t = self.theme
        if self._disclaimer_panel is not None:
            try:
                self._disclaimer_panel.destroy()
            except Exception:
                pass
            self._disclaimer_panel = None

        self._disclaimer_active = True
        self._disclaimer_required = required
        panel = FrostedPanel(self.canvas, border_color=BORDER_SUBTLE, bg=SURFACE_BG, padx=22, pady=18)
        self._disclaimer_panel = panel

        title_id = panel.create_text(22, 28, text=self._t("disc_title"), fill="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold"), anchor="w")

        lang_sw = PillButton(
            panel,
            text=self._t("lang_btn"),
            command=lambda: self._switch_disclaimer_lang(required),
            bg=SURFACE_BTN,
            fg="#FFFFFF",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 9, "bold"),
            radius=0,
            padx=10,
            pady=4,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(lang_sw, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
        lsw, lsh = lang_sw.winfo_reqwidth(), lang_sw.winfo_reqheight()
        lang_win = panel.create_window(0, 0, window=lang_sw, width=lsw, height=lsh, anchor="nw")

        self._disclaimer_hint_id = panel.create_text(22, 54, text=self._t("disc_hint"), fill=t["accent"], font=("Microsoft YaHei UI", 9), anchor="nw")
        prog_id = panel.create_text(0, 54, text="", fill="#94A3B8", font=("Microsoft YaHei UI", 8, "bold"), anchor="ne")

        box = tk.Frame(panel, bg=BORDER_SUBTLE, padx=1, pady=1)
        inner = tk.Frame(box, bg=SURFACE_DEEP)
        inner.pack(fill="both", expand=True)

        txt = tk.Text(
            inner,
            wrap="word",
            height=18,
            bg=SURFACE_DEEP,
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 9),
            relief="flat",
            bd=12,
            spacing2=2,
            highlightthickness=0,
        )
        sb = ModernScrollbar(inner, command=txt.yview, theme_fn=lambda: self.theme, bg=SURFACE_DEEP, width=8)

        agree_btn = PillButton(
            panel,
            text=self._t("disc_agree"),
            bg=t["accent"] if not required else "#1A202C",
            fg=t["accent_fg"] if not required else "#64748B",
            font=("Microsoft YaHei UI", 10, "bold"),
            radius=0,
            padx=18,
            pady=8,
            surface=SURFACE_BG,
        )
        agree_btn.configure(state="disabled" if required else "normal")

        def close_disclaimer() -> None:
            self._disclaimer_active = False
            if self._disclaimer_panel is not None:
                self._disclaimer_panel.destroy()
                self._disclaimer_panel = None
            self._render_background(relayout=True)

        def on_agree() -> None:
            self.cfg["disclaimer_accepted"] = True
            self._save_config(silent=True)
            close_disclaimer()

        def on_decline() -> None:
            if required:
                self.destroy()
            else:
                close_disclaimer()

        agree_btn.configure(command=on_agree)
        decline_btn = PillButton(
            panel,
            text=self._t("disc_decline") if required else self._t("disc_close"),
            command=on_decline,
            bg=SURFACE_BTN,
            fg="#E2E8F0",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 9),
            radius=0,
            padx=14,
            pady=8,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(decline_btn, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)

        unlocked_state = {"done": not required}

        def unlock_if_bottom(*_args) -> None:
            if not txt.winfo_exists() or not panel.winfo_exists():
                return
            _, bottom = txt.yview()
            pct = min(100, max(0, int(round(bottom * 100))))
            if required:
                if bottom >= 0.96 or unlocked_state["done"]:
                    unlocked_state["done"] = True
                    panel.itemconfigure(prog_id, text=self._t("disc_unlocked"), fill="#22C55E")
                    agree_btn.configure(state="normal", bg=self.theme["accent"], fg=self.theme["accent_fg"])
                else:
                    panel.itemconfigure(prog_id, text=self._t("disc_progress").format(pct=pct), fill="#94A3B8")

        def on_yscroll(*args) -> None:
            sb.set(*args)
            unlock_if_bottom()

        txt.configure(yscrollcommand=on_yscroll)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        lang = self.cfg.get("lang", "zh")
        txt.insert("1.0", DISCLAIMER_TEXT.get(lang, DISCLAIMER_TEXT["zh"]))
        txt.configure(state="disabled")

        box_win = panel.create_window(22, 80, window=box, width=680, height=310, anchor="nw")
        abw, abh = agree_btn.winfo_reqwidth(), agree_btn.winfo_reqheight()
        dbw, dbh = decline_btn.winfo_reqwidth(), decline_btn.winfo_reqheight()
        dec_win = panel.create_window(22, 404, window=decline_btn, width=dbw, height=dbh, anchor="nw")
        agr_win = panel.create_window(500, 404, window=agree_btn, width=abw, height=abh, anchor="nw")

        def layout_disc(pw: int, avail_h: int = 720) -> int:
            px = 22
            inner_w = pw - 44
            panel.clear_backdrops()
            panel.coords(title_id, px, 28)
            lx = px + inner_w - lsw
            panel.coords(lang_win, lx, 15)
            panel.itemconfigure(lang_win, width=lsw, height=lsh)
            panel.register_backdrop(lang_sw, lx, 15, lsw, lsh)
            panel.coords(self._disclaimer_hint_id, px, 54)
            panel.coords(prog_id, px + inner_w, 55)
            box_h = min(336, max(200, avail_h - 270))
            panel.coords(box_win, px, 80)
            panel.itemconfigure(box_win, width=inner_w, height=box_h)
            by = 80 + box_h + 14
            panel.coords(dec_win, px, by)
            panel.itemconfigure(dec_win, width=dbw, height=dbh)
            panel.register_backdrop(decline_btn, px, by, dbw, dbh)
            ax = px + inner_w - abw
            panel.coords(agr_win, ax, by)
            panel.itemconfigure(agr_win, width=abw, height=abh)
            panel.register_backdrop(agree_btn, ax, by, abw, abh)
            return by + max(dbh, abh) + 18

        panel.set_layout_fn(layout_disc)
        self._render_background(relayout=True)
        self.after(60, unlock_if_bottom)
        return True

    def _switch_disclaimer_lang(self, required: bool) -> None:
        self._toggle_language()
        if self._disclaimer_active:
            self._show_disclaimer(required=required)

    def _show_vram_notice(self) -> None:
        self._close_open_dropdown()
        t = self.theme
        if self._vram_notice_panel is not None:
            try:
                self._vram_notice_panel.destroy()
            except Exception:
                pass
            self._vram_notice_panel = None

        det_gpu = getattr(self, "_detected_gpu_name", "") or "GPU"
        det_vram = getattr(self, "_detected_vram_mb", 0)
        self._vram_notice_active = True
        panel = FrostedPanel(self.canvas, border_color=t["accent"], bg=SURFACE_BG, padx=24, pady=20)
        self._vram_notice_panel = panel

        badge_id = panel.create_text(
            24,
            24,
            text=self._t("vram_guard_badge").upper(),
            fill=t["accent"],
            font=("Microsoft YaHei UI", 8, "bold"),
            anchor="w",
        )
        title_id = panel.create_text(
            24,
            48,
            text=self._t("vram_guard_title"),
            fill="#FFFFFF",
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        )
        lang_sw = PillButton(
            panel,
            text=self._t("lang_btn"),
            command=self._switch_vram_notice_lang,
            bg=SURFACE_BTN,
            fg="#FFFFFF",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 9, "bold"),
            radius=0,
            padx=10,
            pady=4,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(lang_sw, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
        lsw, lsh = lang_sw.winfo_reqwidth(), lang_sw.winfo_reqheight()
        lang_win = panel.create_window(520, 16, window=lang_sw, width=lsw, height=lsh, anchor="nw")

        msg_text = self._t("vram_guard_msg").format(gpu=det_gpu, vram_gb=det_vram / 1024.0)
        body_id = panel.create_text(
            24,
            78,
            text=msg_text,
            fill="#CBD5E1",
            font=("Microsoft YaHei UI", 9),
            anchor="nw",
            width=560,
        )
        ok_btn = PillButton(
            panel,
            text=self._t("vram_guard_ok"),
            command=self._dismiss_vram_notice,
            bg=t["accent"],
            fg=t["accent_fg"],
            border="",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=24,
            pady=8,
            radius=0,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(ok_btn, lambda: t["accent"], lambda: t["accent_hover"])
        obw, obh = ok_btn.winfo_reqwidth(), ok_btn.winfo_reqheight()
        ok_win = panel.create_window(460, 210, window=ok_btn, width=obw, height=obh, anchor="nw")

        def layout_vram(pw: int, _avail_h: int = 720) -> int:
            px = 24
            inner_w = pw - 48
            panel.clear_backdrops()
            panel.coords(badge_id, px, 24)
            panel.coords(title_id, px, 48)
            lx = px + inner_w - lsw
            panel.coords(lang_win, lx, 16)
            panel.itemconfigure(lang_win, width=lsw, height=lsh)
            panel.register_backdrop(lang_sw, lx, 16, lsw, lsh)
            panel.coords(body_id, px, 78)
            panel.itemconfigure(body_id, width=inner_w)
            bbox = panel.bbox(body_id)
            body_bottom = bbox[3] if bbox else 178
            by = body_bottom + 22
            ox = px + inner_w - obw
            panel.coords(ok_win, ox, by)
            panel.itemconfigure(ok_win, width=obw, height=obh)
            panel.register_backdrop(ok_btn, ox, by, obw, obh)
            return by + obh + 22

        panel.set_layout_fn(layout_vram)
        self._render_background(relayout=True)

    def _switch_vram_notice_lang(self) -> None:
        self._toggle_language()
        if self._vram_notice_active:
            self._show_vram_notice()

    def _dismiss_vram_notice(self) -> None:
        self._vram_notice_active = False
        self.cfg["vram_notice_ack"] = True
        self._save_config(silent=True)
        if self._vram_notice_panel is not None:
            try:
                self._vram_notice_panel.destroy()
            except Exception:
                pass
            self._vram_notice_panel = None
        self._render_background(relayout=True)

    def _show_fps120_notice(self) -> None:
        self._close_open_dropdown()
        t = self.theme
        if self._fps120_notice_panel is not None:
            try:
                self._fps120_notice_panel.destroy()
            except Exception:
                pass
            self._fps120_notice_panel = None

        self._fps120_notice_active = True
        panel = FrostedPanel(self.canvas, border_color=t["accent"], bg=SURFACE_BG, padx=24, pady=20)
        self._fps120_notice_panel = panel

        badge_id = panel.create_text(
            24,
            24,
            text=self._t("fps120_badge").upper(),
            fill=t["accent"],
            font=("Microsoft YaHei UI", 8, "bold"),
            anchor="w",
        )
        title_id = panel.create_text(
            24,
            48,
            text=self._t("fps120_title"),
            fill="#FFFFFF",
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        )
        lang_sw = PillButton(
            panel,
            text=self._t("lang_btn"),
            command=self._switch_fps120_notice_lang,
            bg=SURFACE_BTN,
            fg="#FFFFFF",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 9, "bold"),
            radius=0,
            padx=10,
            pady=4,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(lang_sw, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
        lsw, lsh = lang_sw.winfo_reqwidth(), lang_sw.winfo_reqheight()
        lang_win = panel.create_window(520, 16, window=lang_sw, width=lsw, height=lsh, anchor="nw")

        body_id = panel.create_text(
            24,
            78,
            text=self._t("fps120_msg"),
            fill="#CBD5E1",
            font=("Microsoft YaHei UI", 9),
            anchor="nw",
            width=540,
        )
        use60_btn = PillButton(
            panel,
            text=self._t("fps120_use60"),
            command=self._fps120_choose_60,
            bg=t["accent"],
            fg=t["accent_fg"],
            border="",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=18,
            pady=8,
            radius=0,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(use60_btn, lambda: t["accent"], lambda: t["accent_hover"])
        u6w, u6h = use60_btn.winfo_reqwidth(), use60_btn.winfo_reqheight()
        use60_win = panel.create_window(220, 200, window=use60_btn, width=u6w, height=u6h, anchor="nw")

        keep120_btn = PillButton(
            panel,
            text=self._t("fps120_keep120"),
            command=self._dismiss_fps120_notice,
            bg=SURFACE_BTN,
            fg="#FFFFFF",
            border=BORDER_SUBTLE,
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=18,
            pady=8,
            radius=0,
            surface=SURFACE_BG,
        )
        SmoothHoverMixin.attach(keep120_btn, lambda: SURFACE_BTN, lambda: SURFACE_BTN_HOVER)
        k12w, k12h = keep120_btn.winfo_reqwidth(), keep120_btn.winfo_reqheight()
        keep120_win = panel.create_window(420, 200, window=keep120_btn, width=k12w, height=k12h, anchor="nw")

        def layout_fps120(pw: int, _avail_h: int = 720) -> int:
            px = 24
            inner_w = pw - 48
            panel.clear_backdrops()
            panel.coords(badge_id, px, 24)
            panel.coords(title_id, px, 48)
            lx = px + inner_w - lsw
            panel.coords(lang_win, lx, 16)
            panel.itemconfigure(lang_win, width=lsw, height=lsh)
            panel.register_backdrop(lang_sw, lx, 16, lsw, lsh)
            panel.coords(body_id, px, 78)
            panel.itemconfigure(body_id, width=inner_w)
            bbox = panel.bbox(body_id)
            body_bottom = bbox[3] if bbox else 172
            by = body_bottom + 22
            kx = px + inner_w - k12w
            ux = kx - 12 - u6w
            panel.coords(use60_win, ux, by)
            panel.itemconfigure(use60_win, width=u6w, height=u6h)
            panel.register_backdrop(use60_btn, ux, by, u6w, u6h)
            panel.coords(keep120_win, kx, by)
            panel.itemconfigure(keep120_win, width=k12w, height=k12h)
            panel.register_backdrop(keep120_btn, kx, by, k12w, k12h)
            return by + max(u6h, k12h) + 22

        panel.set_layout_fn(layout_fps120)
        self._render_background(relayout=True)

    def _switch_fps120_notice_lang(self) -> None:
        self._toggle_language()

    def _fps120_choose_60(self) -> None:
        self.cfg["fps"] = "60"
        self._prev_fps_val = "60"
        self._sync_from_cfg()
        self._refresh_preset_buttons()
        self._save_config(silent=True)
        self._dismiss_fps120_notice()

    def _dismiss_fps120_notice(self) -> None:
        self._fps120_notice_active = False
        if self._fps120_notice_panel is not None:
            try:
                self._fps120_notice_panel.destroy()
            except Exception:
                pass
            self._fps120_notice_panel = None
        self._render_background(relayout=True)

    def _toggle_language(self) -> None:
        self._tooltip.hide_now()
        self._close_open_dropdown()
        self._collect_to_cfg()
        self.cfg["lang"] = "en" if self.cfg.get("lang", "zh") == "zh" else "zh"
        self._save_config(silent=True)
        self._rebuild_panels_for_language()

    def _rebuild_panels_for_language(self) -> None:
        for k, key in [
            ("home", "nav_home"),
            ("settings", "nav_settings"),
            ("wallpapers", "nav_wallpapers"),
            ("tools", "nav_tools"),
        ]:
            self.nav_buttons[k].configure(text=self._t(key))
        self.next_wp_btn.configure(text=self._t("next_wp"))
        self.lang_btn.configure(text=self._t("lang_btn"))

        self._toggles.clear()
        self._dropdowns.clear()
        self._entries.clear()
        for panel in (self.home_left, self.home_right, self.settings_panel, self.wp_panel, self.tools_panel):
            panel.reset()
        self._build_home_widgets()
        self._build_settings_widgets()
        self._build_wallpapers_widgets()
        self._build_tools_widgets()
        self._sync_from_cfg()
        self._apply_theme_to_ui()
        self._render_background(relayout=True)
        if self.current_tab == "wallpapers":
            self._populate_wallpaper_grid()
            self._wp_grid_populated = True
        self._refresh_hw_label()
        if getattr(self, "_vram_notice_active", False):
            self._show_vram_notice()
        if getattr(self, "_fps120_notice_active", False):
            self._show_fps120_notice()
        if getattr(self, "_disclaimer_active", False):
            self._show_disclaimer(required=getattr(self, "_disclaimer_required", True))

    def _show_tab(self, tab: str) -> None:
        if self._disclaimer_active or tab == self.current_tab:
            return
        self._tooltip.hide_now()
        self._close_open_dropdown()
        self.current_tab = tab
        if tab == "wallpapers" and not self._wp_grid_populated:
            self._populate_wallpaper_grid()
            self._wp_grid_populated = True
        self._tab_slide = 0.0
        self._refresh_nav_styles()
        self._render_background(relayout=True)

    def _start_tab_slide(self, distance: float = 0.0, duration: float = 0.0) -> None:
        self._tab_slide = 0.0

    def _animate_tab_slide(self, gen: int) -> None:
        if gen != self._tab_slide_gen:
            return
        t = min(1.0, (time.perf_counter() - self._tab_slide_start) / self._tab_slide_dur)
        base_y = -28 if self.current_tab == "home" else 27
        places = getattr(self, "_active_places", [])
        if t >= 1.0:
            self._tab_slide = 0.0
            for p, _ in places:
                p.place_configure(y=base_y)
            for sh_id, cx, base_cy in self._shadow_entries:
                self.canvas.coords(sh_id, cx, base_cy)
            return
        ease = 1.0 - (1.0 - t) ** 3
        dy = int(round(self._tab_slide_dist * (1.0 - ease)))
        self._tab_slide = float(dy)
        for p, _ in places:
            p.place_configure(y=base_y + dy)
        for sh_id, cx, base_cy in self._shadow_entries:
            self.canvas.coords(sh_id, cx, base_cy + dy)
        self.after(8, lambda g=gen: self._animate_tab_slide(g))

    def _nav_target(self) -> tuple[float, float] | None:
        b = self.nav_buttons.get(self.current_tab)
        if b is None or b.w <= 0 or b.cx <= 0:
            return None
        return (b.cx - b.w / 2, b.cx + b.w / 2)

    def _draw_nav_indicator(self) -> None:
        if self._nav_ind is None:
            return
        left, right = self._nav_ind
        t = self.theme
        img = pill_gradient_image(max(8, int(round(right - left))), 32, 0, hex_to_rgb(t["accent"]), hex_to_rgb(t["accent_hover"]))
        self._nav_photo = ImageTk.PhotoImage(img)
        self.canvas.itemconfigure(self._nav_item, image=self._nav_photo)
        self.canvas.coords(self._nav_item, (left + right) / 2, 36)
        for b in self.nav_buttons.values():
            bl, br = b.cx - b.w / 2, b.cx + b.w / 2
            b.set_cover(max(0.0, min(right, br) - max(left, bl)) / max(1.0, br - bl))

    def _nav_animate(self, snap: bool = False) -> None:
        target = self._nav_target()
        if target is None:
            return
        if snap or self._nav_ind is None:
            self._nav_anim = None
            self._nav_gen += 1
            self._nav_ind = target
            self._draw_nav_indicator()
            return
        self._nav_gen += 1
        self._nav_anim = (time.perf_counter(), self._nav_ind, target)
        self.after(16, lambda g=self._nav_gen: self._nav_step(g))

    def _nav_step(self, gen: int) -> None:
        if gen != self._nav_gen or self._nav_anim is None:
            return
        start, src, dst = self._nav_anim
        dst = self._nav_target() or dst
        t = min(1.0, (time.perf_counter() - start) / 0.36)
        u = t - 1.0
        e = 1.0 + 2.1 * u**3 + 1.1 * u**2
        self._nav_ind = (src[0] + (dst[0] - src[0]) * e, src[1] + (dst[1] - src[1]) * e)
        if t >= 1.0:
            self._nav_ind = dst
            self._nav_anim = None
        self._draw_nav_indicator()
        if t < 1.0:
            self.after(16, lambda g=gen: self._nav_step(g))

    def _restyle_topbar(self) -> None:
        for b in self._bar_buttons:
            b.render(force=True)
        self._draw_nav_indicator()

    def _layout_topbar(self, w: int) -> None:
        bar_y = 36
        right = w - 30
        self.close_btn.place(right - self.close_btn.w / 2, bar_y)
        x = right - self.close_btn.w - 8
        self.min_btn.place(x - self.min_btn.w / 2, bar_y)
        x -= self.min_btn.w + 16
        self.next_wp_btn.place(x - self.next_wp_btn.w / 2, bar_y)
        x -= self.next_wp_btn.w + 8
        self.lang_btn.place(x - self.lang_btn.w / 2, bar_y)
        x -= self.lang_btn.w
        navs = list(self.nav_buttons.values())
        gap = 6
        total = sum(b.w for b in navs) + gap * (len(navs) - 1)
        left_bound, right_bound = 176, x - 16
        cur = max(left_bound, (left_bound + right_bound - total) / 2)
        for b in navs:
            b.place(cur + b.w / 2, bar_y)
            cur += b.w + gap
        if self._nav_anim is None:
            self._nav_animate(snap=True)

    def _refresh_nav_styles(self) -> None:
        if hasattr(self, "nav_buttons"):
            self._nav_animate()

    def _refresh_preset_buttons(self) -> None:
        t = self.theme
        matched = self._matched_preset()
        for name, b in self.home_preset_btns.items():
            if name == matched:
                b.configure(bg=t["accent"], fg=t["accent_fg"], border=t["accent_hover"])
            else:
                b.configure(bg=SURFACE_BTN, fg="#CBD5E1", border=BORDER_SUBTLE)

    def _matched_preset(self) -> str | None:
        for name, preset in PRESETS:
            if all(self.cfg.get(k) == v for k, v in preset.items()):
                return name
        return None

    def _tick_pulse(self) -> None:
        if self.current_tab == "home" and not self._disclaimer_active:
            if self.game_proc is None:
                self._pulse_phase = (self._pulse_phase + 0.10) % (2 * math.pi)
                s = (math.sin(self._pulse_phase) + 1.0) * 0.5
                ht = 1.0 if self._launch_hover else 0.0
                self._launch_hover_t += (ht - self._launch_hover_t) * 0.25
                mix_t = min(1.0, s * 0.28 + self._launch_hover_t * 0.72)
                c1 = rgb_to_hex(mix_rgb(hex_to_rgb(self.theme["accent"]), hex_to_rgb(self.theme["accent_hover"]), mix_t))
                c2 = rgb_to_hex(mix_rgb(hex_to_rgb(self.theme["accent_hover"]), (255, 255, 255), mix_t * 0.18))

                self._sheen_timer = (self._sheen_timer + 0.033) % 4.6
                if self._sheen_timer < 0.75:
                    sheen_pos = -0.35 + (self._sheen_timer / 0.75) * 1.75
                else:
                    sheen_pos = None

                self.launch_btn._fill = c1
                self.launch_btn._fill_end = c2
                self.launch_btn.set_sheen(sheen_pos)
            else:
                self._pulse_phase = (self._pulse_phase + 0.16) % (2 * math.pi)
                s = (math.sin(self._pulse_phase) + 1.0) * 0.5
                dot_c = rgb_to_hex(mix_rgb((16, 120, 60), (52, 211, 153), s))
                self.home_right.itemconfigure(self._home_status_dot, fill=dot_c)
        self.after(33, self._tick_pulse)

    def _next_wallpaper(self) -> None:
        if self._disclaimer_active:
            return
        self.wallpapers = list_wallpapers()
        if not self.wallpapers:
            return
        cur = Path(self.cfg.get("wallpaper", ""))
        try:
            idx = (self.wallpapers.index(cur) + 1) % len(self.wallpapers)
        except ValueError:
            idx = 0
        self._select_wallpaper(self.wallpapers[idx])

    def _select_wallpaper(self, path: Path) -> None:
        self.cfg["wallpaper"] = str(path)
        self._save_config(silent=True)
        self._load_active_wallpaper(animate=True)
        self._refresh_wallpaper_selection()

    def _add_custom_wallpaper(self) -> None:
        path = filedialog.askopenfilename(
            title=self._t("dlg_wp"),
            filetypes=[("Image", "*.jpg *.jpeg *.png *.webp *.bmp"), ("All", "*.*")],
        )
        if not path:
            return
        src = Path(path)
        WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
        dst = WALLPAPER_DIR / src.name
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        self._thumb_pil_cache.pop(dst, None)
        self._populate_wallpaper_grid()
        self._select_wallpaper(dst)
        self.show_toast(self._t("wp_added"), kind="success")

    def _map_opt_label(self, opts_key: str, base_map: list[tuple[str, str]], value: str) -> str:
        labels = self._t(opts_key)
        for idx, (_, val) in enumerate(base_map):
            if val == value and idx < len(labels):
                return labels[idx]
        return labels[0]

    def _map_opt_value(self, opts_key: str, base_map: list[tuple[str, str]], label: str) -> str:
        labels = self._t(opts_key)
        for idx, lbl in enumerate(labels):
            if lbl == label and idx < len(base_map):
                return base_map[idx][1]
        return base_map[0][1]

    def _sync_from_cfg(self) -> None:
        self.victory_var.set(self.cfg.get("victory_exe", ""))
        self.game_var.set(self.cfg.get("game_exe", ""))
        self.console_var.set(self._map_opt_label("console_opts", CONSOLE_MAP, self.cfg.get("console", "series-x")))
        self.res_var.set(self._map_opt_label("res_opts", RES_MAP, self.cfg.get("resolution", "1440")))
        self.disp_var.set(self._map_opt_label("disp_opts", DISP_MAP, self.cfg.get("display_mode", "borderless")))
        fps_val = str(self.cfg.get("fps", "60"))
        if fps_val == "1000":
            fps_val = "60"
            self.cfg["fps"] = "60"
        self._prev_fps_val = fps_val
        self.fps_var.set(self._map_opt_label("fps_opts", FPS_MAP, fps_val))
        dlss_val = self.cfg.get("dlss", "balanced")
        if dlss_val == "off":
            dlss_val = "dlaa"
            self.cfg["dlss"] = "dlaa"
        self.dlss_var.set(self._map_opt_label("dlss_opts", DLSS_MAP, dlss_val))
        self.fg_var.set(self._map_opt_label("fg_opts", FG_MAP, str(self.cfg.get("framegen", "2"))))
        self.fg_type_var.set(self._map_opt_label("fg_type_opts", FG_TYPE_MAP, self.cfg.get("fg_type", "auto")))
        self.fg_backend_var.set(self._map_opt_label("fg_backend_opts", FG_BACKEND_MAP, self.cfg.get("fg_backend", "streamline")))
        self.auto_fit_var.set(bool(self.cfg.get("auto_fit_window", True)))
        self.rt_var.set(bool(self.cfg.get("ray_tracing", True)))
        self.copy_top_var.set(bool(self.cfg.get("copy_top", True)))
        self.obj_direct_var.set(bool(self.cfg.get("object_direct", True)))
        self.copies_gfx_var.set(bool(self.cfg.get("copies_on_graphics", True)))
        self.send_prep_var.set(bool(self.cfg.get("send_as_prepared", True)))
        self.v2_dedup_var.set(bool(self.cfg.get("v2_bind_dedup", True)))
        self.heap_direct_var.set(bool(self.cfg.get("heap_direct", True)))
        self.fast_warmup_var.set(bool(self.cfg.get("fast_warmup", False)))
        self.preload_var.set(bool(self.cfg.get("preload", False)))
        self.keep_gfx_var.set(bool(self.cfg.get("keep_gfx_pipelines", True)))
        self.async_res_var.set(bool(self.cfg.get("async_resident", True)))
        self.bufahead_var.set(bool(self.cfg.get("bufahead", True)))
        self.wcdemand_fast_var.set(bool(self.cfg.get("wcdemand_fast", True)))
        self.texheap_fast_var.set(bool(self.cfg.get("texheap_fast_search", True)))
        self.guest_read_var.set(bool(self.cfg.get("guest_read_fast", True)))
        self.inflate_cache_var.set(self._map_opt_label("inflate_cache_opts", INFLATE_CACHE_MAP, str(self.cfg.get("inflate_cache_mb", "auto"))))
        self.wc_keep_var.set(self._map_opt_label("wc_keep_opts", WC_KEEP_MAP, str(self.cfg.get("wc_keep_mb", "64"))))
        self.cores_mode_var.set(self._map_opt_label("cores_mode_opts", CORES_MODE_MAP, str(self.cfg.get("cores_mode", "free"))))
        self.pipeline_drop_var.set(self._map_opt_label("pipeline_drop_opts", PIPELINE_DROP_MAP, str(self.cfg.get("pipeline_drop_ms", "0"))))
        self.tex_detail_var.set(self._map_opt_label("tex_detail_opts", TEX_DETAIL_MAP, str(self.cfg.get("tex_detail", "auto"))))
        self.copy_par_threads_var.set(self._map_opt_label("copy_par_threads_opts", COPY_PAR_THREADS_MAP, str(self.cfg.get("copy_par_threads", "4"))))
        self.wait_spin_var.set(self._map_opt_label("wait_spin_us_opts", WAIT_SPIN_MAP, str(self.cfg.get("wait_spin_us", "0"))))
        self.prio_boost_var.set(self._map_opt_label("prio_boost_opts", PRIO_BOOST_MAP, str(self.cfg.get("prio_boost", "default"))))
        self.keep_drawn_var.set(bool(self.cfg.get("keep_drawn_pipelines", True)))
        self.opt_copy_batch_var.set(bool(self.cfg.get("opt_copy_batch", True)))
        self.opt_view_mirror_var.set(bool(self.cfg.get("opt_view_mirror", True)))
        self.opt_list_reuse_var.set(bool(self.cfg.get("opt_list_reuse", True)))
        self.opt_release_held_var.set(bool(self.cfg.get("opt_release_held", True)))
        self.opt_skip_lists_var.set(bool(self.cfg.get("opt_skip_untouched_lists", True)))
        self.fast_heap_tables_var.set(bool(self.cfg.get("fast_heap_tables", True)))
        self.heapfeed_dedup_var.set(bool(self.cfg.get("heapfeed_dedup", True)))
        self.cull_first_var.set(bool(self.cfg.get("cull_first", True)))
        self.desc_memo_var.set(bool(self.cfg.get("desc_memo", True)))
        self.desc_list_reuse_var.set(bool(self.cfg.get("desc_list_reuse", False)))
        self.copy_memo_var.set(bool(self.cfg.get("copy_memo", False)))
        self.mips_read_pool_var.set(bool(self.cfg.get("mips_read_pool", True)))
        self.f16_native_var.set(bool(self.cfg.get("f16_native", True)))
        self.gfx_reg_opt_var.set(bool(self.cfg.get("gfx_reg_opt", False)))
        self.opt_rt_prebuild_var.set(bool(self.cfg.get("opt_rt_prebuild", True)))
        self.opt_rt_kept_var.set(bool(self.cfg.get("opt_rt_kept", True)))
        self.opt_rt_oneread_var.set(bool(self.cfg.get("opt_rt_oneread", True)))
        self.opt_rt_local_var.set(bool(self.cfg.get("opt_rt_local", True)))
        self.rt_fast_read_var.set(bool(self.cfg.get("rt_fast_read", True)))
        self.rt_fast_trace_var.set(bool(self.cfg.get("rt_fast_trace", True)))
        self.async_copy_sub_var.set(bool(self.cfg.get("async_copy_submit", True)))
        self.copy_parallel_var.set(bool(self.cfg.get("copy_parallel", True)))
        self.copy_slabs_var.set(bool(self.cfg.get("copy_slabs", True)))
        self.submit_thread_var.set(bool(self.cfg.get("submit_thread", True)))
        self.reflex_sleep_var.set(bool(self.cfg.get("reflex_sleep", True)))
        self.no_tearing_var.set(bool(self.cfg.get("no_tearing", False)))
        self.simd_fma_var.set(bool(self.cfg.get("simd_fma", False)))
        self.barrier_merge_var.set(bool(self.cfg.get("barrier_merge", True)))
        self.aniso_16_var.set(bool(self.cfg.get("aniso_16", True)))
        self.gpu_detile_var.set(bool(self.cfg.get("gpu_detile", True)))
        self.batch_detile_var.set(bool(self.cfg.get("batch_detile", True)))
        self.dstorage_barrier_prio_var.set(bool(self.cfg.get("dstorage_barrier_prio", True)))
        self.dstorage_land_protect_var.set(bool(self.cfg.get("dstorage_land_protect", True)))
        self.opus_lib_var.set(bool(self.cfg.get("opus_lib", True)))
        self.frame_pacing_var.set(bool(self.cfg.get("frame_pacing", True)))
        self.frame_waitable_timer_var.set(bool(self.cfg.get("frame_waitable_timer", True)))
        self.reflex_cpu_auto_var.set(bool(self.cfg.get("reflex_cpu_auto", True)))
        self.extra_var.set(self.cfg.get("extra_args", ""))
        self._refresh_preview()

    def _collect_to_cfg(self) -> None:
        self.cfg["victory_exe"] = self.victory_var.get().strip()
        self.cfg["game_exe"] = self.game_var.get().strip()
        self.cfg["console"] = self._map_opt_value("console_opts", CONSOLE_MAP, self.console_var.get())
        self.cfg["resolution"] = self._map_opt_value("res_opts", RES_MAP, self.res_var.get())
        self.cfg["display_mode"] = self._map_opt_value("disp_opts", DISP_MAP, self.disp_var.get())
        self.cfg["fps"] = self._map_opt_value("fps_opts", FPS_MAP, self.fps_var.get())
        self.cfg["dlss"] = self._map_opt_value("dlss_opts", DLSS_MAP, self.dlss_var.get())
        self.cfg["framegen"] = self._map_opt_value("fg_opts", FG_MAP, self.fg_var.get())
        self.cfg["fg_type"] = self._map_opt_value("fg_type_opts", FG_TYPE_MAP, self.fg_type_var.get())
        self.cfg["fg_backend"] = self._map_opt_value("fg_backend_opts", FG_BACKEND_MAP, self.fg_backend_var.get())
        self.cfg["auto_fit_window"] = self.auto_fit_var.get()
        self.cfg["ray_tracing"] = self.rt_var.get()
        self.cfg["copy_top"] = self.copy_top_var.get()
        self.cfg["object_direct"] = self.obj_direct_var.get()
        self.cfg["copies_on_graphics"] = self.copies_gfx_var.get()
        self.cfg["send_as_prepared"] = self.send_prep_var.get()
        self.cfg["v2_bind_dedup"] = self.v2_dedup_var.get()
        self.cfg["heap_direct"] = self.heap_direct_var.get()
        self.cfg["fast_warmup"] = self.fast_warmup_var.get()
        self.cfg["preload"] = self.preload_var.get()
        self.cfg["keep_gfx_pipelines"] = self.keep_gfx_var.get()
        self.cfg["async_resident"] = self.async_res_var.get()
        self.cfg["bufahead"] = self.bufahead_var.get()
        self.cfg["wcdemand_fast"] = self.wcdemand_fast_var.get()
        self.cfg["texheap_fast_search"] = self.texheap_fast_var.get()
        self.cfg["guest_read_fast"] = self.guest_read_var.get()
        self.cfg["inflate_cache_mb"] = self._map_opt_value("inflate_cache_opts", INFLATE_CACHE_MAP, self.inflate_cache_var.get())
        self.cfg["wc_keep_mb"] = self._map_opt_value("wc_keep_opts", WC_KEEP_MAP, self.wc_keep_var.get())
        self.cfg["cores_mode"] = self._map_opt_value("cores_mode_opts", CORES_MODE_MAP, self.cores_mode_var.get())
        self.cfg["pipeline_drop_ms"] = self._map_opt_value("pipeline_drop_opts", PIPELINE_DROP_MAP, self.pipeline_drop_var.get())
        self.cfg["tex_detail"] = self._map_opt_value("tex_detail_opts", TEX_DETAIL_MAP, self.tex_detail_var.get())
        self.cfg["copy_par_threads"] = self._map_opt_value("copy_par_threads_opts", COPY_PAR_THREADS_MAP, self.copy_par_threads_var.get())
        self.cfg["wait_spin_us"] = self._map_opt_value("wait_spin_us_opts", WAIT_SPIN_MAP, self.wait_spin_var.get())
        self.cfg["prio_boost"] = self._map_opt_value("prio_boost_opts", PRIO_BOOST_MAP, self.prio_boost_var.get())
        self.cfg["keep_drawn_pipelines"] = self.keep_drawn_var.get()
        self.cfg["opt_copy_batch"] = self.opt_copy_batch_var.get()
        self.cfg["opt_view_mirror"] = self.opt_view_mirror_var.get()
        self.cfg["opt_list_reuse"] = self.opt_list_reuse_var.get()
        self.cfg["opt_release_held"] = self.opt_release_held_var.get()
        self.cfg["opt_skip_untouched_lists"] = self.opt_skip_lists_var.get()
        self.cfg["fast_heap_tables"] = self.fast_heap_tables_var.get()
        self.cfg["heapfeed_dedup"] = self.heapfeed_dedup_var.get()
        self.cfg["cull_first"] = self.cull_first_var.get()
        self.cfg["desc_memo"] = self.desc_memo_var.get()
        self.cfg["desc_list_reuse"] = self.desc_list_reuse_var.get()
        self.cfg["copy_memo"] = self.copy_memo_var.get()
        self.cfg["mips_read_pool"] = self.mips_read_pool_var.get()
        self.cfg["f16_native"] = self.f16_native_var.get()
        self.cfg["gfx_reg_opt"] = self.gfx_reg_opt_var.get()
        self.cfg["opt_rt_prebuild"] = self.opt_rt_prebuild_var.get()
        self.cfg["opt_rt_kept"] = self.opt_rt_kept_var.get()
        self.cfg["opt_rt_oneread"] = self.opt_rt_oneread_var.get()
        self.cfg["opt_rt_local"] = self.opt_rt_local_var.get()
        self.cfg["rt_fast_read"] = self.rt_fast_read_var.get()
        self.cfg["rt_fast_trace"] = self.rt_fast_trace_var.get()
        self.cfg["async_copy_submit"] = self.async_copy_sub_var.get()
        self.cfg["copy_parallel"] = self.copy_parallel_var.get()
        self.cfg["copy_slabs"] = self.copy_slabs_var.get()
        self.cfg["submit_thread"] = self.submit_thread_var.get()
        self.cfg["reflex_sleep"] = self.reflex_sleep_var.get()
        self.cfg["no_tearing"] = self.no_tearing_var.get()
        self.cfg["simd_fma"] = self.simd_fma_var.get()
        self.cfg["barrier_merge"] = self.barrier_merge_var.get()
        self.cfg["aniso_16"] = self.aniso_16_var.get()
        self.cfg["gpu_detile"] = self.gpu_detile_var.get()
        self.cfg["batch_detile"] = self.batch_detile_var.get()
        self.cfg["dstorage_barrier_prio"] = self.dstorage_barrier_prio_var.get()
        self.cfg["dstorage_land_protect"] = self.dstorage_land_protect_var.get()
        self.cfg["opus_lib"] = self.opus_lib_var.get()
        self.cfg["frame_pacing"] = self.frame_pacing_var.get()
        self.cfg["frame_waitable_timer"] = self.frame_waitable_timer_var.get()
        self.cfg["reflex_cpu_auto"] = self.reflex_cpu_auto_var.get()
        self.cfg["extra_args"] = self.extra_var.get().strip()

    def _update_setting_dependencies(self) -> None:
        if hasattr(self, "_path_entries"):
            vp = self.cfg.get("victory_exe", "")
            gp = self.cfg.get("game_exe", "")
            self._path_entries["victory"].set_status(bool(vp and Path(vp).is_file()))
            self._path_entries["game"].set_status(bool(gp and Path(gp).is_file()))
        if hasattr(self, "_field_dropdowns"):
            dlss_on = self.cfg.get("dlss", "balanced") != "off"
            fg_on = dlss_on and self.cfg.get("framegen", "2") != "off"
            dlss_fg = fg_on and self.cfg.get("fg_type", "auto") in ("auto", "dlss")
            self._field_dropdowns["fg"].set_state("normal" if dlss_on else "disabled")
            self._field_dropdowns["fg_type"].set_state("normal" if fg_on else "disabled")
            self._field_dropdowns["fg_backend"].set_state("normal" if dlss_fg else "disabled")

    def _on_manual_change(self) -> None:
        prev_fps = getattr(self, "_prev_fps_val", str(self.cfg.get("fps", "60")))
        self._collect_to_cfg()
        new_fps = str(self.cfg.get("fps", "60"))
        self._prev_fps_val = new_fps
        self._refresh_preset_buttons()
        self._refresh_preview()
        if new_fps == "120" and prev_fps != "120":
            self._show_fps120_notice()

    def _apply_preset(self, name: str) -> None:
        for pname, preset in PRESETS:
            if pname == name:
                self._collect_to_cfg()
                self.cfg.update(preset)
                self._sync_from_cfg()
                self._refresh_preset_buttons()
                return

    def _reset_defaults(self) -> None:
        keep = {
            "lang": self.cfg.get("lang", "zh"),
            "disclaimer_accepted": self.cfg.get("disclaimer_accepted", False),
            "victory_exe": self.cfg.get("victory_exe", ""),
            "game_exe": self.cfg.get("game_exe", ""),
            "wallpaper": self.cfg.get("wallpaper", ""),
        }
        self.cfg = dict(DEFAULT_CONFIG)
        self.cfg.update(keep)
        self._sync_from_cfg()
        self._refresh_preset_buttons()
        self._save_config(silent=True)
        self.show_toast(self._t("reset_done"), kind="info")

    def _refresh_preview(self) -> None:
        self._collect_to_cfg()
        self._update_setting_dependencies()
        try:
            cmd = build_command(self.cfg)
            self._set_preview_text(subprocess.list2cmdline(cmd))

            res = self.cfg.get("resolution", "1440")
            res_disp = {"1440": "1440p", "1080to1440": "1080→1440p", "4k": "4K"}.get(res, res)
            dlss = self.cfg.get("dlss", "balanced")
            fg = self.cfg.get("framegen", "2")
            fps = self.cfg.get("fps", "60")
            rt_on = bool(self.cfg.get("ray_tracing", True))
            rt_txt = self._t("rt_on") if rt_on else self._t("rt_off")
            fg_active = fg != "off" and dlss != "off"
            fg_txt = self._t("fg_x").format(fg=fg) if fg_active else self._t("fg_off")
            fps_txt = "∞ FPS" if fps == "1000" else f"{fps} FPS"

            chips = [
                (res_disp, True),
                (f"DLSS {dlss.upper()}", dlss != "off"),
                (fg_txt, fg_active),
                (fps_txt, False),
                (rt_txt, rt_on),
            ]
            self._redraw_home_chips(chips)

            (sw, sh), (max_cw, max_ch) = get_screen_and_window_limits()
            tw, th = target_output_size(res)
            dm = self.cfg.get("display_mode", "borderless")
            if dm in ("borderless", "fullscreen"):
                mode_lbl = self._t("mode_borderless" if dm == "borderless" else "mode_fullscreen")
                self.home_scale_var.set(self._t("scale_exact").format(sw=sw, sh=sh, mode=mode_lbl))
                self.home_left.itemconfigure(self._home_scale_dot, fill="#22C55E")
                self.home_left.itemconfigure(self._home_scale_item, fill="#86EFAC")
            elif self.cfg.get("auto_fit_window", True):
                self.home_scale_var.set(self._t("scale_fit").format(fw=min(tw, max_cw), fh=min(th, max_ch)))
                self.home_left.itemconfigure(self._home_scale_dot, fill="#22C55E")
                self.home_left.itemconfigure(self._home_scale_item, fill="#86EFAC")
            else:
                self.home_scale_var.set(self._t("scale_warn"))
                self.home_left.itemconfigure(self._home_scale_dot, fill="#F59E0B")
                self.home_left.itemconfigure(self._home_scale_item, fill="#FCD34D")
        except Exception as exc:
            self._set_preview_text(self._t("err_param").format(exc=exc))

    def _copy_command(self) -> None:
        cmd_text = self.preview_var.get().strip()
        if not cmd_text:
            return
        self.clipboard_clear()
        self.clipboard_append(cmd_text)
        self.update_idletasks()
        self.show_toast(self._t("copied"), kind="success")

    def _browse_victory(self) -> None:
        path = filedialog.askopenfilename(title=self._t("dlg_victory"), filetypes=[("Executable", "*.exe"), ("All", "*.*")])
        if path:
            self.victory_var.set(path)
            self._refresh_preview()

    def _browse_game(self) -> None:
        path = filedialog.askopenfilename(title=self._t("dlg_game"), filetypes=[("Executable", "*.exe"), ("All", "*.*")])
        if path:
            self.game_var.set(path)
            self._refresh_preview()

    def _save_clicked(self) -> None:
        if self._save_config():
            self.show_toast(self._t("saved"), kind="success")

    def _open_dir(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(str(path))  # type: ignore[attr-defined]

    def _zip_logs(self) -> None:
        self._collect_to_cfg()
        exe = Path(self.cfg["victory_exe"])
        if not exe.is_file():
            messagebox.showerror(
                self._t("err_no_victory_title"),
                self._t("err_no_victory_msg").format(path=exe),
            )
            return
        out = subprocess.run([str(exe), "zip-logs"], capture_output=True, text=True, check=False)
        messagebox.showinfo(
            self._t("info_zip_title"),
            (out.stdout or out.stderr or "").strip() or f"Exit code {out.returncode}",
        )

    def _launch(self) -> None:
        self._save_config(silent=True)
        victory_exe, game_exe = Path(self.cfg["victory_exe"]), Path(self.cfg["game_exe"])
        if not victory_exe.is_file():
            messagebox.showerror(
                self._t("err_no_victory_title"),
                self._t("err_no_victory_msg").format(path=victory_exe),
            )
            return
        if not self.cfg["game_exe"] or not game_exe.is_file():
            messagebox.showerror(self._t("err_no_game_title"), self._t("err_no_game_msg"))
            self._show_tab("settings")
            return
        det_gpu = getattr(self, "_detected_gpu_name", "")
        det_vram = getattr(self, "_detected_vram_mb", 0)
        if det_vram == 0:
            det_gpu, det_vram = detect_primary_gpu_vram_mb()
            self._detected_gpu_name, self._detected_vram_mb = det_gpu, det_vram
        if 0 < det_vram < 10240 and not self.cfg.get("vram_notice_ack", False):
            self._vram_notice_shown = True
            self._show_vram_notice()
            return
        if any(k in det_gpu.lower() for k in ("nvidia", "rtx", "gtx", "geforce", "quadro", "titan")) and not getattr(
            self, "_nv_heap_checked", False
        ):
            self._nv_heap_checked = True
            try:
                nv_out = subprocess.run(
                    [str(victory_exe), "nv-profile"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    check=False,
                )
                txt = (nv_out.stdout or "") + (nv_out.stderr or "")
                if "512 MiB" in txt or "shader heap not set" in txt:
                    ans = messagebox.askyesnocancel(self._t("nv_heap_title"), self._t("nv_heap_msg"))
                    if ans is True:
                        ctypes.windll.shell32.ShellExecuteW(
                            None, "runas", str(victory_exe), "nv-profile --mb 2048", str(victory_exe.parent), 1
                        )
                        return
                    if ans is None:
                        return
            except Exception:
                pass
        try:
            env = os.environ.copy()
            bundled_sr = BUNDLE_DIR / "shader-replace"
            if (
                not (victory_exe.parent / "shader-replace").is_dir()
                and "VICTORY_SHADER_REPLACE" not in env
                and bundled_sr.is_dir()
            ):
                sr_target = VICTORY_HOME / "shader-replace"
                sr_target.mkdir(parents=True, exist_ok=True)
                for src in bundled_sr.iterdir():
                    if src.is_file():
                        dst = sr_target / src.name
                        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                            shutil.copy2(src, dst)
                env["VICTORY_SHADER_REPLACE"] = str(sr_target)
            self.game_proc = subprocess.Popen(build_command(self.cfg), cwd=str(victory_exe.parent), env=env)
            self.launch_btn.configure(state="disabled", text=self._t("launching"), bg_end=None)
            self.launch_btn.set_sheen(None)
            self.home_status_var.set(self._t("running_pid").format(pid=self.game_proc.pid))
        except Exception as exc:
            messagebox.showerror(self._t("err_launch_title"), str(exc))

    def _poll_process(self) -> None:
        if self.game_proc is not None:
            ret = self.game_proc.poll()
            if ret is not None:
                self.game_proc = None
                self.launch_btn.configure(
                    state="normal",
                    text=self._t("launch"),
                    bg=self.theme["accent"],
                    bg_end=self.theme["accent_hover"],
                )
                self.home_right.itemconfigure(self._home_status_dot, fill=self.theme["accent"])
                self.home_status_var.set(self._t("exited_code").format(code=ret))
                self._detect_hw_and_last_run_async()
        self.after(1000, self._poll_process)


if __name__ == "__main__":
    enable_dpi_awareness()
    app = LauncherApp()
    app.mainloop()