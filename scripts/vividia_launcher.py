
"""
VIvidia PCL2 风格启动器 (全屏壁纸 + 真毛玻璃悬浮卡片 + 壁纸主色调自适应 + 平滑动画)
配置与壁纸均保存在 %LOCALAPPDATA%\\victory\\ 下，不污染源码目录。
"""

from __future__ import annotations

import colorsys
import ctypes
from ctypes import wintypes
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageTk


APP_TITLE = "VIvidia"
LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
VICTORY_HOME = LOCAL_APP_DATA / "victory"
WALLPAPER_DIR = VICTORY_HOME / "wallpapers"
CONFIG_PATH = VICTORY_HOME / "launcher_config.json"
LOGO_PNG = VICTORY_HOME / "vividia_logo.png"
LOGO_ICO = VICTORY_HOME / "vividia_logo.ico"
REPO_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", REPO_ROOT))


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
    """从壁纸提取高可读性的主色调与配套悬停/深色色调。"""
    small = img.resize((64, 36), Image.Resampling.BILINEAR).convert("RGB")
    pixels = list(small.getdata())
    best_score = -1.0
    best_rgb = (118, 185, 0)
    avg_r = sum(p[0] for p in pixels) / len(pixels)
    avg_g = sum(p[1] for p in pixels) / len(pixels)
    avg_b = sum(p[2] for p in pixels) / len(pixels)

    for r, g, b in pixels:
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if v < 0.25 or v > 0.96 or s < 0.25:
            continue
        score = s * 2.0 + (1.0 - abs(v - 0.65))
        if score > best_score:
            best_score = score
            best_rgb = (r, g, b)

    # 提亮饱和主色，确保在深色磨砂卡片上足够醒目
    h, s, v = colorsys.rgb_to_hsv(best_rgb[0] / 255.0, best_rgb[1] / 255.0, best_rgb[2] / 255.0)
    s = max(0.55, min(0.92, s))
    v = max(0.76, min(0.95, v))
    ar, ag, ab = colorsys.hsv_to_rgb(h, s, v)
    accent = (int(ar * 255), int(ag * 255), int(ab * 255))

    hr, hg, hb = colorsys.hsv_to_rgb(h, max(0.45, s - 0.1), min(1.0, v + 0.08))
    accent_hover = (int(hr * 255), int(hg * 255), int(hb * 255))

    # 磨砂卡片底色稍微带入壁纸环境色调
    tint = (int(avg_r * 0.22 + 12), int(avg_g * 0.22 + 14), int(avg_b * 0.22 + 20))
    accent_dark = mix_rgb(tint, accent, 0.22)
    # 按钮前景色按亮度自动选择深色或白色
    lum = 0.299 * accent[0] + 0.587 * accent[1] + 0.114 * accent[2]
    accent_fg = "#0B0E14" if lum > 148 else "#FFFFFF"

    return {
        "accent": rgb_to_hex(accent),
        "accent_hover": rgb_to_hex(accent_hover),
        "accent_dark": rgb_to_hex(accent_dark),
        "accent_fg": accent_fg,
        "glass_tint": rgb_to_hex(tint),
        "border": rgb_to_hex(mix_rgb(tint, accent, 0.35)),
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
    for c in [exe_dir / "victory.exe", REPO_ROOT / "target" / "release" / "victory.exe", REPO_ROOT / "victory.exe", Path.cwd() / "victory.exe"]:
        if c.is_file():
            return str(c)
    return str(exe_dir / "victory.exe")


def find_default_game_exe() -> str:
    env_exe = os.environ.get("VICTORY_GAME_EXE", "").strip()
    if env_exe and Path(env_exe).is_file():
        return env_exe
    for c in [Path(r"C:\GTA6\Game\game_scarlett_master.exe"), Path(r"D:\GTA6\Game\game_scarlett_master.exe")]:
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
    "fast_warmup": False,
    "preload": False,
    "extra_args": "",
}


I18N = {
    "zh": {
        "nav_home": "  启动  ",
        "nav_settings": "  画面与参数  ",
        "nav_wallpapers": "  壁纸与主题  ",
        "nav_tools": "  工具与日志  ",
        "next_wp": "换张壁纸 ↻",
        "lang_btn": "中 / EN",
        "home_sub": "VIvidia 兼容层 · 点击下方一键切换预设",
        "launch": "▶  启动游戏",
        "launching": "游戏运行中...",
        "home_hint": "快捷键：F1/F10 菜单 · F9 性能 · Alt+Enter 全屏",
        "running_pid": "运行中 (PID {pid})",
        "exited_code": "已退出 (码 {code}) · F1/F10 菜单 · F9 性能",
        "saved": "配置已保存",
        "settings_title": "画面与运行参数",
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
        "sw_fast": "加速首次管线编译",
        "sw_preload": "启动前完整预加载着色器",
        "wp_title": "壁纸库与动态主题配色",
        "wp_badge": "主题色",
        "wp_add": "+ 添加本地图片",
        "tools_title": "工具、日志与高级命令行",
        "btn_logs": "打开日志目录",
        "btn_saves": "打开存档目录",
        "btn_zip": "一键打包日志 (zip-logs)",
        "btn_save": "保存当前配置",
        "btn_disclaimer": "查看免责声明",
        "disc_title": "VIvidia 重要免责声明（请通读至底部）",
        "disc_hint": "请向下滚动通读全部声明条款后，方可点击“同意并继续”。",
        "disc_agree": "我已阅读并同意上述全部条款",
        "disc_decline": "不同意并退出",
        "extra_lbl": "额外参数（可选，例如 --set VICTORY_X=1）",
        "preview_lbl": "实际启动命令预览",
        "scale_exact": "✓ 1:1 点对点无缩放 ({sw}×{sh} 无边框全屏)",
        "scale_fit": "✓ 窗口防缩放已启用 ({fw}×{fh})",
        "scale_warn": "⚠ 窗口输出大于客户区，可能缩放降帧",
        "rt_on": "光追开",
        "rt_off": "光追关",
        "fg_off": "无超帧",
        "fg_x": "{fg}x超帧",
        "wp_active": "使用中",
        "hw_ready": "就绪 · 点击右侧一键启动",
        "presets": ["推荐平衡", "画质优先", "高帧流畅", "4K 体验", "省显存模式"],
        "console_opts": ["Xbox Series X（高画质）", "Xbox Series S（低显存）"],
        "res_opts": ["2560 × 1440 (1440p)", "1080p 渲染升频 1440p", "3840 × 2160 (4K)"],
        "disp_opts": ["无边框全屏（推荐，防缩放）", "独占全屏", "窗口模式"],
        "fps_opts": ["60 FPS（推荐）", "40 FPS", "30 FPS（原版）", "120 FPS", "无上限 (1000)"],
        "dlss_opts": ["平衡 Balanced（推荐）", "质量 Quality（高画质）", "性能 Performance（高帧）", "DLAA 原生抗锯齿", "关闭（原生缩放）"],
        "fg_opts": ["2x 超帧（推荐）", "3x 超帧", "4x 超帧", "5x 超帧", "6x 超帧（需支持 MVFG）", "关闭超帧"],
        "fg_type_opts": ["自动（RTX 40/50 用 DLSS）", "NVIDIA DLSS 帧生成", "AMD FSR 3 帧生成"],
        "fg_backend_opts": ["Streamline 硬件步调（推荐）", "NGX 软步调（兼容回退）"],
    },
    "en": {
        "nav_home": "  Launch  ",
        "nav_settings": "  Graphics & Settings  ",
        "nav_wallpapers": "  Wallpapers & Theme  ",
        "nav_tools": "  Tools & Logs  ",
        "next_wp": "Wallpaper ↻",
        "lang_btn": "EN / 中",
        "home_sub": "VIvidia Compatibility Layer · Quick Presets",
        "launch": "▶  Launch Game",
        "launching": "Running...",
        "home_hint": "Hotkeys: F1/F10 Menu · F9 Overlay · Alt+Enter Fullscreen",
        "running_pid": "Running (PID {pid})",
        "exited_code": "Exited (code {code}) · F1/F10 Menu · F9 Overlay",
        "saved": "Configuration saved",
        "settings_title": "Graphics & Runtime Settings",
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
        "sw_fast": "Fast First-Run Pipeline Compile",
        "sw_preload": "Full Shader Preload on Start",
        "wp_title": "Wallpaper Gallery & Dynamic Theme",
        "wp_badge": "Accent",
        "wp_add": "+ Add Local Image",
        "tools_title": "Tools, Logs & Advanced CLI",
        "btn_logs": "Open Logs Folder",
        "btn_saves": "Open Saves Folder",
        "btn_zip": "Bundle Logs (zip-logs)",
        "btn_save": "Save Config",
        "btn_disclaimer": "View Disclaimer",
        "disc_title": "VIvidia Important Disclaimer (Scroll to Bottom)",
        "disc_hint": "Please scroll through and read all terms below before continuing.",
        "disc_agree": "I Have Read and Agree to All Terms",
        "disc_decline": "Decline & Exit",
        "extra_lbl": "Extra Arguments (optional, e.g. --set VICTORY_X=1)",
        "preview_lbl": "Launch Command Preview",
        "scale_exact": "✓ 1:1 Pixel-Exact ({sw}×{sh} Borderless)",
        "scale_fit": "✓ Window Anti-Scaling Active ({fw}×{fh})",
        "scale_warn": "⚠ Output exceeds client area; scaling may hurt FG",
        "rt_on": "RT On",
        "rt_off": "RT Off",
        "fg_off": "FG Off",
        "fg_x": "{fg}x FG",
        "wp_active": "ACTIVE",
        "hw_ready": "Ready · Click Launch to Play",
        "presets": ["Balanced", "Quality", "High FPS", "4K Mode", "Low VRAM"],
        "console_opts": ["Xbox Series X (High Quality)", "Xbox Series S (Low VRAM)"],
        "res_opts": ["2560 × 1440 (1440p)", "1080p Upscaled to 1440p", "3840 × 2160 (4K)"],
        "disp_opts": ["Borderless Fullscreen (Recommended)", "Exclusive Fullscreen", "Windowed"],
        "fps_opts": ["60 FPS (Recommended)", "40 FPS", "30 FPS (Stock)", "120 FPS", "Uncapped (1000)"],
        "dlss_opts": ["Balanced (Recommended)", "Quality (Sharper)", "Performance (Faster)", "DLAA (Native AA)", "Off (Title Scaler)"],
        "fg_opts": ["2x FG (Recommended)", "3x FG", "4x FG", "5x FG", "6x FG (MVFG)", "Off"],
        "fg_type_opts": ["Auto (DLSS on RTX 40/50)", "NVIDIA DLSS Frame Gen", "AMD FSR 3 Frame Gen"],
        "fg_backend_opts": ["Streamline Hardware Pacing (Recommended)", "NGX Software Pacing (Fallback)"],
    },
}


