"""R0 · 从手元视频抽「选曲段 + 结算段」候选帧，供人工标注（源视频只读）。

结算画面必在片尾、选曲画面在片头，因此只抽头尾两段，避免全片解码。

用法：
    .venv/Scripts/python.exe tools/sample_frames.py "E:/手元编辑/TODO/已编辑手元" \
        --out tools/sample_frames --head-ratio 0.25 --tail-ratio 0.25 \
        --head-fps 2 --tail-fps 4 --scale 0.75
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm"}


def ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    for name in ("ffmpeg", "ffmpeg.exe"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("未找到 ffmpeg。")


def _no_window_kwargs():
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}
    return {}


def probe_duration(ffmpeg_exe: str, video: Path) -> float | None:
    proc = subprocess.run([ffmpeg_exe, "-i", str(video)], capture_output=True,
                          text=True, **_no_window_kwargs())
    for line in proc.stderr.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            hms = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = hms.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return None


def run_segment(ffmpeg_exe: str, video: Path, out_dir: Path, prefix: str,
                start: float, dur: float, fps: float, scale: float) -> list[Path]:
    vf = []
    if scale and 0 < scale < 1:
        vf.append(f"scale=iw*{scale}:ih*{scale}")
    vf.append(f"fps={fps}")
    vf_str = ",".join(vf)
    pattern = out_dir / f"{prefix}_%06d.jpg"
    cmd = [ffmpeg_exe, "-v", "error", "-ss", str(start), "-t", str(dur),
           "-i", str(video), "-vf", vf_str, "-q:v", "3", "-y", str(pattern)]
    subprocess.run(cmd, check=True, **_no_window_kwargs())
    return sorted(out_dir.glob(f"{prefix}_*.jpg"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", help="视频文件或目录（只读）")
    ap.add_argument("--out", default="tools/sample_frames")
    ap.add_argument("--head-ratio", type=float, default=0.25)
    ap.add_argument("--tail-ratio", type=float, default=0.25)
    ap.add_argument("--head-fps", type=float, default=2.0)
    ap.add_argument("--tail-fps", type=float, default=4.0)
    ap.add_argument("--scale", type=float, default=0.75)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    src = Path(args.source)
    videos = sorted([src]) if src.is_file() else sorted(
        p for p in src.rglob("*") if p.suffix.lower() in VIDEO_SUFFIXES)
    videos = [v for v in videos if v.is_file()]
    if args.limit:
        videos = videos[:args.limit]
    if not videos:
        raise SystemExit("未找到视频。")

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = ffmpeg()

    for idx, video in enumerate(videos, 1):
        # 文件名可能带尾随空格/点，Windows 文件系统会 trim，需先清理避免路径不匹配。
        safe_stem = video.stem.strip().rstrip('.')
        sub = out_root / safe_stem
        if sub.is_dir() and any(sub.glob("head_*.jpg")) and any(sub.glob("tail_*.jpg")):
            print(f"[{idx}/{len(videos)}] 跳过（已抽帧） {video.name}")
            continue
        sub.mkdir(parents=True, exist_ok=True)
        duration = probe_duration(ffmpeg_exe, video)
        if not duration:
            print(f"[{idx}/{len(videos)}] ⚠ 跳过（无时长） {video.name}")
            continue
        head_dur = duration * args.head_ratio
        tail_dur = duration * args.tail_ratio
        tail_start = max(0.0, duration - tail_dur)

        try:
            head = run_segment(ffmpeg_exe, video, sub, "head", 0.0, head_dur,
                               args.head_fps, args.scale)
            tail = run_segment(ffmpeg_exe, video, sub, "tail", tail_start, tail_dur,
                               args.tail_fps, args.scale)
        except subprocess.CalledProcessError as exc:
            print(f"[{idx}/{len(videos)}] ⚠ 抽帧失败 {video.name}: {exc}")
            continue
        (sub / "duration.txt").write_text(f"{duration}\n", encoding="utf-8")
        print(f"[{idx}/{len(videos)}] {video.name}  头{len(head)} 尾{len(tail)}"
              f"  (时长 {duration:.1f}s)")

    print(f"\n完成，输出目录：{out_root}")


if __name__ == "__main__":
    main()
