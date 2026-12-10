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
import tkinter as tk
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
        "wp_badge": "  主题色  ",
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
        "wp_badge": "  Accent  ",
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


class SmoothHoverMixin:
    """为任意 tk.Button 提供 60fps 平滑悬停颜色渐变动画。"""

    @staticmethod
    def attach(btn: tk.Button, base_fn, hover_fn) -> None:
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
    """平滑滑动动画胶囊开关。"""

    def __init__(self, parent: tk.Widget, var: tk.BooleanVar, theme: dict[str, str], command=None, bg: str = "#141923") -> None:
        super().__init__(parent, width=44, height=22, bg=bg, highlightthickness=0, cursor="hand2")
        self.var = var
        self.theme = theme
        self.command = command
        self.pos = 1.0 if var.get() else 0.0
        self.anim_id = None
        self.bind("<Button-1>", self._toggle)
        self.var.trace_add("write", lambda *_: self._animate_to(1.0 if self.var.get() else 0.0))
        self._draw()

    def set_theme(self, theme: dict[str, str], bg: str) -> None:
        self.theme = theme
        self.configure(bg=bg)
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
        self.anim_id = self.after(16, lambda: self._animate_to(target))

    def _draw(self) -> None:
        self.delete("all")
        off_col = (45, 55, 72)
        on_col = hex_to_rgb(self.theme["accent"])
        track = rgb_to_hex(mix_rgb(off_col, on_col, self.pos))
        knob = rgb_to_hex(mix_rgb((160, 174, 192), (255, 255, 255), self.pos))
        self.create_oval(1, 1, 21, 21, fill=track, outline="")
        self.create_oval(23, 1, 43, 21, fill=track, outline="")
        self.create_rectangle(11, 1, 33, 21, fill=track, outline="")
        kx = 4 + self.pos * 22
        self.create_oval(kx, 4, kx + 14, 18, fill=knob, outline="")


class LauncherApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1280x720")
        self.minsize(1024, 576)
        self.configure(bg="#0B0E14")
        ico_file = resolve_asset(LOGO_ICO, "vividia_logo.ico")
        png_file = resolve_asset(LOGO_PNG, "vividia_logo.png")
        if ico_file.is_file():
            try:
                self.iconbitmap(str(ico_file))
            except Exception:
                pass
        self._logo_photo: ImageTk.PhotoImage | None = None
        if png_file.is_file():
            try:
                lim = Image.open(png_file).convert("RGBA").resize((30, 30), Image.Resampling.LANCZOS)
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
        self._fitted_size = (0, 0)
        self._prev_bg: Image.Image | None = None
        self._bg_photo: ImageTk.PhotoImage | None = None
        self._bg_item = None
        self._fade_step = 1.0
        self._pulse_phase = 0.0
        self._launch_hover = False
        self._launch_hover_t = 0.0
        self._tab_slide = 0.0
        self._card_items: list[tuple[int, int, int]] = []
        self._disclaimer_active = False
        self._disclaimer_panel: tk.Frame | None = None
        self._win_size = (0, 0)
        self._thumb_photos: list[ImageTk.PhotoImage] = []
        self._toggles: list[AnimatedToggle] = []

        self._setup_ttk()
        self._build_shell()
        self._load_active_wallpaper(animate=False)
        self._sync_from_cfg()
        self._show_tab("home")
        self.after(1000, self._poll_process)
        self.after(33, self._tick_pulse)
        if not self.cfg.get("disclaimer_accepted", False):
            self.after(120, lambda: self._show_disclaimer(required=True))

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

        # 悬浮顶栏控件 (创建一次，布局在 _layout_canvas)
        self.nav_buttons: dict[str, tk.Button] = {}
        for key, label_key in [("home", "nav_home"), ("settings", "nav_settings"), ("wallpapers", "nav_wallpapers"), ("tools", "nav_tools")]:
            b = tk.Button(
                self.canvas,
                text=self._t(label_key),
                command=lambda k=key: self._show_tab(k),
                relief="flat",
                bd=0,
                cursor="hand2",
                font=("Microsoft YaHei UI", 10, "bold"),
                padx=12,
                pady=6,
            )
            SmoothHoverMixin.attach(
                b,
                lambda k=key: self.theme["accent"] if k == self.current_tab else self.theme["glass_tint"],
                lambda k=key: self.theme["accent_hover"] if k == self.current_tab else self.theme["accent_dark"],
            )
            self.nav_buttons[key] = b

        self.next_wp_btn = tk.Button(
            self.canvas,
            text=self._t("next_wp"),
            command=self._next_wallpaper,
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9),
            padx=10,
            pady=5,
        )
        SmoothHoverMixin.attach(self.next_wp_btn, lambda: self.theme["glass_tint"], lambda: self.theme["accent_dark"])

        self.lang_btn = tk.Button(
            self.canvas,
            text=self._t("lang_btn"),
            command=self._toggle_language,
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=10,
            pady=5,
        )
        SmoothHoverMixin.attach(self.lang_btn, lambda: self.theme["glass_tint"], lambda: self.theme["accent_dark"])

        # 各页容器 Frame：自带像素级精确边框 (highlightthickness=2)，绝不错位
        self.home_left = tk.Frame(self.canvas, bg=self.theme["glass_tint"], padx=18, pady=16, highlightthickness=2, highlightbackground=self.theme["border"])
        self.home_right = tk.Frame(self.canvas, bg=self.theme["glass_tint"], padx=18, pady=14, highlightthickness=2, highlightbackground=self.theme["border"])
        self.settings_panel = tk.Frame(self.canvas, bg=self.theme["glass_tint"], padx=22, pady=18, highlightthickness=2, highlightbackground=self.theme["border"])
        self.wp_panel = tk.Frame(self.canvas, bg=self.theme["glass_tint"], padx=20, pady=16, highlightthickness=2, highlightbackground=self.theme["border"])
        self.tools_panel = tk.Frame(self.canvas, bg=self.theme["glass_tint"], padx=22, pady=18, highlightthickness=2, highlightbackground=self.theme["border"])

        self._build_home_widgets()
        self._build_settings_widgets()
        self._build_wallpapers_widgets()
        self._build_tools_widgets()

    def _build_home_widgets(self) -> None:
        t = self.theme
        # 左下磨砂信息卡：一键预设 + 状态
        self.home_title_lbl = tk.Label(
            self.home_left,
            text="Grand Theft Auto VI",
            bg=t["glass_tint"],
            fg="#FFFFFF",
            font=("Microsoft YaHei UI", 15, "bold"),
            anchor="w",
        )
        self.home_title_lbl.pack(fill="x")
        self.home_sub_lbl = tk.Label(
            self.home_left,
            text=self._t("home_sub"),
            bg=t["glass_tint"],
            fg="#94A3B8",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.home_sub_lbl.pack(fill="x", pady=(2, 10))

        self.preset_row = tk.Frame(self.home_left, bg=t["glass_tint"])
        self.preset_row.pack(fill="x", pady=(0, 10))
        self.home_preset_btns: dict[str, tk.Button] = {}
        preset_labels = self._t("presets")
        for idx, (name, _, _) in enumerate(PRESETS):
            b = tk.Button(
                self.preset_row,
                text=preset_labels[idx],
                command=lambda n=name: self._apply_preset(n),
                relief="flat",
                bd=0,
                cursor="hand2",
                font=("Microsoft YaHei UI", 9, "bold"),
                padx=10,
                pady=5,
            )
            b.pack(side="left", padx=(0, 6))
            SmoothHoverMixin.attach(
                b,
                lambda n=name: self.theme["accent"] if n == self._matched_preset() else "#1E293B",
                lambda n=name: self.theme["accent_hover"] if n == self._matched_preset() else self.theme["accent_dark"],
            )
            self.home_preset_btns[name] = b

        self.home_summary_var = tk.StringVar()
        self.home_summary_lbl = tk.Label(
            self.home_left,
            textvariable=self.home_summary_var,
            bg=t["glass_tint"],
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.home_summary_lbl.pack(fill="x")

        self.home_scale_var = tk.StringVar()
        self.home_scale_lbl = tk.Label(
            self.home_left,
            textvariable=self.home_scale_var,
            bg=t["accent_dark"],
            fg=t["accent"],
            font=("Microsoft YaHei UI", 8, "bold"),
            anchor="w",
            padx=8,
            pady=4,
        )
        self.home_scale_lbl.pack(fill="x", pady=(8, 0))

        # 右下主启动卡片
        self.launch_btn = tk.Button(
            self.home_right,
            text=self._t("launch"),
            command=self._launch,
            bg=t["accent"],
            fg=t["accent_fg"],
            activebackground=t["accent_hover"],
            activeforeground=t["accent_fg"],
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 14, "bold"),
            padx=34,
            pady=12,
        )
        self.launch_btn.pack(fill="x")
        self.launch_btn.bind("<Enter>", lambda _e: setattr(self, "_launch_hover", True))
        self.launch_btn.bind("<Leave>", lambda _e: setattr(self, "_launch_hover", False))
        self.launch_btn.bind("<ButtonPress-1>", lambda _e: self.launch_btn.configure(pady=13, padx=32) if str(self.launch_btn["state"]) != "disabled" else None)
        self.launch_btn.bind("<ButtonRelease-1>", lambda _e: self.launch_btn.configure(pady=12, padx=34) if str(self.launch_btn["state"]) != "disabled" else None)

        self.home_status_var = tk.StringVar(value=self._t("home_hint"))
        self.home_status_lbl = tk.Label(
            self.home_right,
            textvariable=self.home_status_var,
            bg=t["glass_tint"],
            fg="#94A3B8",
            font=("Microsoft YaHei UI", 8),
            anchor="center",
        )
        self.home_status_lbl.pack(fill="x", pady=(8, 0))

    def _build_settings_widgets(self) -> None:
        t = self.theme
        tk.Label(self.settings_panel, text=self._t("settings_title"), bg=t["glass_tint"], fg="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold")).pack(anchor="w", pady=(0, 12))

        path_f = tk.Frame(self.settings_panel, bg=t["glass_tint"])
        path_f.pack(fill="x", pady=(0, 10))
        path_f.columnconfigure(1, weight=1)
        self.victory_var = tk.StringVar()
        self.game_var = tk.StringVar()
        for r, (lbl, var, cb) in enumerate([(self._t("victory_exe"), self.victory_var, self._browse_victory), (self._t("game_exe"), self.game_var, self._browse_game)]):
            tk.Label(path_f, text=lbl, bg=t["glass_tint"], fg="#CBD5E1", font=("Microsoft YaHei UI", 9)).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 10))
            tk.Entry(path_f, textvariable=var, bg="#0E131B", fg="#F8FAFC", insertbackground="#FFFFFF", relief="flat", highlightthickness=1, highlightbackground=t["border"], font=("Consolas", 9)).grid(row=r, column=1, sticky="ew", pady=4, ipady=4)
            tk.Button(path_f, text=self._t("browse"), command=cb, bg="#1E293B", fg="#F8FAFC", relief="flat", bd=0, cursor="hand2", padx=10, pady=4).grid(row=r, column=2, padx=(8, 0), pady=4)

        grid = tk.Frame(self.settings_panel, bg=t["glass_tint"])
        grid.pack(fill="x", pady=(4, 8))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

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
        for r, c, title, var, vals in fields:
            cell = tk.Frame(grid, bg=t["glass_tint"])
            cell.grid(row=r, column=c, sticky="ew", padx=(0 if c == 0 else 10, 10 if c == 0 else 0), pady=(0, 8))
            tk.Label(cell, text=title, bg=t["glass_tint"], fg="#94A3B8", font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(0, 2))
            cb = ttk.Combobox(cell, textvariable=var, values=vals, state="readonly", style="PCL.TCombobox", font=("Microsoft YaHei UI", 9))
            cb.pack(fill="x")
            cb.bind("<<ComboboxSelected>>", lambda _e: self._on_manual_change())

        self.auto_fit_var = tk.BooleanVar()
        self.rt_var = tk.BooleanVar()
        self.copy_top_var = tk.BooleanVar()
        self.fast_warmup_var = tk.BooleanVar()
        self.preload_var = tk.BooleanVar()

        sw_grid = tk.Frame(self.settings_panel, bg=t["glass_tint"])
        sw_grid.pack(fill="x", pady=(6, 0))
        sw_grid.columnconfigure(0, weight=1)
        sw_grid.columnconfigure(1, weight=1)

        for r, c, lbl, var in [
            (0, 0, self._t("sw_autofit"), self.auto_fit_var),
            (0, 1, self._t("sw_rt"), self.rt_var),
            (1, 0, self._t("sw_copytop"), self.copy_top_var),
            (1, 1, self._t("sw_fast"), self.fast_warmup_var),
            (2, 0, self._t("sw_preload"), self.preload_var),
        ]:
            rf = tk.Frame(sw_grid, bg=t["glass_tint"])
            rf.grid(row=r, column=c, sticky="ew", pady=4)
            sw = AnimatedToggle(rf, var, self.theme, command=self._on_manual_change, bg=t["glass_tint"])
            sw.pack(side="left")
            self._toggles.append(sw)
            tk.Label(rf, text=lbl, bg=t["glass_tint"], fg="#F1F5F9", font=("Microsoft YaHei UI", 9), padx=8).pack(side="left")

    def _build_wallpapers_widgets(self) -> None:
        t = self.theme
        head = tk.Frame(self.wp_panel, bg=t["glass_tint"])
        head.pack(fill="x", pady=(0, 10))
        tk.Label(head, text=self._t("wp_title"), bg=t["glass_tint"], fg="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold")).pack(side="left")
        self.wp_theme_badge = tk.Label(head, text=self._t("wp_badge"), bg=t["accent"], fg=t["accent_fg"], font=("Microsoft YaHei UI", 9, "bold"), padx=8, pady=3)
        self.wp_theme_badge.pack(side="right", padx=(8, 0))
        tk.Button(head, text=self._t("wp_add"), command=self._add_custom_wallpaper, bg="#1E293B", fg="#FFFFFF", relief="flat", bd=0, cursor="hand2", font=("Microsoft YaHei UI", 9), padx=12, pady=4).pack(side="right")

        # 可滚动缩略图容器
        wrap = tk.Frame(self.wp_panel, bg=t["glass_tint"])
        wrap.pack(fill="both", expand=True)
        self.wp_scroll = tk.Canvas(wrap, bg=t["glass_tint"], highlightthickness=0, bd=0, height=380)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.wp_scroll.yview)
        self.wp_grid = tk.Frame(self.wp_scroll, bg=t["glass_tint"])
        self.wp_grid.bind("<Configure>", lambda _e: self.wp_scroll.configure(scrollregion=self.wp_scroll.bbox("all")))
        self.wp_scroll.create_window((0, 0), window=self.wp_grid, anchor="nw")
        self.wp_scroll.configure(yscrollcommand=sb.set)
        self.wp_scroll.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.wp_scroll.bind("<MouseWheel>", lambda e: self.wp_scroll.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        self._populate_wallpaper_grid()

    def _populate_wallpaper_grid(self) -> None:
        for w in self.wp_grid.winfo_children():
            w.destroy()
        self._thumb_photos.clear()
        self.wallpapers = list_wallpapers()
        cols = 4
        for idx, p in enumerate(self.wallpapers):
            r, c = divmod(idx, cols)
            cell = tk.Frame(self.wp_grid, bg=self.theme["border"], padx=1, pady=1, cursor="hand2")
            cell.grid(row=r, column=c, padx=6, pady=6)
            inner = tk.Frame(cell, bg="#0E131B", padx=4, pady=4, cursor="hand2")
            inner.pack()
            try:
                im = Image.open(p).convert("RGB")
                im.thumbnail((176, 99), Image.Resampling.LANCZOS)
                ph = ImageTk.PhotoImage(im)
                self._thumb_photos.append(ph)
                lbl = tk.Label(inner, image=ph, bg="#0E131B", cursor="hand2")
                lbl.pack()
            except Exception:
                lbl = tk.Label(inner, text=p.stem[:14], width=22, height=6, bg="#0E131B", fg="#94A3B8")
                lbl.pack()
            short = p.stem.replace("_landscape", "").replace("_", " ")
            txt = tk.Label(inner, text=short[:22], bg="#0E131B", fg="#CBD5E1", font=("Microsoft YaHei UI", 8), cursor="hand2")
            txt.pack(pady=(3, 0))
            for w in (cell, inner, lbl, txt):
                w.bind("<Button-1>", lambda *_args, path=p: self._select_wallpaper(path))

    def _build_tools_widgets(self) -> None:
        t = self.theme
        tk.Label(self.tools_panel, text=self._t("tools_title"), bg=t["glass_tint"], fg="#FFFFFF", font=("Microsoft YaHei UI", 13, "bold")).pack(anchor="w", pady=(0, 12))

        row = tk.Frame(self.tools_panel, bg=t["glass_tint"])
        row.pack(fill="x", pady=(0, 14))
        for txt, cb in [
            (self._t("btn_logs"), lambda: self._open_dir(VICTORY_HOME / "logs")),
            (self._t("btn_saves"), lambda: self._open_dir(VICTORY_HOME / "data")),
            (self._t("btn_zip"), self._zip_logs),
            (self._t("btn_save"), self._save_clicked),
            (self._t("btn_disclaimer"), lambda: self._show_disclaimer(required=False)),
        ]:
            tb = tk.Button(row, text=txt, command=cb, bg="#1E293B", fg="#F8FAFC", relief="flat", bd=0, cursor="hand2", font=("Microsoft YaHei UI", 9, "bold"), padx=14, pady=8)
            tb.pack(side="left", padx=(0, 8))
            SmoothHoverMixin.attach(tb, lambda: "#1E293B", lambda: self.theme["accent_dark"])

        tk.Label(self.tools_panel, text=self._t("extra_lbl"), bg=t["glass_tint"], fg="#94A3B8", font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(0, 4))
        self.extra_var = tk.StringVar()
        e = tk.Entry(self.tools_panel, textvariable=self.extra_var, bg="#0E131B", fg="#F8FAFC", insertbackground="#FFFFFF", relief="flat", highlightthickness=1, highlightbackground=t["border"], font=("Consolas", 9))
        e.pack(fill="x", ipady=5, pady=(0, 12))
        e.bind("<KeyRelease>", lambda _e: self._refresh_preview())

        tk.Label(self.tools_panel, text=self._t("preview_lbl"), bg=t["glass_tint"], fg="#94A3B8", font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(0, 4))
        self.preview_var = tk.StringVar()
        tk.Label(self.tools_panel, textvariable=self.preview_var, bg="#0E131B", fg="#94A3B8", font=("Consolas", 9), wraplength=760, justify="left", padx=10, pady=10).pack(fill="x")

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
        self.next_wp_btn.configure(bg=t["glass_tint"], fg="#E2E8F0", activebackground=t["accent_dark"])
        self.lang_btn.configure(bg=t["glass_tint"], fg="#E2E8F0", activebackground=t["accent_dark"])
        if self._disclaimer_active and self._disclaimer_panel is not None:
            self._disclaimer_panel.configure(highlightbackground=t["border"])
            self._recolor_tree(self._disclaimer_panel, t["glass_tint"])
        for panel in (self.home_left, self.home_right, self.settings_panel, self.wp_panel, self.tools_panel):
            panel.configure(highlightbackground=t["border"])
            self._recolor_tree(panel, t["glass_tint"])
        self.launch_btn.configure(bg=t["accent"], fg=t["accent_fg"], activebackground=t["accent_hover"], activeforeground=t["accent_fg"])
        self.home_scale_lbl.configure(bg=t["accent_dark"], fg=t["accent"])
        self.wp_theme_badge.configure(bg=t["accent"], fg=t["accent_fg"])
        for sw in self._toggles:
            sw.set_theme(t, t["glass_tint"])
        self._refresh_nav_styles()
        self._refresh_preset_buttons()

    def _recolor_tree(self, widget: tk.Widget, bg: str) -> None:
        if isinstance(widget, (tk.Frame, tk.Label)):
            cur = str(widget.cget("bg"))
            if cur not in ("#0E131B", self.theme["accent"], self.theme["accent_dark"]):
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
                shown = Image.blend(self._prev_bg, self._fitted_bg, self._fade_step)
            else:
                shown = self._fitted_bg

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
            self._render_background()

    def _layout_canvas(self, w: int, h: int) -> None:
        self.canvas.delete("chrome")
        t = self.theme
        # 顶部半透明条与左侧品牌 Logo
        self.canvas.create_rectangle(0, 0, w, 54, fill="#0D1119", stipple="gray50", outline="", tags="chrome")
        if self._logo_photo is not None:
            self.canvas.create_image(36, 27, image=self._logo_photo, anchor="center", tags="chrome")
        else:
            self.canvas.create_rectangle(20, 14, 52, 40, fill=t["accent"], outline="", tags="chrome")
            self.canvas.create_text(36, 27, text="VI", fill=t["accent_fg"], font=("Microsoft YaHei UI", 10, "bold"), tags="chrome")
        self.canvas.create_text(64, 27, text="VIvidia", fill="#FFFFFF", font=("Microsoft YaHei UI", 14, "bold"), anchor="w", tags="chrome")

        # 动态居中导航按钮（使用 place 定位，不销毁重建，绝不闪烁或错位）
        gap = 8
        widths = [btn.winfo_reqwidth() for btn in self.nav_buttons.values()]
        total_nav_w = sum(widths) + gap * (len(widths) - 1)
        left_bound = 155
        right_bound = w - 215
        cur_x = max(left_bound, (left_bound + right_bound - total_nav_w) // 2)
        for btn, bw in zip(self.nav_buttons.values(), widths):
            btn.place(in_=self.canvas, x=cur_x + bw // 2, y=27, anchor="center")
            cur_x += bw + gap

        nwp_w = self.next_wp_btn.winfo_reqwidth()
        self.next_wp_btn.place(in_=self.canvas, relx=1.0, x=-16, y=27, anchor="e")
        self.lang_btn.place(in_=self.canvas, relx=1.0, x=-24 - nwp_w, y=27, anchor="e")

        # 先隐藏所有卡片，再按 relx/rely 精确定位当前页卡片
        all_panels = [self.home_left, self.home_right, self.settings_panel, self.wp_panel, self.tools_panel]
        if self._disclaimer_panel is not None:
            all_panels.append(self._disclaimer_panel)
        for p in all_panels:
            p.place_forget()

        dy = int(self._tab_slide)
        self._active_places: list[tuple[tk.Frame, dict]] = []
        if self._disclaimer_active and self._disclaimer_panel is not None:
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27, "anchor": "center", "width": min(760, max(520, w - 80))}
            self._disclaimer_panel.place(**kw)
            self._active_places.append((self._disclaimer_panel, kw))
        elif self.current_tab == "home":
            kw1 = {"in_": self.canvas, "relx": 0.0, "rely": 1.0, "x": 28, "y": -28 + dy, "anchor": "sw"}
            kw2 = {"in_": self.canvas, "relx": 1.0, "rely": 1.0, "x": -28, "y": -28 + dy, "anchor": "se"}
            self.home_left.place(**kw1)
            self.home_right.place(**kw2)
            self._active_places.extend([(self.home_left, kw1), (self.home_right, kw2)])
        elif self.current_tab == "settings":
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": min(840, max(640, w - 80))}
            self.settings_panel.place(**kw)
            self._active_places.append((self.settings_panel, kw))
        elif self.current_tab == "wallpapers":
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": min(860, max(640, w - 80))}
            self.wp_panel.place(**kw)
            self._active_places.append((self.wp_panel, kw))
        elif self.current_tab == "tools":
            kw = {"in_": self.canvas, "relx": 0.5, "rely": 0.5, "y": 27 + dy, "anchor": "center", "width": min(840, max(640, w - 80))}
            self.tools_panel.place(**kw)
            self._active_places.append((self.tools_panel, kw))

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
        panel = tk.Frame(
            self.canvas,
            bg=t["glass_tint"],
            padx=22,
            pady=18,
            highlightthickness=2,
            highlightbackground=t["border"],
        )
        self._disclaimer_panel = panel

        # 顶栏：标题 + 右侧 中/EN 切换按钮
        head = tk.Frame(panel, bg=t["glass_tint"])
        head.pack(fill="x", pady=(0, 6))
        tk.Label(
            head,
            text=self._t("disc_title"),
            bg=t["glass_tint"],
            fg="#FFFFFF",
            font=("Microsoft YaHei UI", 12, "bold"),
            anchor="w",
        ).pack(side="left")

        lang_sw = tk.Button(
            head,
            text=self._t("lang_btn"),
            command=lambda: self._switch_disclaimer_lang(required),
            bg="#1E293B",
            fg="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=10,
            pady=3,
        )
        lang_sw.pack(side="right")
        SmoothHoverMixin.attach(lang_sw, lambda: "#1E293B", lambda: self.theme["accent_dark"])

        tk.Label(
            panel,
            text=self._t("disc_hint"),
            bg=t["glass_tint"],
            fg=t["accent"],
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        # 底部按钮栏必须先 pack(side="bottom")，确保永远不会被文本框挤出视野
        btn_row = tk.Frame(panel, bg=t["glass_tint"])
        btn_row.pack(side="bottom", fill="x", pady=(12, 0))

        agree_btn = tk.Button(
            btn_row,
            text=self._t("disc_agree"),
            state="disabled" if required else "normal",
            bg=t["accent"] if not required else "#2B3548",
            fg=t["accent_fg"] if not required else "#94A3B8",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=18,
            pady=8,
        )
        agree_btn.pack(side="right")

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
        tk.Button(
            btn_row,
            text=self._t("disc_decline") if required else self._t("nav_home").strip(),
            command=on_decline,
            bg="#1E293B",
            fg="#E2E8F0",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9),
            padx=14,
            pady=8,
        ).pack(side="left")

        # 中间可滚动条款框（固定合理高度，绝不撑爆）
        box = tk.Frame(panel, bg=t["border"], padx=1, pady=1)
        box.pack(fill="both", expand=True)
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
        sb = ttk.Scrollbar(inner, orient="vertical", command=txt.yview)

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
            self.nav_buttons[k].configure(text=self._t(key))
        self.next_wp_btn.configure(text=self._t("next_wp"))
        self.lang_btn.configure(text=self._t("lang_btn"))

        self._toggles.clear()
        for panel in (self.home_left, self.home_right, self.settings_panel, self.wp_panel, self.tools_panel):
            for ch in panel.winfo_children():
                ch.destroy()
        self._build_home_widgets()
        self._build_settings_widgets()
        self._build_wallpapers_widgets()
        self._build_tools_widgets()
        self._sync_from_cfg()
        self._apply_theme_to_ui()
        if self._disclaimer_active and self._disclaimer_panel is not None:
            self._disclaimer_panel.configure(highlightbackground=t["border"])
            self._recolor_tree(self._disclaimer_panel, t["glass_tint"])
        self._render_background(relayout=True)

    def _show_tab(self, tab: str) -> None:
        if self._disclaimer_active:
            return
        self.current_tab = tab
        self._tab_slide = 14.0
        self._refresh_nav_styles()
        self._render_background(relayout=True)
        self._animate_tab_slide()

    def _animate_tab_slide(self) -> None:
        if self._tab_slide <= 0.5:
            self._tab_slide = 0.0
            for p, _ in getattr(self, "_active_places", []):
                p.place_configure(y=-28 if self.current_tab == "home" else 27)
            return
        self._tab_slide *= 0.65
        dy = int(self._tab_slide)
        for p, _ in getattr(self, "_active_places", []):
            p.place_configure(y=(-28 if self.current_tab == "home" else 27) + dy)
        self.after(16, self._animate_tab_slide)

    def _refresh_nav_styles(self) -> None:
        t = self.theme
        for k, b in self.nav_buttons.items():
            if k == self.current_tab:
                b.configure(bg=t["accent"], fg=t["accent_fg"], activebackground=t["accent_hover"])
            else:
                b.configure(bg=t["glass_tint"], fg="#CBD5E1", activebackground=t["accent_dark"])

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