PRESETS = [
    ("推荐平衡", "1440p · DLSS平衡 · 2x超帧 · 60FPS", {
        "console": "series-x", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "balanced", "framegen": "2", "fg_type": "auto", "ray_tracing": True, "copy_top": True,
    }),
    ("画质优先", "1440p · DLSS质量 · 2x超帧 · 光追开", {
        "console": "series-x", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "quality", "framegen": "2", "fg_type": "auto", "ray_tracing": True, "copy_top": True,
    }),
    ("高帧流畅", "1440p · DLSS平衡 · 2x超帧 · 关光追", {
        "console": "series-x", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "balanced", "framegen": "2", "fg_type": "auto", "ray_tracing": False, "copy_top": True,
    }),
    ("4K 体验", "4K · DLSS性能 · 2x超帧 · 全屏", {
        "console": "series-x", "resolution": "4k", "display_mode": "borderless",
        "fps": "60", "dlss": "performance", "framegen": "2", "fg_type": "auto", "ray_tracing": True, "copy_top": True,
    }),
    ("省显存模式", "Series S · DLSS平衡 · 关闭超帧", {
        "console": "series-s", "resolution": "1440", "display_mode": "borderless",
        "fps": "60", "dlss": "balanced", "framegen": "off", "fg_type": "auto", "ray_tracing": False, "copy_top": True,
    }),
]


CONSOLE_MAP = [("Xbox Series X（高画质）", "series-x"), ("Xbox Series S（低显存）", "series-s")]
RES_MAP = [("2560 × 1440 (1440p)", "1440"), ("1080p 渲染升频 1440p", "1080to1440"), ("3840 × 2160 (4K)", "4k")]
DISP_MAP = [("无边框全屏（推荐，防缩放）", "borderless"), ("独占全屏", "fullscreen"), ("窗口模式", "windowed")]
FPS_MAP = [("60 FPS（推荐）", "60"), ("40 FPS", "40"), ("30 FPS（原版）", "30"), ("120 FPS", "120"), ("无上限 (1000)", "1000")]
DLSS_MAP = [("平衡 Balanced（推荐）", "balanced"), ("质量 Quality（高画质）", "quality"), ("性能 Performance（高帧）", "performance"), ("DLAA 原生抗锯齿", "dlaa"), ("关闭（原生缩放）", "off")]
FG_MAP = [("2x 超帧（推荐）", "2"), ("3x 超帧", "3"), ("4x 超帧", "4"), ("5x 超帧", "5"), ("6x 超帧", "6"), ("关闭超帧", "off")]
FG_TYPE_MAP = [("自动（RTX 40/50 用 DLSS）", "auto"), ("NVIDIA DLSS 帧生成", "dlss"), ("AMD FSR 3 帧生成", "fsr")]
FG_BACKEND_MAP = [("Streamline 硬件步调（推荐）", "streamline"), ("NGX 软步调（兼容回退）", "ngx")]


def label_for(mapping: list[tuple[str, str]], value: str) -> str:
    return next((lbl for lbl, val in mapping if val == value), mapping[0][0])


def value_for(mapping: list[tuple[str, str]], label: str) -> str:
    return next((val for lbl, val in mapping if lbl == label), mapping[0][1])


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
    if cfg.get("copy_top", True):
        cmd.extend(["--set", "VICTORY_COPY_TOP=1"])
    if cfg.get("fast_warmup", False):
        cmd.extend(["--set", "VICTORY_PIPELINE_HOLD_PRIORITY=normal"])
    if cfg.get("preload", False):
        cmd.append("--preload")

    extra = cfg.get("extra_args", "").strip()
    if extra:
        cmd.extend(shlex.split(extra, posix=False))
    return cmd


_MASK_CACHE: dict[tuple[int, int, int], Image.Image] = {}
_ICON_CACHE: dict[tuple[int, int, str], Image.Image] = {}


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _rounded_mask(w: int, h: int, r: int) -> Image.Image:
    """锐利直角（或按需圆角）矩形蒙版（按尺寸缓存）。"""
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


def bake_topbar(img: Image.Image) -> Image.Image:
    """把磨砂玻璃顶栏（模糊+染色+锐利直角+微光描边）直接烘焙进壁纸，零运行开销。"""
    w, h = img.size
    x0, y0, x1, y1 = 14, 10, w - 14, 62
    bw, bh = x1 - x0, y1 - y0
    if bw < 200 or h < 80:
        return img
    region = img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(9))
    region = Image.blend(region, Image.new("RGB", region.size, (12, 16, 24)), 0.62)
    out = img.copy()
    out.paste(region, (x0, y0))
    ring = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(ring).rectangle((0, 0, bw - 1, bh - 1), outline=40, width=1)
    out.paste((255, 255, 255), (x0, y0, x1, y1), ring)
    return out


def bake_frosted_crop(bg: Image.Image, x: int, y: int, w: int, h: int, tint_hex: str) -> tuple[Image.Image, str]:
    """裁剪壁纸对应区域生成真毛玻璃底图（高斯模糊+局部染色+顶部高光折射边），并返回局部平均色。"""
    bw, bh = bg.size
    x0 = max(0, min(bw - 2, int(x)))
    y0 = max(0, min(bh - 2, int(y)))
    x1 = max(x0 + 2, min(bw, x0 + int(w)))
    y1 = max(y0 + 2, min(bh, y0 + int(h)))
    cw, ch = x1 - x0, y1 - y0
    region = bg.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(15))
    tint_rgb = hex_to_rgb(tint_hex)
    frosted = Image.blend(region, Image.new("RGB", (cw, ch), tint_rgb), 0.62)
    # 顶部 1px 玻璃高光折射边
    edge = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(edge).line((0, 0, cw - 1, 0), fill=64, width=1)
    frosted.paste((255, 255, 255), (0, 0, cw, ch), edge)
    avg = frosted.resize((1, 1), Image.Resampling.BILINEAR).getpixel((0, 0))
    return frosted, rgb_to_hex((int(avg[0]), int(avg[1]), int(avg[2])))


class FrostedPanel(tk.Canvas):
    """基于 Canvas 的真毛玻璃悬浮卡片：文字直接绘制在毛玻璃上，没有任何实心底框填充。"""

    def __init__(self, master, border_color: str = "#334155", bg: str = "#121722", padx: int = 20, pady: int = 16) -> None:
        super().__init__(master, bg=bg, highlightthickness=1, highlightbackground=border_color, bd=0)
        self.padx = padx
        self.pady = pady
        self._bg_photo: ImageTk.PhotoImage | None = None
        self._bg_item = self.create_image(0, 0, anchor="nw", tags="frosted_bg")
        self._frosted_pil: Image.Image | None = None
        self._local_tint = bg
        self._backdrop_widgets: list[tuple[tk.Widget, int, int, int, int]] = []
        self._layout_fn = None

    def set_layout_fn(self, fn) -> None:
        self._layout_fn = fn

    def clear_backdrops(self) -> None:
        self._backdrop_widgets.clear()

    def register_backdrop(self, widget: tk.Widget, x: int, y: int, w: int, h: int) -> None:
        self._backdrop_widgets.append((widget, int(x), int(y), int(w), int(h)))
        if self._frosted_pil is not None and hasattr(widget, "set_backdrop"):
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
        fw, fh = self._frosted_pil.size
        x0 = max(0, min(fw - 2, wx))
        y0 = max(0, min(fh - 2, wy))
        x1 = max(x0 + 2, min(fw, wx + ww))
        y1 = max(y0 + 2, min(fh, wy + wh))
        crop = self._frosted_pil.crop((x0, y0, x1, y1))
        widget.set_backdrop(crop)  # type: ignore[attr-defined]

    def set_frosted(self, frosted: Image.Image, local_tint: str) -> None:
        self._frosted_pil = frosted
        self._local_tint = local_tint
        self._bg_photo = ImageTk.PhotoImage(frosted)
        self.itemconfigure(self._bg_item, image=self._bg_photo)
        self.tag_lower(self._bg_item)
        self.configure(bg=local_tint)
        for widget, wx, wy, ww, wh in self._backdrop_widgets:
            if hasattr(widget, "set_backdrop"):
                self._apply_widget_backdrop(widget, wx, wy, ww, wh)


