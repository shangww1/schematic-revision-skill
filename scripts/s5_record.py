# -*- coding: utf-8 -*-
"""S4.4：仓库内自包含 B15–B21 录制器（Chrome kiosk + gdigrab 1fps + ffmpeg 拼接）。

不依赖仓库外 `录制工具/` 的写死路径与 `人工/raw` 输出，保证评委 clone 后可复跑。
输出目录**固定默认** `../录制素材/hs_bga/`（与 B01–B14 的 `人工/raw` 完全隔离，
代码内加断言禁止指向 `人工/raw`）；`.mp4` 被 .gitignore 忽略、不进仓库。

用法：
    python scripts/s5_record.py                # 录制 B15–B21 全部 7 段
    python scripts/s5_record.py --only B17     # 单段重录
    python scripts/s5_record.py --dry-run      # 只打印计划，不启动 Chrome/ffmpeg

录制采用物理桌面抓屏：录制期间勿操作鼠标键盘/切窗/弹窗遮挡。
"""
from __future__ import annotations

import argparse
import ctypes
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from redact import redact as _redact  # noqa: E402

S5 = ROOT / "evidence" / "hs_bga" / "s5"
PAGES = S5 / "pages"
STORYBOARD = S5 / "storyboard.md"
OUT_DIR = (ROOT.parent / "录制素材" / "hs_bga").resolve()
CHECK_DIR = ROOT / ".work" / "s5_check"
FRAME_CHECK = S5 / "frame_check.json"
TMP = ROOT / ".work" / "s5_recap"
BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]
SEG_SEC = {"B15": 24, "B16": 32, "B17": 26, "B18": 22, "B19": 24, "B20": 28, "B21": 22}
SEG_NAME = {
    "B15": "设计规模与设计事实", "B16": "原理图闭环与 ERC", "B17": "PCB 布线 COMMIT",
    "B18": "强制回滚 ROLLBACK", "B19": "制造一致性 M5", "B20": "客户端 DRC 与诚实边界",
    "B21": "证据索引与校验",
}


def _assert_safe_out(out: Path) -> None:
    s = str(out.resolve()).replace("\\", "/").lower()
    assert "人工/raw" not in s and "人工\\raw" not in s, "禁止写入 B01–B14 冻结的 人工/raw 目录"
    assert "录制素材/hs_bga" in s, "输出必须落在 录制素材/hs_bga/"


def _find(exe: str) -> str:
    p = shutil.which(exe)
    if p:
        return p
    raise RuntimeError("%s not found on PATH" % exe)


def _find_browser() -> str:
    for b in BROWSERS:
        if Path(b).is_file():
            return b
    raise RuntimeError("no chrome/edge found")


def _visible_windows() -> list[tuple[int, int, str]]:
    u = ctypes.windll.user32
    res: list[tuple[int, int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)
    def cb(h, _l):
        if u.IsWindowVisible(h):
            n = u.GetWindowTextLengthW(h)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, buf, n + 1)
                res.append((h, _pid(h), buf.value))
        return True

    u.EnumWindows(cb, 0)
    return res


def _pid(hwnd: int) -> int:
    p = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
    return p.value


def _wait_window(pid: int, *, title_sub: str = "", timeout: float = 30.0) -> int:
    t0 = time.time()
    while time.time() - t0 < timeout:
        for h, p, t in _visible_windows():
            if p == pid and (not title_sub or title_sub in t):
                return h
        time.sleep(0.2)
    return 0


def _focus_window(hwnd: int) -> bool:
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    for _ in range(6):
        fg = u.GetForegroundWindow()
        if fg == hwnd:
            return True
        cur_tid = k.GetCurrentThreadId()
        fg_tid = u.GetWindowThreadProcessId(fg, None)
        tgt_tid = u.GetWindowThreadProcessId(hwnd, None)
        attached = []
        for t in {fg_tid, tgt_tid, cur_tid}:
            if t and u.AttachThreadInput(cur_tid, t, True):
                attached.append(t)
        u.ShowWindow(hwnd, 5)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        for t in attached:
            u.AttachThreadInput(cur_tid, t, False)
        time.sleep(0.3)
        if u.GetForegroundWindow() == hwnd:
            return True
    return u.GetForegroundWindow() == hwnd


