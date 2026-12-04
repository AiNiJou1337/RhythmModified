"""R0 · 从分段抽帧目录挑选标注候选帧，生成 labels.jsonl 骨架。

帧命名约定（tools/sample_frames.py 产出）：
- head_XXXXXX.jpg：选曲段候选（scene=select），时间 = 帧号 / head_fps
- tail_XXXXXX.jpg：结算段候选（scene=result），时间 = 时长 - (总尾帧数-帧号) / tail_fps

挑选策略（纯位置启发，不做识别）：
- select：头部帧前 40% 内均匀取 3 帧（曲目卡片画面偏前）
- result：尾部帧均匀取 3 帧 + 末 2 帧（达成率稳定终值在最后）

输出：recognition/fixtures/labels.jsonl，候选帧复制到 recognition/fixtures/frames/<video>/。
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

HEAD_FPS = 2.0
TAIL_FPS = 4.0
N_SELECT = 3
N_RESULT = 5


def spread(frames: list[Path], lo: float, hi: float, count: int) -> list[Path]:
    if not frames:
        return []
    n = len(frames)
    start = int(n * lo)
    end = max(int(n * hi) - 1, start)
    if end <= start or count <= 0:
        return frames[start:end + 1][:count]
    step = max(1, (end - start) // (count - 1))
    picked = frames[start:end + 1:step][:count]
    if count > 1 and picked[-1] != frames[end]:
        picked[-1] = frames[end]
    return picked


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sample_dir", help="sample_frames 输出目录（各视频子目录）")
    ap.add_argument("--fixtures", default="recognition/fixtures")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的 labels.jsonl")
    args = ap.parse_args()

    sample_root = Path(args.sample_dir)
    fixtures = Path(args.fixtures)
    frames_out = fixtures / "frames"
    frames_out.mkdir(parents=True, exist_ok=True)

    out_file = fixtures / "labels.jsonl"
    if out_file.exists() and not args.force:
        raise SystemExit(f"{out_file} 已存在，确认覆盖请加 --force")

    entries = []
    for d in sorted(p for p in sample_root.iterdir() if p.is_dir()):
        heads = sorted(d.glob("head_*.jpg"))
        tails = sorted(d.glob("tail_*.jpg"))
        if not heads and not tails:
            print(f"⚠ 无帧，跳过 {d.name}")
            continue
        duration = None
        dur_file = d / "duration.txt"
        if dur_file.exists():
            try:
                duration = float(dur_file.read_text(encoding="utf-8").strip())
            except ValueError:
                pass
        stem = d.name
        out_dir = frames_out / stem
        out_dir.mkdir(parents=True, exist_ok=True)

        selected = []  # (scene, src, time_s)
        tail_start = (duration - len(tails) / TAIL_FPS) if duration and tails else 0.0
        for f in spread(heads, 0.0, 0.4, N_SELECT):
            idx = int(f.stem.split("_")[1])
            selected.append(("select", f, idx / HEAD_FPS))
        # 结算段：均匀 3 帧看过程 + 末 2 帧取稳定终值
        for f in spread(tails, 0.2, 0.85, N_RESULT - 2):
            idx = int(f.stem.split("_")[1])
            selected.append(("result", f, tail_start + idx / TAIL_FPS))
        for f in tails[-2:]:
            idx = int(f.stem.split("_")[1])
            selected.append(("result", f, tail_start + idx / TAIL_FPS))

        n_s = n_r = 0
        for scene, src, when in selected:
            target = out_dir / f"{scene}_{src.name}"
            if not target.exists():
                shutil.copy2(src, target)
            entries.append({
                "video": stem,
                "video_file": f"{stem}.mp4",
                "scene": scene,           # select=选曲 / result=结算，人工可改
                "frame": target.name,
                "frame_path": str(target),
                "approx_time_s": round(when, 1),
                "duration_s": duration,
                # ---- 人工标注字段（待填） ----
                "title": "",
                "difficulty": "",         # std / dx / utage
                "level": "",              # 如 14
                "achievement": "",        # 如 100.0573
                "rank": "",               # S / SS / SSS / SSS+ / 空
                "clear_badge": "",        # FC / FC+ / AP / AP+ / 空
                "dx_score": "",           # 如 16118/24000
                "notes": "",
            })
            if scene == "select":
                n_s += 1
            else:
                n_r += 1
        print(f"{stem}: select {n_s} + result {n_r}")

    with out_file.open("w", encoding="utf-8") as fh:
        for e in entries:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    n_select = sum(1 for e in entries if e["scene"] == "select")
    n_result = sum(1 for e in entries if e["scene"] == "result")
    print(f"\n骨架完成：{out_file}")
    print(f"select {n_select} 条 / result {n_result} 条，共 {len(entries)} 条待标注")


if __name__ == "__main__":
    main()