class BarButton:
    """顶栏画布按钮：抗锯齿胶囊底 + 文字/图标，悬停按真实时间缓动渐变。"""

    def __init__(self, app: "LauncherApp", key: str, text: str, command, font, kind: str = "ghost", icon: str | None = None, h: int = 32, radius: int = 0, padx: int = 14) -> None:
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
        self.txt_item = None if icon else self.cv.create_text(-200, -200, text=text, font=self.font, anchor="center", tags=("barbtn", self.tag))
        for ev, fn in (("<Enter>", self._enter), ("<Leave>", self._leave), ("<ButtonPress-1>", self._press), ("<ButtonRelease-1>", self._release)):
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
            return (255, 255, 255, 0), (255, 255, 255, 30), "#CBD5E1", "#FFFFFF"
        if self.kind == "close":
            return (255, 255, 255, 22), (220, 38, 38, 235), "#E2E8F0", "#FFFFFF"
        return (255, 255, 255, 22), (255, 255, 255, 56), "#E2E8F0", "#FFFFFF"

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
    """面板内抗锯齿按钮：支持动态 bg/fg/text/state、按下反馈以及毛玻璃衬底融合。"""

    def __init__(self, parent, text: str, command=None, bg: str = "#1E293B", fg: str = "#F8FAFC", font=("Microsoft YaHei UI", 9, "bold"), radius: int = 0, padx: int = 14, pady: int = 7, surface: str | None = None) -> None:
        surface = surface or str(parent.cget("bg"))
        super().__init__(parent, bg=surface, highlightthickness=0, bd=0, cursor="hand2")
        self._surface, self._fill, self._fg, self._text, self._command = surface, bg, fg, text, command
        self._font = tkfont.Font(font=font)
        self._radius, self._padx, self._pady = radius, padx, pady
        self._state = "normal"
        self._pressed = False
        self._backdrop: Image.Image | None = None
        self._photo: ImageTk.PhotoImage | None = None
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
            elif key == "fg":
                self._fg, redraw = val, True
            elif key == "state":
                self._state, redraw = val, True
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
        return {"bg": self._fill, "fg": self._fg, "state": self._state, "text": self._text}.get(key) or tk.Canvas.cget(self, key)

    def __getitem__(self, key: str):
        return self.cget(key)

    def _draw(self) -> None:
        w = max(4, self.winfo_width() if self.winfo_width() > 4 else self.winfo_reqwidth())
        h = max(4, self.winfo_height() if self.winfo_height() > 4 else self.winfo_reqheight())
        enabled = self._state != "disabled"
        fill, fg = hex_to_rgb(self._fill), hex_to_rgb(self._fg)
        inset = 2 if (self._pressed and enabled) else 0
        alpha = 255 if enabled else 140
        if not enabled:
            surf = hex_to_rgb(self._surface)
            fg = mix_rgb(fg, surf, 0.35)
        img = pill_image(max(2, w - 2 * inset), max(2, h - 2 * inset), self._radius, (*fill, alpha))
        if self._backdrop is not None:
            out_img = self._backdrop.resize((w, h), Image.Resampling.BILINEAR).convert("RGBA")
            out_img.alpha_composite(img, (inset, inset))
        else:
            if not enabled:
                surf = hex_to_rgb(self._surface)
                fill = mix_rgb(fill, surf, 0.55)
                img = pill_image(max(2, w - 2 * inset), max(2, h - 2 * inset), self._radius, (*fill, 255))
            out_img = img
        self._photo = ImageTk.PhotoImage(out_img)
        self.delete("all")
        self.create_image(w / 2, h / 2, image=self._photo, anchor="center")
        self.create_text(w / 2, h / 2, text=self._text, fill=rgb_to_hex(fg), font=self._font, anchor="center")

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
    """为任意 PillButton / tk.Button 提供 60fps 平滑悬停颜色渐变动画。"""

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

        btn.bind("<Enter>", lambda *_args: go(1.0))
        btn.bind("<Leave>", lambda *_args: go(0.0))