def _screen_yavg(ffmpeg: str) -> float:
    probe = TMP / "yavg.png"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "gdigrab",
                    "-i", "desktop", "-frames:v", "1", "-y", str(probe)], check=False, timeout=30)
    p = subprocess.run([ffmpeg, "-hide_banner", "-i", str(probe), "-vf",
                        "signalstats,metadata=print:key=lavfi.signalstats.YAVG",
                        "-f", "null", "-"], capture_output=True, text=True, errors="replace", timeout=30)
    for ln in (p.stderr or "").splitlines():
        if "YAVG=" in ln:
            try:
                return float(ln.split("YAVG=")[1].split()[0])
            except ValueError:
                pass
    return -1.0


def _probe(ffprobe: str, mp4: Path) -> dict[str, Any]:
    p = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                        "format=duration,size:stream=width,height,fps",
                        "-of", "json", str(mp4)], capture_output=True, text=True, timeout=30)
    d = json.loads(p.stdout or "{}")
    fmt = d.get("format") or {}
    st = (d.get("streams") or [{}])[0]
    return {"duration": float(fmt.get("duration") or 0), "size": int(fmt.get("size") or 0),
            "width": int(st.get("width") or 0), "height": int(st.get("height") or 0),
            "fps": st.get("fps")}


def _extract_frames(ffmpeg: str, shot: str, mp4: Path, dur: float) -> list[str]:
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    tags = ("a", "b", "c")
    ts = [dur * 0.15, dur * 0.5, dur * 0.85]
    names: list[str] = []
    for tag, t in zip(tags, ts):
        name = "%s_%s.png" % (shot, tag)
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", "%.2f" % t,
                        "-i", str(mp4), "-frames:v", "1", "-y", str(CHECK_DIR / name)],
                       check=False, timeout=60)
        names.append(name)
    return names


def _device_scale_factor() -> float:
    """按物理屏幕尺寸计算 Chrome 设备缩放，让 1920×1280 的页面刚好铺满桌面。

    背景：Windows 高 DPI（如 200%，物理 2880×1920）下 Chrome 的 CSS 视口只有
    1440×960，固定 1920×1280 的页面会被右侧/底部裁掉。令缩放 = min(W/1920, H/1280)
    则视口 = 1920×1280，页面完整铺满物理屏；抓帧仍是 2880×1920，拼接后为 1920×1280。
    """
    try:
        u = ctypes.windll.user32
        try:
            u.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass
        w, h = int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))
        if w > 0 and h > 0:
            s = min(w / 1920.0, h / 1280.0)
            if s > 0.2:
                return round(s, 4)
    except Exception:  # noqa: BLE001
        pass
    return 1.5


