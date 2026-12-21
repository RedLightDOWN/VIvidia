"""Unattended soak-test & crash-capture runner for VIvidia.

Usage examples:
  python scripts/soak_test.py
  python scripts/soak_test.py --minutes 15 --rounds 3
  python scripts/soak_test.py --no-debug-layer --minutes 20
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

DEFAULT_VICTORY = Path(r"D:\VIvidia\target\release\victory.exe")
DEFAULT_GAME = Path(r"C:\GTA6\Game\game_scarlett_master.exe")
LOGS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "victory" / "logs"
CRASH_ARCHIVE_DIR = LOGS_DIR / "soak_crashes"


def generate_input_script(path: Path, total_minutes: float) -> None:
    """Generate a varied gamepad stress script (menu entry + exploration + camera sweeps)."""
    total_s = max(120, int(total_minutes * 60))
    lines = [
        "# Auto-generated VIvidia unattended soak-test input script",
        "18s press A 200",
        "22s press A 200",
        "26s press A 200",
        "30s press A 200",
        "34s press A 200",
        "38s press A 200",
        "42s press A 200",
        "46s press A 200",
        "50s press A 200",
        "54s press A 200",
        "58s press A 200",
    ]
    t = 92
    step = 0
    while t < total_s - 5:
        phase = step % 6
        if phase == 0:
            # Walk forward + slow pan right
            lines.append(f"{t}s stick l 0.0 0.85")
            lines.append(f"{t}s stick r 0.55 0.0")
        elif phase == 1:
            # Sprint + fast pan left (stresses streaming + PSOs)
            lines.append(f"{t}s stick l 0.25 1.0")
            lines.append(f"{t}s press LEFT_STICK 150")
            lines.append(f"{t}s stick r -0.90 0.10")
        elif phase == 2:
            # Strafe right + look up/down + aim trigger
            lines.append(f"{t}s stick l 0.80 0.40")
            lines.append(f"{t}s stick r 0.35 -0.25")
            lines.append(f"{t}s trigger l 0.8")
        elif phase == 3:
            # Release trigger, turn around, sprint opposite direction
            lines.append(f"{t}s trigger l 0.0")
            lines.append(f"{t}s stick l -0.45 0.90")
            lines.append(f"{t}s stick r 0.95 0.0")
        elif phase == 4:
            # Jump / interact + steady walk
            lines.append(f"{t}s press X 180")
            lines.append(f"{t}s stick l 0.0 0.75")
            lines.append(f"{t}s stick r -0.45 0.15")
        else:
            # Brief steady camera sweep + fire/interact pulse
            lines.append(f"{t}s trigger r 0.7")
            lines.append(f"{t + 1}s trigger r 0.0")
            lines.append(f"{t}s stick l -0.75 0.50")
            lines.append(f"{t}s stick r 0.70 -0.10")
        t += 6
        step += 1

    lines.append(f"{total_s - 2}s stick l 0.0 0.0")
    lines.append(f"{total_s - 2}s stick r 0.0 0.0")
    lines.append(f"{total_s - 2}s trigger l 0.0")
    lines.append(f"{total_s - 2}s trigger r 0.0")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def kill_game_processes() -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-Process game_scarlett_master,victory -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue"],
        capture_output=True,
    )


def find_latest_log(since_ts: float) -> Path | None:
    if not LOGS_DIR.is_dir():
        return None
    candidates = [p for p in LOGS_DIR.glob("victory-play-*.log") if p.stat().st_mtime >= since_ts - 2.0]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def summarize_log(log_path: Path) -> dict:
    fps_vals: list[float] = []
    draws_vals: list[int] = []
    errors: list[str] = []
    d3d_warns: list[str] = []
    entered_world = False
    with log_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "DLSS: feature made" in line:
                entered_world = True
            m = re.search(r"INFO victory_gpu::host: ([\d.]+) fps, .*?, (\d+) draws/frame", line)
            if m:
                draws = int(m.group(3))
                if draws >= 1000:
                    fps_vals.append(float(m.group(1)))
                    draws_vals.append(draws)
            if " ERROR " in line and "in the line at the removal" not in line and "landing at the removal" not in line:
                errors.append(line.strip()[:260])
            if "D3D12 debug layer:" in line and "severity=1" in line:
                d3d_warns.append(line.strip()[:260])
    return {
        "entered_world": entered_world,
        "samples": len(fps_vals),
        "avg_fps": (sum(fps_vals) / len(fps_vals)) if fps_vals else 0.0,
        "avg_draws": (sum(draws_vals) / len(draws_vals)) if draws_vals else 0.0,
        "errors": errors[:12],
        "d3d_sev1": d3d_warns[:12],
    }


def build_victory_cmd(
    victory_exe: Path,
    game_exe: Path,
    script_path: Path,
    debug_layer: bool,
    dred: bool,
    extra_sets: list[str],
) -> list[str]:
    cmd = [
        str(victory_exe),
        "play",
        str(game_exe),
        "--res", "1440",
        "--dlss", "quality",
        "--framegen", "2",
        "--fg-type", "auto",
        "--fps", "120",
        "--set", "VICTORY_FG_BACKEND=streamline",
        "--set", "VICTORY_DISPLAY_MODE=borderless",
        "--set", "VICTORY_BORDERLESS_EXACT=1",
        "--set", "VICTORY_COPY_TOP=1",
        "--set", "VICTORY_KEEP_GRAPHICS_PIPELINES=1",
        "--set", "VICTORY_TIER_STAGE2=1",
        "--set", "VICTORY_TIER_STAGE3=1",
        "--set", "VICTORY_TIER_STAGE4=1",
        "--set", "VICTORY_TIER_STAGE5=1",
        "--set", "VICTORY_OBJECT_DIRECT=1",
        "--set", "VICTORY_EARLY_DEPTH_RECOVER=1",
        "--set", "VICTORY_SKIP_INTRO=1",
        "--set", f"VICTORY_INPUT_SCRIPT={script_path}",
    ]
    if debug_layer:
        cmd.extend(["--set", "VICTORY_D3D12_DEBUG=1"])
    if dred:
        cmd.extend(["--set", "VICTORY_D3D12_DRED=1"])
    for item in extra_sets:
        cmd.extend(["--set", item])
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(description="Unattended VIvidia soak-test runner")
    parser.add_argument("--minutes", type=float, default=10.0, help="Minutes per round (default: 10)")
    parser.add_argument("--rounds", type=int, default=1, help="Number of rounds (default: 1)")
    parser.add_argument("--no-debug-layer", action="store_true", help="Disable VICTORY_D3D12_DEBUG=1")
    parser.add_argument("--no-dred", action="store_true", help="Disable VICTORY_D3D12_DRED=1")
    parser.add_argument("--set", dest="extra_sets", action="append", default=[], help="Extra KEY=VALUE passed via --set")
    args = parser.parse_args()

    CRASH_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    script_path = CRASH_ARCHIVE_DIR / "soak_input.txt"
    generate_input_script(script_path, args.minutes)
    report_path = CRASH_ARCHIVE_DIR / "soak_report.txt"

    cmd = build_victory_cmd(
        DEFAULT_VICTORY,
        DEFAULT_GAME,
        script_path,
        debug_layer=not args.no_debug_layer,
        dred=not args.no_dred,
        extra_sets=args.extra_sets,
    )

    overall_ok = True
    for r in range(1, args.rounds + 1):
        kill_game_processes()
        time.sleep(1.5)
        t0 = time.time()
        print(f"[SOAK] Round {r}/{args.rounds} starting ({args.minutes:.1f} min)...")
        proc = subprocess.Popen(cmd)
        deadline = t0 + args.minutes * 60.0
        crashed = False
        exit_code = 0

        while time.time() < deadline:
            rc = proc.poll()
            if rc is not None:
                crashed = True
                exit_code = rc
                break
            time.sleep(2.0)

        elapsed = time.time() - t0
        if not crashed:
            kill_game_processes()
            time.sleep(2.0)

        log = find_latest_log(t0)
        ts_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if log is not None:
            info = summarize_log(log)
            status = "CRASH" if crashed else "PASS"
            if crashed:
                overall_ok = False
                archived = CRASH_ARCHIVE_DIR / f"crash_r{r}_{log.name}"
                shutil.copy2(log, archived)
            summary_lines = [
                f"[{ts_str}] Round {r}: {status} (elapsed={elapsed:.1f}s, exit={exit_code}, world={info['entered_world']}, "
                f"avg_fps={info['avg_fps']:.2f}, avg_draws={info['avg_draws']:.0f}, log={log.name})"
            ]
            for e in info["errors"]:
                summary_lines.append(f"  ERROR: {e}")
            for w in info["d3d_sev1"]:
                summary_lines.append(f"  D3D12_SEV1: {w}")
            block = "\n".join(summary_lines)
            print(block)
            with report_path.open("a", encoding="utf-8") as rf:
                rf.write(block + "\n")
        else:
            overall_ok = False
            msg = f"[{ts_str}] Round {r}: NO_LOG_FOUND (elapsed={elapsed:.1f}s, exit={exit_code})"
            print(msg)
            with report_path.open("a", encoding="utf-8") as rf:
                rf.write(msg + "\n")

    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
