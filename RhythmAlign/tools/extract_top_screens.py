"""R1 · 对 sample_frames 输出跑稳定终值提取，产出上屏裁图集。

对每个视频：
- result：逐帧裁上屏条带 → 相邻条带 diff → 找最后连续静止段 → 取该段末帧为终值帧；
- select：取首帧上屏条带（曲名/等级/难度）。
输出到 recognition/fixtures/top_screens/，供 R3/R4 OCR 与抽验。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recognition import video  # noqa: E402

OUT = "recognition/fixtures/top_screens"


def final_frame(tail_paths: list[Path], threshold: float = 3.0,
                min_run: int = 4) -> Path | None:
    """返回达成率终值所在的帧路径（最后静止段末帧），流式不累积内存。"""
    if not tail_paths:
        return None
    if len(tail_paths) < min_run:
        return tail_paths[-1]
    prev = video.top_screen_crop(video.load_image(tail_paths[0]))
    run_start = 0
    last_good = None
    for i in range(1, len(tail_paths)):
        cur = video.top_screen_crop(video.load_image(tail_paths[i]))
        if video.frame_diff(prev, cur) > threshold:
            run_start = i
        if i - run_start + 1 >= min_run:
            last_good = i
        prev = cur
    return tail_paths[last_good] if last_good is not None else tail_paths[-1]


def save(path: Path, frame: np.ndarray, scale: int = 2) -> None:
    h, w = frame.shape[:2]
    resized = cv2.resize(frame, (w * scale, h * scale), interpolation=cv2.INTER_CUBIC)
    ok, buf = cv2.imencode(".jpg", resized, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if ok:
        path.write_bytes(buf.tobytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sample_dir")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    root = Path(args.sample_dir)
    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)

    dirs = sorted(d for d in root.iterdir() if d.is_dir())
    if args.limit:
        dirs = dirs[:args.limit]

    for d in dirs:
        heads = sorted(d.glob("head_*.jpg"))
        tails = sorted(d.glob("tail_*.jpg"))
        if not heads and not tails:
            continue
        stem = d.name
        if heads:
            save(out_root / f"{stem}__select.jpg", video.top_screen_crop(video.load_image(heads[0])))
        final = final_frame(tails)
        if final:
            save(out_root / f"{stem}__final.jpg", video.top_screen_crop(video.load_image(final)))
        print(f"{stem}  select={bool(heads)}  final={'有' if final else '无'}")
    print(f"\n输出：{out_root}")


if __name__ == "__main__":
    main()