def record_one(shot: str, *, out_dir: Path, ffmpeg: str, ffprobe: str,
               capture_sec: int | None = None) -> dict[str, Any]:
    _assert_safe_out(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = int(capture_sec or SEG_SEC[shot])
    html = PAGES / (shot + ".html")
    if not html.is_file():
        raise FileNotFoundError("page missing: %s（先运行 s5_build_pages.py）" % html)
    url = html.resolve().as_uri()
    png_dir = TMP / ("frames-" + shot)
    if png_dir.exists():
        shutil.rmtree(png_dir, ignore_errors=True)
    png_dir.mkdir(parents=True, exist_ok=True)
    profile = TMP / ("chrome-profile-" + shot)
    scale = _device_scale_factor()
    browser = subprocess.Popen([
        _find_browser(), "--kiosk", url, "--user-data-dir=%s" % profile,
        "--no-first-run", "--no-default-browser-check", "--disable-session-crashed-bubble",
        "--hide-scrollbars", "--force-device-scale-factor=%.4f" % scale,
    ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        hwnd = _wait_window(browser.pid, title_sub=shot, timeout=30)
        if not hwnd:
            hwnd = _wait_window(browser.pid, timeout=30)
        if not hwnd:
            raise RuntimeError("Chrome window not visible for %s" % shot)
        for _ in range(8):
            _focus_window(hwnd)
            y = _screen_yavg(ffmpeg)
            if y > 12:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("page not visible on screen (YAVG=%.1f)" % y)
        # 1 fps 抓桌面
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "gdigrab",
                        "-framerate", "1", "-draw_mouse", "0", "-i", "desktop",
                        "-t", str(cap), "-y", str(png_dir / "shot_%06d.png")],
                       check=True, timeout=cap + 120)
        pngs = sorted(png_dir.glob("shot_*.png"))
        if not pngs:
            raise RuntimeError("no frames captured for %s" % shot)
        mp4 = out_dir / ("%s_%s.mp4" % (shot, SEG_NAME[shot].replace(" ", "")))
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error",
                        "-framerate", "1", "-i", str(png_dir / "shot_%06d.png"),
                        "-vf", "fps=30,scale=1920:1280:force_original_aspect_ratio=decrease,"
                               "pad=1920:1280:(ow-iw)/2:(oh-ih)/2:color=black,format=yuv420p",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-movflags", "+faststart", "-y", str(mp4)], check=True, timeout=600)
        info = _probe(ffprobe, mp4)
        frames = _extract_frames(ffmpeg, shot, mp4, info["duration"])
        info.update({"shot": shot, "mp4": mp4.name,
                     "width": info["width"], "height": info["height"],
                     "frames": frames, "captureSec": cap, "deviceScale": scale})
        print("[%s] %s %.1fs %dx%d" % (shot, mp4.name, info["duration"],
                                       info["width"], info["height"]), flush=True)
        return info
    finally:
        browser.terminate()
        try:
            browser.wait(timeout=10)
        except subprocess.TimeoutExpired:
            browser.kill()
        shutil.rmtree(profile, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="只录指定段（如 B17）")
    ap.add_argument("--out-dir", default=str(OUT_DIR), help="输出目录（默认 录制素材/hs_bga）")
    ap.add_argument("--capture", type=int, default=0, help="覆盖每段抓帧秒数")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    out_dir = Path(args.out_dir).resolve()
    _assert_safe_out(out_dir)
    shots = [x.strip() for x in args.only.split(",") if x.strip()] or list(SEG_SEC)
    for s in shots:
        if s not in SEG_SEC:
            raise SystemExit("unknown shot: %s" % s)
    if args.dry_run:
        for s in shots:
            print("[dry] %s %ds -> %s/%s_*.mp4" % (s, args.capture or SEG_SEC[s],
                                                    out_dir.name, s))
        return 0
    ffmpeg, ffprobe = _find("ffmpeg"), _find("ffprobe")
    TMP.mkdir(parents=True, exist_ok=True)
    print("[record] 桌面抓屏：录制期间请勿操作鼠标键盘或切窗。输出 %s" % out_dir, flush=True)
    results = [record_one(s, out_dir=out_dir, ffmpeg=ffmpeg, ffprobe=ffprobe,
                          capture_sec=args.capture or None) for s in shots]
    # 汇总写入 frame_check.json（相对文件名，不含绝对路径）
    existing = json.loads(FRAME_CHECK.read_text(encoding="utf-8")) if FRAME_CHECK.is_file() else {}
    by_shot = {r["shot"]: r for r in (existing.get("shots") or [])}
    for r in results:
        by_shot[r["shot"]] = r
    doc = {
        "schema": "hs-bga-s5-frame-check/1",
        "outDir": "录制素材/hs_bga",
        "tag": "#嘉立创EDA AI生态热身赛",
        "shots": [by_shot[k] for k in sorted(by_shot)],
        "note": "每段抽 a/b/c 三帧到 .work/s5_check/ 供人工核对；mp4 不进仓库。",
    }
    FRAME_CHECK.write_text(json.dumps(_redact(doc), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[record] done %d shot(s); frame_check.json updated" % len(results), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
