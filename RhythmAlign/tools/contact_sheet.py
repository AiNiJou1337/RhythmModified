"""R0 · 为标注生成每视频一张 contact sheet（拼图）。

布局：
- 上排：select 帧整帧缩略（看曲目卡片：曲绘/难度/等级）
- 下排：result 帧的上屏裁图（顶部 15% 高度，含曲名/达成率/DX 分数）

输出：tools/sample_frames/sheets/<video>.jpg
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

TOP_RATIO = 0.15   # 上屏占整帧高度比例
CELL_W = 300       # select 缩略宽
TOP_W = 480        # 上屏裁图宽


def load(path: Path) -> Image.Image:
    return Image.open(path).convert("RGB")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sample_dir")
    ap.add_argument("--out", default="tools/sample_frames/sheets")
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
        # select 取前 3 帧（曲目卡片在开头），result 取均匀 3 帧 + 末 2 帧
        sel = heads[:3]
        n = len(tails)
        res = [tails[int(n * r)] for r in (0.3, 0.6, 0.85)] + tails[-2:]
        res = sorted(set(res))

        sel_thumbs = []
        for f in sel:
            im = load(f)
            h = int(im.size[1] * CELL_W / im.size[0])
            sel_thumbs.append(im.resize((CELL_W, h)))
        top_h = None
        top_thumbs = []
        for f in res:
            im = load(f)
            w, h = im.size
            crop = im.crop((0, 0, w, int(h * TOP_RATIO)))
            tw = TOP_W
            th = int(crop.size[1] * tw / crop.size[0])
            top_thumbs.append(crop.resize((tw, th)))
            top_h = th

        # FINAL：末 2 帧上屏裁图放大（读达成率终值/DX 分数用）
        final_thumbs = []
        FINAL_W = 1100
        for f in tails[-2:]:
            im = load(f)
            w, h = im.size
            crop = im.crop((0, 0, w, int(h * TOP_RATIO)))
            th = int(crop.size[1] * FINAL_W / crop.size[0])
            final_thumbs.append(crop.resize((FINAL_W, th)))

        pad = 6
        label_h = 18
        final_h = sum(t.size[1] for t in final_thumbs) + pad * (len(final_thumbs) - 1) if final_thumbs else 0
        sheet_w = max(CELL_W * len(sel_thumbs), TOP_W * len(top_thumbs), FINAL_W) + pad * 2
        sel_h = max((t.size[1] for t in sel_thumbs), default=0)
        sheet_h = pad * 4 + label_h * 3 + sel_h + (top_h or 0) + final_h
        canvas = Image.new("RGB", (sheet_w, sheet_h), (24, 24, 24))
        draw = ImageDraw.Draw(canvas)
        y = pad
        draw.text((pad, y), "SELECT (head)", fill=(180, 220, 255))
        y += label_h
        x = pad
        for t in sel_thumbs:
            canvas.paste(t, (x, y))
            x += CELL_W + pad
        y += sel_h + pad
        draw.text((pad, y), "RESULT top-screen (tail)", fill=(255, 220, 180))
        y += label_h
        x = pad
        for t in top_thumbs:
            canvas.paste(t, (x, y))
            x += TOP_W + pad
        y += (top_h or 0) + pad
        draw.text((pad, y), "FINAL (last 2 tail frames, top screen)", fill=(180, 255, 180))
        y += label_h
        for t in final_thumbs:
            canvas.paste(t, (pad, y))
            y += t.size[1] + pad
        out = out_root / f"{d.name}.jpg"
        canvas.save(out, quality=90)
        print(f"{out.name}  ({canvas.size[0]}x{canvas.size[1]})")


if __name__ == "__main__":
    main()
