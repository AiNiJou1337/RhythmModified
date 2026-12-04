"""R3 · 端到端识别原型：游玩帧曲名 OCR → catalog 检索 → 候选 + 达成率汇总。

帧源（B类）：
- 曲名：head 段中部帧 + tail 段前部帧（游玩中，上屏含曲名文字）
- 达成率：复用 ocr_draft_v2.json

检索策略：上屏 OCR 文本片段逐一经 catalog.search 打分，取最佳命中为候选；
噪声（玩家名/Ver/难度词/纯数字）因无法命中曲库自然被过滤。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalog import CatalogService  # noqa: E402
from recognition import ocr, video  # noqa: E402

NOISE_RE = re.compile(
    r"^(?:ver[\.\s]?c?n?|master|expert|advanced|basic|remaster|"
    r"(?:master|expert|advanced|remaster)?\s*大师|标准|等级|"
    r"dx|std|曲目|b-monitor|sub-monitor|double|triple|"
    r"最大同步|最大月步|晨大月步|量大月步|可用点数|达成[率事寒]?|"
    r"[\d\.\s\+%\-/:,ms]+|ainijou?[g@!]*)$",
    re.IGNORECASE,
)


def _norm(s: str) -> str:
    return "".join(s.lower().split())


def match_score(frag: str, title: str) -> int:
    """0=归一化相等 1=互含 2=模糊（search 内部匹配）。"""
    nf, nt = _norm(frag), _norm(title)
    if nf == nt:
        return 0
    if nf and nt and (nf in nt or nt in nf):
        return 1
    return 2


def name_frames(heads: list[Path], tails: list[Path]) -> list[Path]:
    """游玩中的代表帧：head 中部 2 帧 + tail 前/中 3 帧（曲名游玩中常驻上屏）。"""
    picks = []
    if len(heads) >= 4:
        picks += [heads[len(heads) // 3], heads[2 * len(heads) // 3]]
    if len(tails) >= 8:
        picks += [tails[len(tails) // 8], tails[len(tails) // 4], tails[len(tails) // 2]]
    return picks


def ocr_texts(paths: list[Path], engine=None) -> list[str]:
    texts = []
    for p in paths:
        band = video.top_screen_crop(video.load_image(p))
        texts.extend(t for t, c, b in ocr.read_texts(band, engine=engine))
    # 去噪 + 去重保序
    seen, kept = set(), []
    for t in texts:
        t = t.strip()
        if len(t) < 2 or NOISE_RE.match(t) or t in seen:
            continue
        seen.add(t)
        kept.append(t)
    return kept


def best_candidate(fragments: list[str], catalog) -> tuple[str, list]:
    """每个片段检索 catalog，按匹配质量（精确>互含>模糊）选最佳。"""
    scored = []
    for frag in fragments:
        try:
            hits = catalog.search(frag, limit=1)
        except Exception:
            continue
        if hits:
            scored.append((match_score(frag, hits[0].title), frag, hits[0].title))
    scored.sort(key=lambda x: (x[0], x[1]))
    details = [(frag, title) for _, frag, title in scored[:6]]
    return (scored[0][2] if scored else ""), details


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sample_dir")
    ap.add_argument("--draft", default="recognition/fixtures/ocr_draft_v2.json")
    ap.add_argument("--labels", default="recognition/fixtures/labels.jsonl")
    ap.add_argument("--out", default="recognition/fixtures/e2e_report.json")
    ap.add_argument("--jp-model", default="",
                    help="日文识别模型 onnx 路径（提供则用它替代内置中英模型）")
    args = ap.parse_args()

    engine = ocr.make_engine(args.jp_model) if args.jp_model else None

    catalog = CatalogService("data")
    draft = json.loads(Path(args.draft).read_text(encoding="utf-8"))
    truth = {}
    for line in Path(args.labels).read_text(encoding="utf-8").splitlines():
        if line.strip():
            e = json.loads(line)
            truth.setdefault(e["video"], e.get("title") or e.get("filename_title", ""))

    root = Path(args.sample_dir)
    report = {}
    hits1 = hits3 = total = 0
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        heads = sorted(d.glob("head_*.jpg"))
        tails = sorted(d.glob("tail_*.jpg"))
        if not heads and not tails:
            continue
        fragments = ocr_texts(name_frames(heads, tails), engine=engine)
        best, details = best_candidate(fragments, catalog)
        ach = draft.get(d.name, {}).get("achievement")
        expected = truth.get(d.name, "")
        report[d.name] = {
            "fragments": fragments[:12],
            "best": best,
            "details": details,
            "achievement": ach,
            "expected": expected,
        }
        total += 1
        # 用 expected（含俗称）粗评：忽略大小写与空格后包含或被包含即算命中提示
        def norm(s):
            return "".join(s.lower().split())
        if best:
            nb, ne = norm(best), norm(expected or " ")
            if nb and (nb in ne or ne in nb):
                hits1 += 1
        print(f"{d.name[:36]:38} best={best[:24]!r:26} ach={ach}  期望={expected[:20]!r}")

    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n粗评命中（含俗称字符串匹配）{hits1}/{total}，报告 {args.out}")


if __name__ == "__main__":
    main()
