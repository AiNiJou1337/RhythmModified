"""R3/R4 · 上屏条带 OCR（v1：RapidOCR 离线模型 + 规则提取）。

上屏条带（top_screen_crop 输出）包含：曲绘缩略、曲名、难度/等级、
达成率大字（如 100.8861）、DX 分数（部分画面）、曲目序号（曲目 X/Y）。

本模块只做识别与规则抽取，不做文件遍历（那是 tools 的活）。
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import numpy as np

ACHIEVEMENT_RE = re.compile(r"(\d{2,3}\.\d{3,4})\s*%?")
TRACK_RE = re.compile(r"曲目\s*(\d+)\s*/\s*(\d+)")
# DX 分数：达成率右侧的整数（3~5 位，无小数点），需排除达成率自身与等级
SCORE_RE = re.compile(r"(?<![\d.])(\d{3,5})(?![\d.%])")


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def make_engine(rec_model_path: str):
    """构造指定识别模型的引擎（如日文 japan_PP-OCRv4_rec）。"""
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(Rec={"model_path": str(Path(rec_model_path).resolve())})


def read_texts(image: np.ndarray, engine=None) -> list[tuple[str, float, list[tuple[int, int]]]]:
    """OCR 一张图，返回 [(text, confidence, box), ...]。

    RapidOCR 返回 [box(4点), text, score(str)]，此处归一为 (text, float, box)。
    engine 缺省用内置中英模型；可传入 make_engine 构造的日文引擎。
    """
    eng = engine or _engine()
    result, _ = eng(image)
    if not result:
        return []
    out = []
    for box, text, score in result:
        try:
            conf = float(score)
        except (TypeError, ValueError):
            conf = 0.0
        out.append((str(text), conf, box))
    return out


def parse_top_screen(texts: list[tuple[str, float, list]]) -> dict:
    """从 OCR 文本里提取结构化字段（规则 v1，允许缺失）。"""
    joined = " ".join(t for t, _, _ in texts)
    out: dict = {"achievement": None, "dx_score": None,
                 "track": None, "difficulty": None, "level": None,
                 "raw": joined}
    m = ACHIEVEMENT_RE.search(joined)
    if m:
        out["achievement"] = m.group(1)
    m = TRACK_RE.search(joined)
    if m:
        out["track"] = f"{m.group(1)}/{m.group(2)}"
    # 难度词检测（等级数字紧邻、值域 1~15，跨框误读暂不提取 level，留 R4 精化）
    for key, pattern in (("master", r"MASTER"), ("expert", r"EXPERT"),
                         ("advanced", r"ADVANCED"), ("remaster", r"Re:MASTER"),
                         ("basic", r"BASIC")):
        if re.search(pattern, joined, re.IGNORECASE):
            out["difficulty"] = key
            break
    out["level"] = None  # v1 不提取等级：数字与 MASTER 可能跨框，易误取曲目序号
    # DX 分数：达成率之后出现的独立整数（跳过达成率本身与曲目序号）
    if out["achievement"]:
        after = joined[joined.index(out["achievement"]) + len(out["achievement"]):]
        m = SCORE_RE.search(after)
        if m:
            out["dx_score"] = m.group(1)
    return out


def read_top_screen(image_or_path) -> dict:
    """便捷入口：输入 BGR ndarray 或图片路径，输出 parse_top_screen 结果。"""
    from recognition.video import load_image
    if isinstance(image_or_path, (str, Path)):
        image_or_path = load_image(image_or_path)
    texts = read_texts(image_or_path)
    return parse_top_screen(texts)
