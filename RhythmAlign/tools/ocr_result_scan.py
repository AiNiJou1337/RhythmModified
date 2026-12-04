"""R4 v2 · tail 段采样扫描达成率（v2.1：纯采样，无精扫）。

v1 教训：末静止帧多为详情表/待机，达成率大字在更早摘要阶段。
v2.1：stride 采样 OCR 上屏条带 → 取命中值最大值（游玩达成率递增语义），
值域校验 70~101 防 OCR 误读。DX 分数与曲目序号顺带记录。

输出 ocr_draft_v2.json：{video: {achievement, track, hits:[(idx,val)]}}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recognition import ocr, video  # noqa: E402

STRIDE = 4  # 采样步长（帧），tail 段 4fps → 约 1 秒一采样


def scan_video(tail_paths: list[Path]) -> dict:
    hits = []  # (frame_index, achievement_value)
    track = None
    for idx in range(0, len(tail_paths), STRIDE):
        band = video.top_screen_crop(video.load_image(tail_paths[idx]))
        r = ocr.parse_top_screen(ocr.read_texts(band))
        if r["achievement"]:
            try:
                val = float(r["achievement"])
            except ValueError:
                continue
            if 70.0 <= val <= 101.0:
                hits.append((idx, r["achievement"]))
        if r["track"] and not track:
            track = r["track"]
    if not hits:
        return {"achievement": None, "track": track, "hits": []}
    final = max(hits, key=lambda x: float(x[1]))[1]
    return {"achievement": final, "track": track, "hits": hits}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sample_dir")
    ap.add_argument("--out", default="recognition/fixtures/ocr_draft_v2.json")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    root = Path(args.sample_dir)
    dirs = sorted(d for d in root.iterdir() if d.is_dir())
    if args.limit:
        dirs = dirs[:args.limit]

    out = {}
    for i, d in enumerate(dirs, 1):
        tails = sorted(d.glob("tail_*.jpg"))
        if not tails:
            continue
        res = scan_video(tails)
        out[d.name] = res
        print(f"[{i}/{len(dirs)}] {d.name[:38]:40} {res['achievement']}  hits={len(res['hits'])}")

    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    n_hit = sum(1 for v in out.values() if v["achievement"])
    print(f"\n命中 {n_hit}/{len(out)}，输出 {args.out}")


if __name__ == "__main__":
    main()
