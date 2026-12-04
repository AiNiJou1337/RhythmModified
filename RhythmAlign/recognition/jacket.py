"""R2 · 曲绘感知哈希（pHash）索引与匹配。

用于把视频头部曲目卡片的曲绘与本地曲库封面（jacket）匹配，得到 SongCandidate。
DCT pHash 对色偏/压缩/轻微几何变化鲁棒；匹配只按汉明距离排序，不宣称概率。
索引为独立 JSON 缓存（data_dir/recognition/jacket_hashes.json），不动 domain_models/DB，
DB 升版（jacket_phash 列）留到 R5 统一处理。
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

HASH_SIZE = 8  # 64-bit
LOW_FREQ = 32  # DCT 输入缩放尺寸


def phash(image: np.ndarray, hash_size: int = HASH_SIZE) -> int:
    """DCT 感知哈希 → 64-bit 整数。输入 BGR ndarray。"""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (LOW_FREQ, LOW_FREQ), interpolation=cv2.INTER_AREA)
    dct = cv2.dct(np.float32(resized))
    low = dct[:hash_size, :hash_size]
    median = float(np.median(low))
    bits = (low > median).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bool(bit))
    return value


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def build_index(jacket_paths: list[str | Path]) -> dict[str, int]:
    """批量计算封面哈希。返回 {绝对路径: phash}。"""
    from recognition.video import load_image
    index: dict[str, int] = {}
    for p in jacket_paths:
        try:
            img = load_image(p)
            index[str(p)] = phash(img)
        except Exception:
            continue  # 单张封面失败不阻塞整体索引
    return index


def match(query_image: np.ndarray, index: dict[str, int],
          top_k: int = 3) -> list[tuple[str, int]]:
    """按汉明距离返回 top-k 候选 [(path, distance)]，升序。"""
    qh = phash(query_image)
    scored = [(path, hamming(qh, h)) for path, h in index.items()]
    scored.sort(key=lambda x: (x[1], x[0]))
    return scored[:top_k]


def save_index(index: dict[str, int], path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")


def load_index(path: str | Path) -> dict[str, int]:
    p = Path(path)
    if not p.is_file():
        return {}
    return {k: int(v) for k, v in json.loads(p.read_text(encoding="utf-8")).items()}