class AnimatedToggle(tk.Canvas):
    """锐利直角抗锯齿滑动开关（支持毛玻璃衬底）。"""

    def __init__(self, parent: tk.Widget, var: tk.BooleanVar, theme: dict[str, str], command=None, bg: str = "#141923") -> None:
        super().__init__(parent, width=44, height=22, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.var = var
        self.theme = theme
        self.command = command
        self.pos = 1.0 if var.get() else 0.0
        self.anim_id = None
        self._backdrop_photo: ImageTk.PhotoImage | None = None
        self.bind("<Button-1>", self._toggle)
        self.var.trace_add("write", lambda *_: self._animate_to(1.0 if self.var.get() else 0.0))
        self._draw()

    def set_theme(self, theme: dict[str, str], bg: str) -> None:
        self.theme = theme
        self.configure(bg=bg)
        self._draw()

    def set_backdrop(self, img: Image.Image) -> None:
        self._backdrop_photo = ImageTk.PhotoImage(img.resize((44, 22), Image.Resampling.BILINEAR))
        self._draw()

    def _toggle(self, _e=None) -> None:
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
        self.pos += diff * 0.35
        self._draw()
        self.anim_id = self.after(8, lambda: self._animate_to(target))

    def _draw(self) -> None:
        self.delete("all")
        if self._backdrop_photo is not None:
            self.create_image(0, 0, image=self._backdrop_photo, anchor="nw")
        off_col = (30, 41, 59)
        on_col = hex_to_rgb(self.theme["accent"])
        track = rgb_to_hex(mix_rgb(off_col, on_col, self.pos))
        border = rgb_to_hex(mix_rgb((71, 85, 105), on_col, self.pos))
        knob = rgb_to_hex(mix_rgb((203, 213, 225), (255, 255, 255), self.pos))
        self.create_rectangle(1, 1, 42, 20, fill=track, outline=border, width=1)
        kx = int(round(4 + self.pos * 22))
        self.create_rectangle(kx, 4, kx + 14, 17, fill=knob, outline="")


class ModernScrollbar(tk.Canvas):
    """细长深色直角现代滚动条（无箭头，悬停/拖动平滑高亮，兼容 yscrollcommand/yview）。"""

    def __init__(self, parent: tk.Widget, command, theme_fn, bg: str = "#121722", width: int = 8) -> None:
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
        self.delete("all")
        w = max(4, self.winfo_width() if self.winfo_width() > 2 else 8)
        h = max(20, self.winfo_height() if self.winfo_height() > 10 else 200)
        t = self._theme_fn()
        track_col = rgb_to_hex(mix_rgb(hex_to_rgb(t["glass_tint"]), (10, 14, 22), 0.55))
        self.create_rectangle(1, 0, w - 1, h, fill=track_col, outline="")
        if self._last - self._first >= 0.999:
            return
        _, y0, y1 = self._thumb_span()
        idle_rgb = (68, 80, 102)
        active_rgb = hex_to_rgb(t["accent"])
        thumb_col = rgb_to_hex(mix_rgb(idle_rgb, active_rgb, 0.15 + 0.85 * self._hover_t))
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
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        wx = max(0, (sw - 1280) // 2)
        wy = max(0, (sh - 720) // 2)
        self.geometry(f"1280x720+{wx}+{wy}")
        self.minsize(1024, 576)
        self.overrideredirect(True)
        self.configure(bg="#0B0E14")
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
        self.theme = {
            "accent": "#76B900",
            "accent_hover": "#8AE000",
            "accent_dark": "#1A2908",
            "accent_fg": "#0B0E14",
            "glass_tint": "#121722",
            "border": "#334155",
        }

        self._raw_bg: Image.Image | None = None
        self._fitted_bg: Image.Image | None = None
        self._baked_bg: Image.Image | None = None
        self._baked_src: Image.Image | None = None
        self._fitted_size = (0, 0)
        self._prev_bg: Image.Image | None = None
        self._bg_photo: ImageTk.PhotoImage | None = None
        self._bg_item = None
        self._fade_step = 1.0
        self._pulse_phase = 0.0
        self._launch_hover = False
        self._launch_hover_t = 0.0
        self._tab_slide = 0.0
        self._tab_slide_start = 0.0
        self._tab_slide_dist = 0.0
        self._tab_slide_dur = 0.24
        self._tab_slide_gen = 0
        self._card_items: list[tuple[int, int, int]] = []
        self._disclaimer_active = False
        self._disclaimer_panel: FrostedPanel | None = None
        self._win_size = (0, 0)
        self._thumb_photos: list[ImageTk.PhotoImage] = []
        self._thumb_pil_cache: dict[Path, Image.Image] = {}
        self._thumb_labels: dict[Path, tk.Label] = {}
        self._thumb_preloading = False
        self._wp_cells: dict[Path, tuple[tk.Frame, tk.Label | None]] = {}
        self._hw_info: tuple[str, str, str] | None = None
        self._toggles: list[AnimatedToggle] = []
        self._wp_grid_populated = False

        # 极简 60 FPS VIvidia Logo 开屏动画：无文字/进度条/圆环，预烘焙帧零卡顿
        self._splash_canvas: tk.Canvas | None = tk.Canvas(self, bg="#0B0E14", highlightthickness=0, bd=0)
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
        self._splash_frames = 0
        self._splash_bg_fade_photos: list[ImageTk.PhotoImage] = []
        (
            self._splash_enter_photos,
            self._splash_sheen_photos,
            self._splash_outro_logo_photos,
        ) = self._build_splash_assets()
        self._splash_bg_item = self._splash_canvas.create_image(0, 0, anchor="nw")
        self._splash_logo_item = self._splash_canvas.create_image(
            640,
            360,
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
                pref = ctypes.c_int(1)  # DWMWCP_DONOTROUND：Win11 锐利直角
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            except Exception:
                pass
            self.withdraw()
            self.after(10, self.deiconify)
        except Exception:
            pass

    def _minimize_window(self) -> None:
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            user32.ShowWindow(hwnd, 6)
        except Exception:
            self.iconify()

    def _start_drag(self, event) -> None:
        current = self.canvas.find_withtag("current")
        on_button = bool(current) and "barbtn" in self.canvas.gettags(current[0])
        if event.y <= 64 and not on_button:
            self._drag_origin = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())
        else:
            self._drag_origin = None

    def _on_drag(self, event) -> None:
        origin = getattr(self, "_drag_origin", None)
        if origin is not None:
            nx = event.x_root - origin[0]
            ny = event.y_root - origin[1]
            self.geometry(f"+{nx}+{ny}")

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
            ld.polygon([(16, 20), (44, 20), (68, 98), (92, 20), (120, 20), (80, 122), (56, 122)], fill=(155, 92, 255, 255))

        enter_photos: list[ImageTk.PhotoImage] = []
        n_enter = 24
        for i in range(n_enter):
            t = i / (n_enter - 1)
            ease = 1.0 - (1.0 - t) ** 3
            scale = 0.82 + 0.18 * ease
            alpha_l = 0.08 + 0.92 * min(1.0, t / 0.72)
            alpha_g = (0.12 + 0.88 * ease) * 0.85

            frame = Image.new("RGBA", (size, size), (11, 14, 20, 255))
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
            frame = Image.new("RGBA", (size, size), (11, 14, 20, 255))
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

        # 透明背景淡出序列：直接叠加在渐亮壁纸上，无任何矩形黑框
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
        def worker() -> None:
            wp = Path(self.cfg.get("wallpaper", "")) if self.cfg.get("wallpaper") else None
            if not wp or not wp.is_file():
                wp = self.wallpapers[0] if self.wallpapers else None
            if wp and wp.is_file():
                self.cfg["wallpaper"] = str(wp)
                try:
                    img = Image.open(wp).convert("RGB")
                    theme = extract_theme_colors(img)
                    w, h = 1280, 720
                    sw, sh = img.size
                    scale = max(w / sw, h / sh)
                    nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
                    resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
                    left, top = max(0, (nw - w) // 2), max(0, (nh - h) // 2)
                    fitted = ImageEnhance.Brightness(resized.crop((left, top, left + w, top + h))).enhance(0.92)
                    dark = Image.new("RGB", (w, h), (11, 14, 20))
                    fitted_baked = bake_topbar(fitted)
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
        self._setup_ttk()
        self._build_shell()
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
            self._apply_theme_to_ui()
            if fitted is not None:
                self._fitted_bg = fitted
                self._fitted_size = fitted.size
            else:
                self._fitted_size = (0, 0)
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
        self._start_tab_slide(distance=24.0, duration=0.26)
        self.after(320, self._detect_hw_and_last_run_async)
        self.after(360, self._prewarm_wallpaper_thumbs_async)
        self.after(1000, self._poll_process)
        self.after(33, self._tick_pulse)
        if not self.cfg.get("disclaimer_accepted", False):
            self.after(80, lambda: self._show_disclaimer(required=True))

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
        self._splash_frames += 1

        w = sc.winfo_width() if sc.winfo_width() > 100 else 1280
        h = sc.winfo_height() if sc.winfo_height() > 100 else 720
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

    def _load_config(self) -> dict:
        cfg = dict(DEFAULT_CONFIG)
        if CONFIG_PATH.is_file():
            try:
                loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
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

    def _save_config(self) -> None:
        self._collect_to_cfg()
        try:
            VICTORY_HOME.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            messagebox.showwarning("保存失败", f"无法保存配置到 {CONFIG_PATH}:\n{exc}")

    def _setup_ttk(self) -> None:
        self.ttk_style = ttk.Style(self)
        self.ttk_style.theme_use("clam")
        self._apply_ttk_theme()

    def _apply_ttk_theme(self) -> None:
        t = self.theme
        self.ttk_style.configure(
            "PCL.TCombobox",
            fieldbackground="#0E131B",
            background=t["glass_tint"],
            foreground="#F1F5F9",
            arrowcolor=t["accent"],
            bordercolor=t["border"],
            lightcolor=t["border"],
            darkcolor=t["border"],
            padding=5,
        )
        self.ttk_style.map(
            "PCL.TCombobox",
            fieldbackground=[("readonly", "#0E131B")],
            selectbackground=[("readonly", "#0E131B")],
            selectforeground=[("readonly", "#F1F5F9")],
            bordercolor=[("focus", t["accent"])],
        )
        self.option_add("*TCombobox*Listbox.background", "#121722")
        self.option_add("*TCombobox*Listbox.foreground", "#F1F5F9")
        self.option_add("*TCombobox*Listbox.selectBackground", t["accent"])
        self.option_add("*TCombobox*Listbox.selectForeground", t["accent_fg"])

    def _build_shell(self) -> None:
        self.canvas = tk.Canvas(self, bg="#0B0E14", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._on_drag)

        # 悬浮顶栏：画布内抗锯齿胶囊按钮 + 滑动高亮指示器
        self._nav_item = self.canvas.create_image(-300, -300, anchor="center")
        self._nav_photo: ImageTk.PhotoImage | None = None
        self._nav_ind: tuple[float, float] | None = None
        self._nav_anim: tuple[float, tuple[float, float], tuple[float, float]] | None = None
        self._nav_gen = 0
        self.nav_buttons: dict[str, BarButton] = {}
        for key, label_key in [("home", "nav_home"), ("settings", "nav_settings"), ("wallpapers", "nav_wallpapers"), ("tools", "nav_tools")]:
            self.nav_buttons[key] = BarButton(
                self, f"nav_{key}", self._t(label_key).strip(), lambda k=key: self._show_tab(k),
                ("Microsoft YaHei UI", 10, "bold"), kind="nav", padx=18,
            )
        self.next_wp_btn = BarButton(self, "next_wp", self._t("next_wp"), self._next_wallpaper, ("Microsoft YaHei UI", 9), kind="ghost", padx=14)
        self.lang_btn = BarButton(self, "lang", self._t("lang_btn"), self._toggle_language, ("Microsoft YaHei UI", 9, "bold"), kind="ghost", padx=14)
        self.min_btn = BarButton(self, "min", "", self._minimize_window, ("Microsoft YaHei UI", 9), kind="ghost", icon="min")
        self.close_btn = BarButton(self, "close", "", self.destroy, ("Microsoft YaHei UI", 9), kind="close", icon="close")
        self._bar_buttons = [*self.nav_buttons.values(), self.next_wp_btn, self.lang_btn, self.min_btn, self.close_btn]
        self.canvas.tag_raise("barbtn")

        # 各页真毛玻璃 Canvas 面板（所有文字直接绘制于毛玻璃之上，无实心底色遮挡）
        t = self.theme
        self.home_left = FrostedPanel(self.canvas, border_color=t["border"], bg=t["glass_tint"], padx=20, pady=16)
        self.home_right = FrostedPanel(self.canvas, border_color=t["border"], bg=t["glass_tint"], padx=18, pady=14)
        self.settings_panel = FrostedPanel(self.canvas, border_color=t["border"], bg=t["glass_tint"], padx=24, pady=18)
        self.wp_panel = FrostedPanel(self.canvas, border_color=t["border"], bg=t["glass_tint"], padx=22, pady=16)
        self.tools_panel = FrostedPanel(self.canvas, border_color=t["border"], bg=t["glass_tint"], padx=24, pady=18)

        self._build_home_widgets()
        self._build_settings_widgets()
        self._build_wallpapers_widgets()
        self._build_tools_widgets()

    def _build_home_widgets(self) -> None:
        t = self.theme
        p = self.home_left
        p.clear_backdrops()

        f_title = tkfont.Font(font=("Microsoft YaHei UI", 15, "bold"))
        f_sub = tkfont.Font(font=("Microsoft YaHei UI", 9))
        f_scale = tkfont.Font(font=("Microsoft YaHei UI", 8, "bold"))
        f_hw = tkfont.Font(font=("Microsoft YaHei UI", 8))

        p.create_text(20, 16, text="Grand Theft Auto VI", fill="#FFFFFF", font=f_title, anchor="nw")
        p.create_text(20, 48, text=self._t("home_sub"), fill="#CBD5E1", font=f_sub, anchor="nw")

        self.home_preset_btns: dict[str, PillButton] = {}
        preset_labels = self._t("presets")
        bx = 20
        by = 78
        for idx, (name, _, _) in enumerate(PRESETS):
            b = PillButton(
                p,
                text=preset_labels[idx],
                command=lambda n=name: self._apply_preset(n),
                font=("Microsoft YaHei UI", 9, "bold"),
                radius=0,
                padx=12,
                pady=6,
                surface=t["glass_tint"],
            )
            bw, bh = b.winfo_reqwidth(), b.winfo_reqheight()
            p.create_window(bx, by, window=b, width=bw, height=bh, anchor="nw")
            p.register_backdrop(b, bx, by, bw, bh)
            SmoothHoverMixin.attach(
                b,
                lambda n=name: self.theme["accent"] if n == self._matched_preset() else "#1E293B",
                lambda n=name: self.theme["accent_hover"] if n == self._matched_preset() else self.theme["accent_dark"],
            )
            self.home_preset_btns[name] = b
            bx += bw + 6

        self.home_summary_var = tk.StringVar()
        summary_id = p.create_text(20, 118, text="", fill="#F1F5F9", font=f_sub, anchor="nw")
        p.bind_var(summary_id, self.home_summary_var)

        self.home_scale_var = tk.StringVar()
        self._home_scale_item = p.create_text(20, 142, text="", fill=t["accent"], font=f_scale, anchor="nw")
        p.bind_var(self._home_scale_item, self.home_scale_var)

        self.home_hw_var = tk.StringVar(value=self._format_hw_summary())
        hw_id = p.create_text(20, 164, text=self.home_hw_var.get(), fill="#CBD5E1", font=f_hw, anchor="nw")
        p.bind_var(hw_id, self.home_hw_var)

        left_w = max(480, bx - 6 + 20, f_title.measure("Grand Theft Auto VI") + 40, f_sub.measure(self._t("home_sub")) + 40)
        left_h = 196
        self._home_left_size = (left_w, left_h)

        # 右下主启动卡片
        pr = self.home_right
        pr.clear_backdrops()
        self.launch_btn = PillButton(
            pr,
            text=self._t("launch"),
            command=self._launch,
            bg=t["accent"],
            fg=t["accent_fg"],
            font=("Microsoft YaHei UI", 14, "bold"),
            radius=0,
            padx=34,
            pady=13,
            surface=t["glass_tint"],
        )
        self.launch_btn.bind("<Enter>", lambda _e: setattr(self, "_launch_hover", True))
        self.launch_btn.bind("<Leave>", lambda _e: setattr(self, "_launch_hover", False))

        self.home_status_var = tk.StringVar(value=self._t("home_hint"))
        f_st = tkfont.Font(font=("Microsoft YaHei UI", 8))
        btn_req_w, btn_req_h = self.launch_btn.winfo_reqwidth(), self.launch_btn.winfo_reqheight()
        st_w = max(f_st.measure(self._t("home_hint")), f_st.measure(self._t("exited_code").format(code=0)))
        right_w = max(270, btn_req_w + 36, st_w + 36)
        btn_w = right_w - 36
        right_h = 14 + btn_req_h + 10 + 18 + 14

        pr.create_window(18, 14, window=self.launch_btn, width=btn_w, height=btn_req_h, anchor="nw")
        pr.register_backdrop(self.launch_btn, 18, 14, btn_w, btn_req_h)
        status_id = pr.create_text(right_w / 2, 14 + btn_req_h + 10, text=self.home_status_var.get(), fill="#CBD5E1", font=f_st, anchor="n")
        pr.bind_var(status_id, self.home_status_var)
        self._home_right_size = (right_w, right_h)

    def _build_settings_widgets(self) -> None:
        t = self.theme
        p = self.settings_panel
        p.clear_backdrops()

        title_id = p.create_text(24, 18, text=self._t("settings_title"), fill="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold"), anchor="nw")

        self.victory_var = tk.StringVar()
        self.game_var = tk.StringVar()
        path_rows = []
        for lbl_txt, var, cb in [
            (self._t("victory_exe"), self.victory_var, self._browse_victory),
            (self._t("game_exe"), self.game_var, self._browse_game),
        ]:
            lbl_id = p.create_text(24, 60, text=lbl_txt, fill="#E2E8F0", font=("Microsoft YaHei UI", 9), anchor="w")
            ent = tk.Entry(p, textvariable=var, bg="#0E131B", fg="#F8FAFC", insertbackground="#FFFFFF", relief="flat", highlightthickness=1, highlightbackground=t["border"], font=("Consolas", 9))
            btn = PillButton(p, text=self._t("browse"), command=cb, bg="#1E293B", fg="#F8FAFC", font=("Microsoft YaHei UI", 9), radius=0, padx=12, pady=5, surface=t["glass_tint"])
            SmoothHoverMixin.attach(btn, lambda: "#1E293B", lambda: self.theme["accent_dark"])
            ew = ent.winfo_reqheight()
            bw, bh = btn.winfo_reqwidth(), max(28, btn.winfo_reqheight(), ew)
            ent_win = p.create_window(150, 50, window=ent, width=300, height=28, anchor="nw")
            btn_win = p.create_window(500, 50, window=btn, width=bw, height=bh, anchor="nw")
            path_rows.append((lbl_id, ent_win, btn_win, btn, bw, bh))

        self.console_var = tk.StringVar()
        self.res_var = tk.StringVar()
        self.disp_var = tk.StringVar()
        self.fps_var = tk.StringVar()
        self.dlss_var = tk.StringVar()
        self.fg_var = tk.StringVar()
        self.fg_type_var = tk.StringVar()
        self.fg_backend_var = tk.StringVar()

        fields = [
            (0, 0, self._t("console"), self.console_var, self._t("console_opts")),
            (0, 1, self._t("disp"), self.disp_var, self._t("disp_opts")),
            (1, 0, self._t("res"), self.res_var, self._t("res_opts")),
            (1, 1, self._t("fps"), self.fps_var, self._t("fps_opts")),
            (2, 0, self._t("dlss"), self.dlss_var, self._t("dlss_opts")),
            (2, 1, self._t("fg"), self.fg_var, self._t("fg_opts")),
            (3, 0, self._t("fg_type"), self.fg_type_var, self._t("fg_type_opts")),
            (3, 1, self._t("fg_backend"), self.fg_backend_var, self._t("fg_backend_opts")),
        ]
        combo_items = []
        for r, c, title, var, vals in fields:
            lbl_id = p.create_text(24, 150, text=title, fill="#CBD5E1", font=("Microsoft YaHei UI", 9), anchor="nw")
            cb = ttk.Combobox(p, textvariable=var, values=vals, state="readonly", style="PCL.TCombobox", font=("Microsoft YaHei UI", 9))
            cb.bind("<<ComboboxSelected>>", lambda _e: self._on_manual_change())
            cb_win = p.create_window(24, 170, window=cb, width=300, height=30, anchor="nw")
            combo_items.append((r, c, lbl_id, cb_win))

        self.auto_fit_var = tk.BooleanVar()
        self.rt_var = tk.BooleanVar()
        self.copy_top_var = tk.BooleanVar()
        self.fast_warmup_var = tk.BooleanVar()
        self.preload_var = tk.BooleanVar()

        toggle_items = []
        for r, c, lbl, var in [
            (0, 0, self._t("sw_autofit"), self.auto_fit_var),
            (0, 1, self._t("sw_rt"), self.rt_var),
            (1, 0, self._t("sw_copytop"), self.copy_top_var),
            (1, 1, self._t("sw_fast"), self.fast_warmup_var),
            (2, 0, self._t("sw_preload"), self.preload_var),
        ]:
            sw = AnimatedToggle(p, var, self.theme, command=self._on_manual_change, bg=t["glass_tint"])
            self._toggles.append(sw)
            sw_win = p.create_window(24, 400, window=sw, width=44, height=22, anchor="nw")
            lbl_id = p.create_text(78, 411, text=lbl, fill="#F1F5F9", font=("Microsoft YaHei UI", 9), anchor="w")
            toggle_items.append((r, c, sw, sw_win, lbl_id))

        def layout_settings(pw: int) -> int:
            px = 24
            inner_w = pw - 48
            p.coords(title_id, px, 18)
            p.clear_backdrops()
            y = 54
            lbl_w = 132
            for lbl_id, ent_win, btn_win, btn, bw, bh in path_rows:
                row_h = max(28, bh)
                ew = max(160, inner_w - lbl_w - bw - 10)
                p.coords(lbl_id, px, y + row_h / 2)
                p.coords(ent_win, px + lbl_w, y)
                p.itemconfigure(ent_win, width=ew, height=28)
                bx = px + inner_w - bw
                p.coords(btn_win, bx, y)
                p.itemconfigure(btn_win, width=bw, height=bh)
                p.register_backdrop(btn, bx, y, bw, bh)
                y += row_h + 8
            y += 6
            col_gap = 20
            col_w = (inner_w - col_gap) // 2
            for r, c, lbl_id, cb_win in combo_items:
                cx = px + c * (col_w + col_gap)
                cy = y + r * 58
                p.coords(lbl_id, cx, cy)
                p.coords(cb_win, cx, cy + 20)
                p.itemconfigure(cb_win, width=col_w, height=30)
            y += 4 * 58 + 6
            for r, c, sw, sw_win, lbl_id in toggle_items:
                cx = px + c * (col_w + col_gap)
                cy = y + r * 32
                p.coords(sw_win, cx, cy + 4)
                p.register_backdrop(sw, cx, cy + 4, 44, 22)
                p.coords(lbl_id, cx + 54, cy + 15)
            return y + 3 * 32 + 16

        p.set_layout_fn(layout_settings)

    def _build_wallpapers_widgets(self) -> None:
        t = self.theme
        p = self.wp_panel
        p.clear_backdrops()

        title_id = p.create_text(22, 30, text=self._t("wp_title"), fill="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold"), anchor="w")

        f_badge = tkfont.Font(font=("Microsoft YaHei UI", 9, "bold"))
        badge_txt = self._t("wp_badge").strip()
        self._wp_swatch_id = p.create_rectangle(0, 0, 14, 14, fill=t["accent"], outline="")
        self._wp_badge_txt_id = p.create_text(0, 0, text=badge_txt, fill="#F1F5F9", font=f_badge, anchor="w")

        wp_add_btn = PillButton(p, text=self._t("wp_add"), command=self._add_custom_wallpaper, bg="#1E293B", fg="#FFFFFF", font=("Microsoft YaHei UI", 9), radius=0, padx=12, pady=5, surface=t["glass_tint"])
        SmoothHoverMixin.attach(wp_add_btn, lambda: "#1E293B", lambda: self.theme["accent_dark"])
        add_w, add_h = wp_add_btn.winfo_reqwidth(), wp_add_btn.winfo_reqheight()
        add_win = p.create_window(0, 0, window=wp_add_btn, width=add_w, height=add_h, anchor="nw")

        # 可滚动缩略图容器
        self.wp_wrap = tk.Frame(p, bg=t["glass_tint"])
        self.wp_scroll = tk.Canvas(self.wp_wrap, bg=t["glass_tint"], highlightthickness=0, bd=0, height=380)
        self.wp_sb = ModernScrollbar(self.wp_wrap, command=self.wp_scroll.yview, theme_fn=lambda: self.theme, bg=t["glass_tint"], width=8)
        self.wp_grid = tk.Frame(self.wp_scroll, bg=t["glass_tint"])
        self.wp_grid.bind("<Configure>", lambda _e: self.wp_scroll.configure(scrollregion=self.wp_scroll.bbox("all")))
        self.wp_scroll.create_window((0, 0), window=self.wp_grid, anchor="nw")
        self.wp_scroll.configure(yscrollcommand=self.wp_sb.set)
        self.wp_scroll.pack(side="left", fill="both", expand=True)
        self.wp_sb.pack(side="right", fill="y", padx=(8, 0))
        self._on_wp_wheel = lambda e: self.wp_scroll.yview_scroll(int(-1 * (e.delta / 120)), "units")
        self.wp_scroll.bind("<MouseWheel>", self._on_wp_wheel)
        self.wp_grid.bind("<MouseWheel>", self._on_wp_wheel)
        wrap_win = p.create_window(22, 60, window=self.wp_wrap, width=780, height=380, anchor="nw")
        self._wp_grid_populated = False

        def layout_wp(pw: int, avail_h: int = 720) -> int:
            px = 22
            inner_w = pw - 44
            p.clear_backdrops()
            p.coords(title_id, px, 30)
            bw = f_badge.measure(badge_txt)
            swatch_x = px + inner_w - (14 + 6 + bw)
            p.coords(self._wp_swatch_id, swatch_x, 23, swatch_x + 14, 37)
            p.coords(self._wp_badge_txt_id, swatch_x + 20, 30)
            ax = swatch_x - 14 - add_w
            ay = 16
            p.coords(add_win, ax, ay)
            p.itemconfigure(add_win, width=add_w, height=add_h)
            p.register_backdrop(wp_add_btn, ax, ay, add_w, add_h)
            scroll_h = min(380, max(240, avail_h - 220))
            p.coords(wrap_win, px, 58)
            p.itemconfigure(wrap_win, width=inner_w, height=scroll_h)
            return 58 + scroll_h + 18

        p.set_layout_fn(layout_wp)

    def _detect_hw_and_last_run_async(self) -> None:
        def worker() -> None:
            import re
            logs_dir = VICTORY_HOME / "logs"
            gpu = ""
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
                                    fps_txt = f"{avg_fps:.1f} FPS (2x FG ~{avg_fps * 2:.0f})"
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
        return " · ".join(parts) if parts else self._t("hw_ready")

    def _refresh_hw_label(self) -> None:
        if hasattr(self, "home_hw_var"):
            self.home_hw_var.set(self._format_hw_summary())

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
                        im.thumbnail((176, 99), Image.Resampling.BILINEAR)
                        self._thumb_pil_cache[p] = im
                        if self._thumb_labels:
                            self.after(0, lambda path=p, image=im: self._apply_thumb(path, image))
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
            cell.configure(bg=t["accent"] if active else t["border"])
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
        cols = 4
        missing = False
        for idx, p in enumerate(self.wallpapers):
            r, c = divmod(idx, cols)
            active = self._is_active_wallpaper(p)
            cell = tk.Frame(self.wp_grid, bg=self.theme["accent"] if active else self.theme["border"], padx=2, pady=2, cursor="hand2")
            cell.grid(row=r, column=c, padx=5, pady=5)
            inner = tk.Frame(cell, bg="#0E131B", padx=4, pady=4, cursor="hand2")
            inner.pack()
            cached = self._thumb_pil_cache.get(p)
            if cached is not None:
                ph = ImageTk.PhotoImage(cached)
                self._thumb_photos.append(ph)
                lbl = tk.Label(inner, image=ph, bg="#0E131B", cursor="hand2")
                lbl.pack()
            else:
                missing = True
                lbl = tk.Label(inner, text="...", width=22, height=6, bg="#0E131B", fg="#64748B", cursor="hand2")
                lbl.pack()
                self._thumb_labels[p] = lbl
            badge = tk.Label(
                inner,
                text=self._t("wp_active"),
                bg=self.theme["accent"],
                fg=self.theme["accent_fg"],
                font=("Microsoft YaHei UI", 7, "bold"),
                padx=5,
                pady=1,
            )
            if active:
                badge.place(relx=1.0, rely=0.0, x=-4, y=4, anchor="ne")
            short = p.stem.replace("_landscape", "").replace("_", " ")
            txt = tk.Label(inner, text=short[:22], bg="#0E131B", fg="#CBD5E1", font=("Microsoft YaHei UI", 8), cursor="hand2")
            txt.pack(pady=(3, 0))
            self._wp_cells[p] = (cell, badge)
            for w in (cell, inner, lbl, txt, badge):
                w.bind("<Button-1>", lambda *_args, path=p: self._select_wallpaper(path))
                w.bind("<MouseWheel>", self._on_wp_wheel)
            cell.bind("<Enter>", lambda _e, path=p, cl=cell: cl.configure(bg=self.theme["accent_hover"]) if not self._is_active_wallpaper(path) else None)
            cell.bind("<Leave>", lambda _e, path=p, cl=cell: cl.configure(bg=self.theme["accent"] if self._is_active_wallpaper(path) else self.theme["border"]))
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
            tb = PillButton(p, text=txt, command=cb, bg="#1E293B", fg="#F8FAFC", font=("Microsoft YaHei UI", 9, "bold"), radius=0, padx=14, pady=8, surface=t["glass_tint"])
            SmoothHoverMixin.attach(tb, lambda: "#1E293B", lambda: self.theme["accent_dark"])
            bw, bh = tb.winfo_reqwidth(), tb.winfo_reqheight()
            win = p.create_window(24, 54, window=tb, width=bw, height=bh, anchor="nw")
            tool_btns.append((tb, win, bw, bh))

        extra_lbl_id = p.create_text(24, 110, text=self._t("extra_lbl"), fill="#CBD5E1", font=("Microsoft YaHei UI", 9), anchor="nw")
        self.extra_var = tk.StringVar()
        e = tk.Entry(p, textvariable=self.extra_var, bg="#0E131B", fg="#F8FAFC", insertbackground="#FFFFFF", relief="flat", highlightthickness=1, highlightbackground=t["border"], font=("Consolas", 9))
        e.bind("<KeyRelease>", lambda _e: self._refresh_preview())
        extra_win = p.create_window(24, 134, window=e, width=760, height=30, anchor="nw")

        preview_lbl_id = p.create_text(24, 180, text=self._t("preview_lbl"), fill="#CBD5E1", font=("Microsoft YaHei UI", 9), anchor="nw")
        self.preview_var = tk.StringVar()
        preview_txt_id = p.create_text(24, 206, text="", fill="#E2E8F0", font=("Consolas", 9), width=760, anchor="nw")
        p.bind_var(preview_txt_id, self.preview_var)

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
            y += row_h + 18
            p.coords(extra_lbl_id, px, y)
            y += 24
            p.coords(extra_win, px, y)
            p.itemconfigure(extra_win, width=inner_w, height=30)
            y += 44
            p.coords(preview_lbl_id, px, y)
            y += 24
            p.coords(preview_txt_id, px, y)
            p.itemconfigure(preview_txt_id, width=inner_w)
            return y + 96 + 18

        p.set_layout_fn(layout_tools)

    def _load_active_wallpaper(self, animate: bool = True) -> None:
        wp = Path(self.cfg.get("wallpaper", "")) if self.cfg.get("wallpaper") else None
        if not wp or not wp.is_file():
            wp = self.wallpapers[0] if self.wallpapers else None
        if wp and wp.is_file():
            self.cfg["wallpaper"] = str(wp)
            try:
                img = Image.open(wp).convert("RGB")
                if animate and self._fitted_bg is not None:
                    self._prev_bg = self._fitted_bg.copy()
                    self._fade_step = 0.0
                else:
                    self._prev_bg = None
                    self._fade_step = 1.0
                self._raw_bg = img
                self._fitted_size = (0, 0)
                self.theme = extract_theme_colors(img)
                self._apply_theme_to_ui()
                self._render_background(relayout=False)
                if animate and self._prev_bg is not None:
                    self._animate_fade()
            except Exception:
                pass

    def _animate_fade(self) -> None:
        if self._fade_step >= 1.0:
            self._fade_step = 1.0
            self._prev_bg = None
            self._render_background(relayout=False)
            return
        self._fade_step = min(1.0, self._fade_step + 0.16)
        self._render_background(relayout=False)
        self.after(16, self._animate_fade)

    def _apply_theme_to_ui(self) -> None:
        t = self.theme
        self._apply_ttk_theme()
        if hasattr(self, "nav_buttons"):
            self._restyle_topbar()
        if self._disclaimer_active and self._disclaimer_panel is not None:
            self._disclaimer_panel.configure(highlightbackground=t["border"])
            if hasattr(self, "_disclaimer_hint_id"):
                self._disclaimer_panel.itemconfigure(self._disclaimer_hint_id, fill=t["accent"])
        for panel in (self.home_left, self.home_right, self.settings_panel, self.wp_panel, self.tools_panel):
            panel.configure(highlightbackground=t["border"])
        if hasattr(self, "_home_scale_item"):
            self.home_left.itemconfigure(self._home_scale_item, fill=t["accent"])
        if hasattr(self, "_wp_swatch_id"):
            self.wp_panel.itemconfigure(self._wp_swatch_id, fill=t["accent"])
        self.launch_btn.configure(bg=t["accent"], fg=t["accent_fg"], activebackground=t["accent_hover"], activeforeground=t["accent_fg"])
        for sw in self._toggles:
            sw.set_theme(t, t["glass_tint"])
        self._refresh_nav_styles()
        self._refresh_preset_buttons()
        self._refresh_wallpaper_selection()
        if hasattr(self, "canvas") and self._fitted_bg is not None:
            w = max(200, self.canvas.winfo_width() if self.canvas.winfo_width() > 10 else 1280)
            h = max(200, self.canvas.winfo_height() if self.canvas.winfo_height() > 10 else 720)
            self._apply_panel_frosted_glass(w, h)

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
            if cur not in ("#0E131B", self.theme["accent"], self.theme["accent_dark"], self.theme["border"]):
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
            w, h = 1040, 660

        if self._raw_bg is not None:
            if self._fitted_bg is None or self._fitted_size != (w, h):
                sw, sh = self._raw_bg.size
                scale = max(w / sw, h / sh)
                nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
                resized = self._raw_bg.resize((nw, nh), Image.Resampling.BILINEAR)
                left = max(0, (nw - w) // 2)
                top = max(0, (nh - h) // 2)
                target = resized.crop((left, top, left + w, top + h))
                self._fitted_bg = ImageEnhance.Brightness(target).enhance(0.92)
                self._fitted_size = (w, h)

            if self._prev_bg is not None and self._prev_bg.size == self._fitted_bg.size and self._fade_step < 1.0:
                shown = bake_topbar(Image.blend(self._prev_bg, self._fitted_bg, self._fade_step))
            else:
                if self._baked_src is not self._fitted_bg or self._baked_bg is None:
                    self._baked_bg = bake_topbar(self._fitted_bg)
                    self._baked_src = self._fitted_bg
                shown = self._baked_bg

            self._bg_photo = ImageTk.PhotoImage(shown)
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
            self._render_background()
            if getattr(self, "_splash_canvas", None) is not None and not getattr(self, "_splash_done", True):
                tk.Misc.lift(self._splash_canvas)

    def _layout_canvas(self, w: int, h: int) -> None:
        self.canvas.delete("chrome")
        t = self.theme
        # 顶栏品牌（顶栏底板已烘焙进壁纸：磨砂玻璃 + 圆角 + 高光描边）
        bar_y = 36
        if self._logo_photo is not None:
            self.canvas.create_image(42, bar_y, image=self._logo_photo, anchor="center", tags="chrome")
        else:
            self.canvas.create_rectangle(26, bar_y - 13, 58, bar_y + 13, fill=t["accent"], outline="", tags="chrome")
            self.canvas.create_text(42, bar_y, text="VI", fill=t["accent_fg"], font=("Microsoft YaHei UI", 10, "bold"), tags="chrome")
        self.canvas.create_text(66, bar_y, text="VIvidia", fill="#FFFFFF", font=("Microsoft YaHei UI", 14, "bold"), anchor="w", tags="chrome")
        self._layout_topbar(w)

        all_panels: list[FrostedPanel] = [self.home_left, self.home_right, self.settings_panel, self.wp_panel, self.tools_panel]
        if self._disclaimer_panel is not None:
            all_panels.append(self._disclaimer_panel)
        for p in all_panels:
            p.place_forget()

        dy = int(self._tab_slide)
        self._active_places: list[tuple[FrostedPanel, dict]] = []
        if self._disclaimer_active and self._disclaimer_panel is not None:
            pw = min(760, max(520, w - 80))
            ph = self._disclaimer_panel._layout_fn(pw, h) if self._disclaimer_panel._layout_fn else 460
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27, "anchor": "center", "width": pw, "height": ph}
            self._disclaimer_panel.place(**kw)
            self._active_places.append((self._disclaimer_panel, kw))
        elif self.current_tab == "home":
            lw, lh = self._home_left_size
            rw, rh = self._home_right_size
            kw1 = {"in_": self.canvas, "relx": 0.0, "rely": 1.0, "x": 28, "y": -28 + dy, "anchor": "sw", "width": lw, "height": lh}
            kw2 = {"in_": self.canvas, "relx": 1.0, "rely": 1.0, "x": -28, "y": -28 + dy, "anchor": "se", "width": rw, "height": rh}
            self.home_left.place(**kw1)
            self.home_right.place(**kw2)
            self._active_places.extend([(self.home_left, kw1), (self.home_right, kw2)])
        elif self.current_tab == "settings":
            pw = min(840, max(640, w - 80))
            ph = self.settings_panel._layout_fn(pw) if self.settings_panel._layout_fn else 480
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": pw, "height": ph}
            self.settings_panel.place(**kw)
            self._active_places.append((self.settings_panel, kw))
        elif self.current_tab == "wallpapers":
            pw = min(860, max(640, w - 80))
            ph = self.wp_panel._layout_fn(pw, h) if self.wp_panel._layout_fn else 456
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": pw, "height": ph}
            self.wp_panel.place(**kw)
            self._active_places.append((self.wp_panel, kw))
        elif self.current_tab == "tools":
            pw = min(840, max(640, w - 80))
            ph = self.tools_panel._layout_fn(pw) if self.tools_panel._layout_fn else 340
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": pw, "height": ph}
            self.tools_panel.place(**kw)
            self._active_places.append((self.tools_panel, kw))

        self._apply_panel_frosted_glass(w, h)

    def _apply_panel_frosted_glass(self, w: int, h: int) -> None:
        """为当前显示卡片烘焙对应坐标的真毛玻璃背景（高斯模糊+局部色彩自适应+顶部折射高光）。"""
        bg = self._fitted_bg
        if bg is None or bg.size != (w, h):
            return
        t = self.theme
        for panel, kw in getattr(self, "_active_places", []):
            if not panel.winfo_exists():
                continue
            pw = max(120, int(kw.get("width") or 400))
            ph = max(80, int(kw.get("height") or 200))
            relx = float(kw.get("relx", 0.0))
            rely = float(kw.get("rely", 0.0))
            ox = int(kw.get("x", 0))
            oy = int(kw.get("y", 0)) - (int(self._tab_slide) if panel is not self._disclaimer_panel else 0)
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
            frosted, local_tint = bake_frosted_crop(bg, px, py, pw, ph, t["glass_tint"])
            panel.set_frosted(frosted, local_tint)
            if panel is self.wp_panel:
                self._recolor_tree(self.wp_wrap, local_tint)

    def _t(self, key: str) -> str:
        lang = self.cfg.get("lang", "zh")
        return I18N.get(lang, I18N["zh"]).get(key, key)

    def _show_disclaimer(self, required: bool = True) -> bool:
        t = self.theme
        if self._disclaimer_panel is not None:
            try:
                self._disclaimer_panel.destroy()
            except Exception:
                pass
            self._disclaimer_panel = None

        self._disclaimer_active = True
        panel = FrostedPanel(self.canvas, border_color=t["border"], bg=t["glass_tint"], padx=22, pady=18)
        self._disclaimer_panel = panel

        title_id = panel.create_text(22, 30, text=self._t("disc_title"), fill="#FFFFFF", font=("Microsoft YaHei UI", 12, "bold"), anchor="w")

        lang_sw = PillButton(
            panel,
            text=self._t("lang_btn"),
            command=lambda: self._switch_disclaimer_lang(required),
            bg="#1E293B",
            fg="#FFFFFF",
            font=("Microsoft YaHei UI", 9, "bold"),
            radius=0,
            padx=10,
            pady=4,
            surface=t["glass_tint"],
        )
        SmoothHoverMixin.attach(lang_sw, lambda: "#1E293B", lambda: self.theme["accent_dark"])
        lsw, lsh = lang_sw.winfo_reqwidth(), lang_sw.winfo_reqheight()
        lang_win = panel.create_window(0, 0, window=lang_sw, width=lsw, height=lsh, anchor="nw")

        self._disclaimer_hint_id = panel.create_text(22, 54, text=self._t("disc_hint"), fill=t["accent"], font=("Microsoft YaHei UI", 9), anchor="nw")

        box = tk.Frame(panel, bg=t["border"], padx=1, pady=1)
        inner = tk.Frame(box, bg="#0E131B")
        inner.pack(fill="both", expand=True)

        txt = tk.Text(
            inner,
            wrap="word",
            height=18,
            bg="#0E131B",
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 9),
            relief="flat",
            bd=10,
            highlightthickness=0,
        )
        sb = ModernScrollbar(inner, command=txt.yview, theme_fn=lambda: self.theme, bg="#0E131B", width=8)

        agree_btn = PillButton(
            panel,
            text=self._t("disc_agree"),
            state="disabled" if required else "normal",
            bg=t["accent"] if not required else "#2B3548",
            fg=t["accent_fg"] if not required else "#94A3B8",
            font=("Microsoft YaHei UI", 10, "bold"),
            radius=0,
            padx=18,
            pady=8,
            surface=t["glass_tint"],
        )

        def close_disclaimer() -> None:
            self._disclaimer_active = False
            if self._disclaimer_panel is not None:
                self._disclaimer_panel.destroy()
                self._disclaimer_panel = None
            self._render_background(relayout=True)

        def on_agree() -> None:
            self.cfg["disclaimer_accepted"] = True
            self._save_config()
            close_disclaimer()

        def on_decline() -> None:
            if required:
                self.destroy()
            else:
                close_disclaimer()

        agree_btn.configure(command=on_agree)
        decline_btn = PillButton(
            panel,
            text=self._t("disc_decline") if required else self._t("nav_home").strip(),
            command=on_decline,
            bg="#1E293B",
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 9),
            radius=0,
            padx=14,
            pady=8,
            surface=t["glass_tint"],
        )
        SmoothHoverMixin.attach(decline_btn, lambda: "#1E293B", lambda: self.theme["accent_dark"])

        def unlock_if_bottom(*_args) -> None:
            if not required or not txt.winfo_exists():
                return
            _, bottom = txt.yview()
            if bottom >= 0.95:
                agree_btn.configure(state="normal", bg=self.theme["accent"], fg=self.theme["accent_fg"])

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
            panel.coords(title_id, px, 30)
            lx = px + inner_w - lsw
            panel.coords(lang_win, lx, 16)
            panel.itemconfigure(lang_win, width=lsw, height=lsh)
            panel.register_backdrop(lang_sw, lx, 16, lsw, lsh)
            panel.coords(self._disclaimer_hint_id, px, 54)
            box_h = min(330, max(200, avail_h - 270))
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

        self._disclaimer_txt = txt
        self._disclaimer_agree = agree_btn
        self._disclaimer_unlock = unlock_if_bottom
        self._render_background(relayout=True)
        self.after(60, unlock_if_bottom)
        return True

    def _switch_disclaimer_lang(self, required: bool) -> None:
        self._toggle_language()
        if self._disclaimer_active:
            self._show_disclaimer(required=required)

    def _toggle_language(self) -> None:
        self._collect_to_cfg()
        self.cfg["lang"] = "en" if self.cfg.get("lang", "zh") == "zh" else "zh"
        self._save_config()
        self._rebuild_panels_for_language()

    def _rebuild_panels_for_language(self) -> None:
        t = self.theme
        for k, key in [("home", "nav_home"), ("settings", "nav_settings"), ("wallpapers", "nav_wallpapers"), ("tools", "nav_tools")]:
            self.nav_buttons[k].configure(text=self._t(key).strip())
        self.next_wp_btn.configure(text=self._t("next_wp"))
        self.lang_btn.configure(text=self._t("lang_btn"))

        self._toggles.clear()
        for panel in (self.home_left, self.home_right, self.settings_panel, self.wp_panel, self.tools_panel):
            panel.reset()
        self._build_home_widgets()
        self._build_settings_widgets()
        self._build_wallpapers_widgets()
        self._build_tools_widgets()
        self._sync_from_cfg()
        self._apply_theme_to_ui()
        if self._disclaimer_active and self._disclaimer_panel is not None:
            self._disclaimer_panel.configure(highlightbackground=t["border"])
        self._render_background(relayout=True)
        if self.current_tab == "wallpapers":
            self._populate_wallpaper_grid()
            self._wp_grid_populated = True
        self._refresh_hw_label()

    def _show_tab(self, tab: str) -> None:
        if self._disclaimer_active:
            return
        self.current_tab = tab
        if tab == "wallpapers" and not self._wp_grid_populated:
            self._populate_wallpaper_grid()
            self._wp_grid_populated = True
        self._tab_slide = 20.0
        self._refresh_nav_styles()
        self._render_background(relayout=True)
        self._start_tab_slide(distance=20.0, duration=0.22)

    def _start_tab_slide(self, distance: float = 18.0, duration: float = 0.22) -> None:
        self._tab_slide_gen += 1
        self._tab_slide_dist = distance
        self._tab_slide_dur = max(0.05, duration)
        self._tab_slide_start = time.perf_counter()
        self._tab_slide = distance
        base_y = -28 if self.current_tab == "home" else 27
        dy0 = int(round(distance))
        for p, _ in getattr(self, "_active_places", []):
            p.place_configure(y=base_y + dy0)
        self.after(8, lambda g=self._tab_slide_gen: self._animate_tab_slide(g))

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
            return
        ease = 1.0 - (1.0 - t) ** 3
        dy = int(round(self._tab_slide_dist * (1.0 - ease)))
        self._tab_slide = float(dy)
        for p, _ in places:
            p.place_configure(y=base_y + dy)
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
        self.after(8, lambda g=self._nav_gen: self._nav_step(g))

    def _nav_step(self, gen: int) -> None:
        if gen != self._nav_gen or self._nav_anim is None:
            return
        start, src, dst = self._nav_anim
        dst = self._nav_target() or dst
        t = min(1.0, (time.perf_counter() - start) / 0.38)
        u = t - 1.0
        e = 1.0 + 2.1 * u ** 3 + 1.1 * u ** 2
        self._nav_ind = (src[0] + (dst[0] - src[0]) * e, src[1] + (dst[1] - src[1]) * e)
        if t >= 1.0:
            self._nav_ind = dst
            self._nav_anim = None
        self._draw_nav_indicator()
        if t < 1.0:
            self.after(8, lambda g=gen: self._nav_step(g))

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
        for name, b in self.home_preset_btns.items():
            if name == self._matched_preset():
                b.configure(bg=t["accent"], fg=t["accent_fg"])
            else:
                b.configure(bg="#1E293B", fg="#E2E8F0")

    def _matched_preset(self) -> str | None:
        for name, _, preset in PRESETS:
            if all(self.cfg.get(k) == v for k, v in preset.items()):
                return name
        return None

    def _tick_pulse(self) -> None:
        if self.game_proc is None and self.current_tab == "home":
            self._pulse_phase = (self._pulse_phase + 0.12) % (2 * math.pi)
            s = (math.sin(self._pulse_phase) + 1.0) * 0.5
            ht = 1.0 if self._launch_hover else 0.0
            self._launch_hover_t += (ht - self._launch_hover_t) * 0.25
            mix_t = min(1.0, s * 0.35 + self._launch_hover_t * 0.65)
            c = rgb_to_hex(mix_rgb(hex_to_rgb(self.theme["accent"]), hex_to_rgb(self.theme["accent_hover"]), mix_t))
            if str(self.launch_btn.cget("bg")).upper() != c:
                self.launch_btn.configure(bg=c)
        self.after(33, self._tick_pulse)

    def _next_wallpaper(self) -> None:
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
        self._save_config()
        self._load_active_wallpaper(animate=True)
        self._refresh_wallpaper_selection()

    def _add_custom_wallpaper(self) -> None:
        path = filedialog.askopenfilename(title="选择本地壁纸", filetypes=[("Image", "*.jpg *.jpeg *.png *.webp *.bmp"), ("All", "*.*")])
        if not path:
            return
        src = Path(path)
        WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
        dst = WALLPAPER_DIR / src.name
        shutil.copy2(src, dst)
        self._populate_wallpaper_grid()
        self._select_wallpaper(dst)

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
        self.fps_var.set(self._map_opt_label("fps_opts", FPS_MAP, str(self.cfg.get("fps", "60"))))
        self.dlss_var.set(self._map_opt_label("dlss_opts", DLSS_MAP, self.cfg.get("dlss", "balanced")))
        self.fg_var.set(self._map_opt_label("fg_opts", FG_MAP, str(self.cfg.get("framegen", "2"))))
        self.fg_type_var.set(self._map_opt_label("fg_type_opts", FG_TYPE_MAP, self.cfg.get("fg_type", "auto")))
        self.fg_backend_var.set(self._map_opt_label("fg_backend_opts", FG_BACKEND_MAP, self.cfg.get("fg_backend", "streamline")))
        self.auto_fit_var.set(bool(self.cfg.get("auto_fit_window", True)))
        self.rt_var.set(bool(self.cfg.get("ray_tracing", True)))
        self.copy_top_var.set(bool(self.cfg.get("copy_top", True)))
        self.fast_warmup_var.set(bool(self.cfg.get("fast_warmup", False)))
        self.preload_var.set(bool(self.cfg.get("preload", False)))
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
        self.cfg["fast_warmup"] = self.fast_warmup_var.get()
        self.cfg["preload"] = self.preload_var.get()
        self.cfg["extra_args"] = self.extra_var.get().strip()

    def _on_manual_change(self) -> None:
        self._collect_to_cfg()
        self._refresh_preset_buttons()
        self._refresh_preview()

    def _apply_preset(self, name: str) -> None:
        for pname, _, preset in PRESETS:
            if pname == name:
                self._collect_to_cfg()
                self.cfg.update(preset)
                self._sync_from_cfg()
                self._refresh_preset_buttons()
                return

    def _refresh_preview(self) -> None:
        self._collect_to_cfg()
        try:
            cmd = build_command(self.cfg)
            self.preview_var.set(subprocess.list2cmdline(cmd))
            res = self.cfg.get("resolution", "1440")
            dlss = self.cfg.get("dlss", "balanced")
            fg = self.cfg.get("framegen", "2")
            fps = self.cfg.get("fps", "60")
            rt_txt = self._t("rt_on") if self.cfg.get("ray_tracing", True) else self._t("rt_off")
            fg_txt = self._t("fg_x").format(fg=fg) if fg != "off" and dlss != "off" else self._t("fg_off")
            self.home_summary_var.set(f"{res} · DLSS {dlss} · {fg_txt} · {fps} FPS · {rt_txt}")

            (sw, sh), (max_cw, max_ch) = get_screen_and_window_limits()
            tw, th = target_output_size(res)
            dm = self.cfg.get("display_mode", "borderless")
            if dm in ("borderless", "fullscreen"):
                self.home_scale_var.set(self._t("scale_exact").format(sw=sw, sh=sh))
            elif self.cfg.get("auto_fit_window", True):
                self.home_scale_var.set(self._t("scale_fit").format(fw=min(tw, max_cw), fh=min(th, max_ch)))
            else:
                self.home_scale_var.set(self._t("scale_warn"))
        except Exception as exc:
            self.preview_var.set(f"参数错误: {exc}")

    def _browse_victory(self) -> None:
        path = filedialog.askopenfilename(title="选择 victory.exe", filetypes=[("Executable", "*.exe"), ("All", "*.*")])
        if path:
            self.victory_var.set(path)
            self._refresh_preview()

    def _browse_game(self) -> None:
        path = filedialog.askopenfilename(title="选择游戏主程序 (.exe)", filetypes=[("Executable", "*.exe"), ("All", "*.*")])
        if path:
            self.game_var.set(path)
            self._refresh_preview()

    def _save_clicked(self) -> None:
        self._save_config()
        self.home_status_var.set(self._t("saved"))

    def _open_dir(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(str(path))  # type: ignore[attr-defined]

    def _zip_logs(self) -> None:
        self._collect_to_cfg()
        exe = Path(self.cfg["victory_exe"])
        if not exe.is_file():
            messagebox.showerror("找不到 victory.exe", f"无效路径：\n{exe}")
            return
        out = subprocess.run([str(exe), "zip-logs"], capture_output=True, text=True, check=False)
        messagebox.showinfo("日志打包", (out.stdout or out.stderr or "").strip() or f"退出码 {out.returncode}")

    def _launch(self) -> None:
        self._save_config()
        victory_exe, game_exe = Path(self.cfg["victory_exe"]), Path(self.cfg["game_exe"])
        if not victory_exe.is_file():
            messagebox.showerror("缺少主程序", f"找不到：{victory_exe}")
            return
        if not self.cfg["game_exe"] or not game_exe.is_file():
            messagebox.showerror("缺少游戏程序", "请先在“画面与参数”里选择游戏主程序。")
            return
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
            self.launch_btn.configure(state="disabled", text=self._t("launching"))
            self.home_status_var.set(self._t("running_pid").format(pid=self.game_proc.pid))
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc))

    def _poll_process(self) -> None:
        if self.game_proc is not None:
            ret = self.game_proc.poll()
            if ret is not None:
                self.game_proc = None
                self.launch_btn.configure(state="normal", text=self._t("launch"))
                self.home_status_var.set(self._t("exited_code").format(code=ret))
        self.after(1000, self._poll_process)


if __name__ == "__main__":
    enable_dpi_awareness()
    app = LauncherApp()
    app.mainloop()