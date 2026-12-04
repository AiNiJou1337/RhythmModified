"""R8 · 音频指纹匹配：视频音频 vs 曲库音源（简化 Landmark 峰值哈希，numpy 数组化）。

用途：曲名 OCR 对斜拍小字/艺术字不可靠，音频指纹从视频声道匹配曲库原曲，
作为曲名识别的决定性来源。

算法：
1. 音频 → mono 16000Hz PCM（ffmpeg 提取，30s 片段）
2. STFT（nperseg=1024, hop=512）→ 有效频段内每帧 top-K 峰
3. 峰对 (f1, f2, dt) 编码 int32 哈希，配 (hash, ti) 数组
4. 匹配：np.intersect1d 求共同哈希，Δt 直方图峰值即得分
   （哈希不含绝对时间，靠 Δt 一致性对齐——容忍视频/音源时间偏移）
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import signal

SR = 16000
NPERSEG = 1024
HOP = 512
TOP_K = 3          # 每帧取前 K 峰
MAX_PAIR_DT = 8    # 峰对最大帧间隔
FMIN_BIN = 20      # 峰值频率下限（~312Hz）：排除低频哼声/DC 退化指纹
FMAX_BIN = 400     # 峰值频率上限（~6.2kHz）：超出部分对匹配贡献低
MIN_UNIQUE_PER_SEC = 100  # 每秒至少的唯一 hash 数（自适应阈值，防短音频误判）


def _no_window_kwargs():
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}
    return {}


def load_audio(path: str | Path, seconds: float = 30.0, start: float = 0.0) -> np.ndarray:
    """ffmpeg 提取 [start, start+seconds] mono 16kHz PCM，返回 float32 [-1,1]。

    输出到临时文件而非 stdout 管道——长循环（2000+ 次）下 Windows 管道
    存在偶发读不到数据的现象，落盘解码稳定。30s 约 1s（60s 异常慢 ~32s）。
    """
    import imageio_ffmpeg
    import tempfile
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    args = [ff, "-v", "error", "-y"]
    if start > 0:
        args += ["-ss", str(start)]
    args += ["-i", str(path), "-t", str(seconds),
             "-ac", "1", "-ar", str(SR), "-f", "f32le"]
    fd, tmp = tempfile.mkstemp(suffix=".raw")
    try:
        args.append(tmp)
        subprocess.run(args, check=True, **_no_window_kwargs())
        with open(tmp, "rb") as fh:
            data = fh.read()
    finally:
        try:
            import os
            os.close(fd)
            os.unlink(tmp)
        except OSError:
            pass
    if not data:
        raise ValueError(f"音频解码失败：{path}")
    return np.frombuffer(data, dtype=np.float32).copy()


def fingerprint(audio: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """峰值哈希。返回 (hashes int32, tis int32)，均按 hash 升序。

    哈希编码：((f1 * 512) + f2) * 16 + dt。
    """
    _, _, Z = signal.stft(audio, fs=SR, nperseg=NPERSEG, noverlap=HOP,
                          boundary=None, padded=False)
    S = np.abs(Z)
    # 只在有效频段内找峰（排除低频哼声/DC 与高频无信息区）
    band = S[FMIN_BIN:FMAX_BIN, :]
    top_idx = np.argsort(band, axis=0)[-TOP_K:, :] + FMIN_BIN
    frames = top_idx.shape[1]
    h_parts, t_parts = [], []
    ti_all = np.arange(frames - 1, dtype=np.int32)
    for ki in range(TOP_K):
        for kj in range(TOP_K):
            for dt in range(1, MAX_PAIR_DT + 1):
                f1s = top_idx[ki, :frames - dt].astype(np.int64)
                f2s = top_idx[kj, dt:].astype(np.int64)
                h = ((f1s * 512 + f2s) * 16 + dt).astype(np.int32)
                h_parts.append(h)
                t_parts.append(ti_all[:frames - dt])
    hashes = np.concatenate(h_parts)
    tis = np.concatenate(t_parts)
    order = np.lexsort((tis, hashes))
    hashes, tis = hashes[order], tis[order]
    uniq = np.ones(len(hashes), dtype=bool)
    uniq[1:] = (hashes[1:] != hashes[:-1]) | (tis[1:] != tis[:-1])
    return hashes[uniq], tis[uniq]


def match_score(qh: np.ndarray, qt: np.ndarray,
                rh: np.ndarray, rt: np.ndarray) -> int:
    """Δt 一致性得分：共同哈希的 (ti_q - ti_r) 直方图峰值。

    注意：qh/rh 为排序但**非唯一**数组（同 hash 多个 ti），求交集前需去重。
    """
    from collections import Counter
    common = np.intersect1d(np.unique(qh), np.unique(rh), assume_unique=True)
    if len(common) == 0:
        return 0
    qs = np.searchsorted(qh, common)
    qe = np.searchsorted(qh, common, side='right')
    rs = np.searchsorted(rh, common)
    re = np.searchsorted(rh, common, side='right')
    c = Counter()
    for k in range(len(common)):
        qv = qt[qs[k]:qe[k]]
        rv = rt[rs[k]:re[k]]
        if len(qv) == 0 or len(rv) == 0:
            continue
        d = (qv[:, None] - rv[None, :]).ravel()
        c.update(d.tolist())
    return max(c.values()) if c else 0


# ================= 曲库索引（合并紧凑缓存 + 向量化匹配） =================

def build_cache(track_paths: list[str], cache_dir: str | Path,
                progress=None) -> list[str]:
    """全曲库指纹合并为单个紧凑缓存 arrays.pkl，返回成功路径列表。

    防御：观察到偶发指纹退化（整曲唯一 hash 个位数，疑似系统压力下的
    解码异常），对唯一 hash < MIN_UNIQUE 的曲目自动重试一次，仍退化则
    置空指纹（该曲不参与匹配），避免污染索引。
    """
    import pickle
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    entries = []          # (hashes, tis) per track
    saved = []
    degraded = []
    total = len(track_paths)
    for i, p in enumerate(track_paths):
        h = t = None
        for attempt in (1, 2):
            try:
                audio = load_audio(p)
                h, t = fingerprint(audio)
                min_unique = max(50, int(len(audio) / SR * MIN_UNIQUE_PER_SEC))
                if len(np.unique(h)) >= min_unique:
                    break
                h = t = None   # 退化，重试
            except Exception:
                h = t = None
        if h is None or len(np.unique(h)) < max(50, int(len(audio) / SR * MIN_UNIQUE_PER_SEC)):
            entries.append((np.empty(0, np.int32), np.empty(0, np.int32)))
            saved.append("")
            degraded.append(p)
        else:
            entries.append((h.astype(np.int32), t.astype(np.int32)))
            saved.append(p)
        if progress:
            progress(int((i + 1) * 100 / total), f"音频指纹 {i + 1}/{total}")
    if degraded:
        log = cache_dir / "degraded.txt"
        log.write_text("\n".join(degraded), encoding="utf-8")
    # 合并为全局数组 + track 边界（CSR 风格）。fingerprint 每段已按 hash
    # 升序，无需全局排序（全局排序会打乱 indptr 的 track 边界，导致
    # search 取到混乱片段——历史上"指纹退化"的 root cause）。
    all_h = np.concatenate([e[0] for e in entries]) if entries else np.empty(0, np.int32)
    all_t = np.concatenate([e[1] for e in entries]) if entries else np.empty(0, np.int32)
    counts = np.array([len(e[0]) for e in entries], dtype=np.int64)
    indptr = np.zeros(len(entries) + 1, dtype=np.int64)
    indptr[1:] = np.cumsum(counts)
    with open(cache_dir / "arrays.pkl", "wb") as fh:
        pickle.dump({'hashes': all_h, 'tis': all_t, 'indptr': indptr}, fh, protocol=4)
    return saved


def search_cache(query_audio: np.ndarray, cache_dir: str | Path,
                 track_paths: list[str], top_k: int = 5) -> list[tuple[str, int]]:
    """查询音频 vs 紧凑缓存：逐 track Δt 一致性得分（向量化交集）。

    注：曾尝试倒排粗筛（hash->track 计数），但指纹哈希空间（~115 万桶）碰撞
    严重，粗筛计数被噪声淹没导致正确曲漏筛——必须全量逐 track 精算。
    返回 [(path, score)] 降序。
    """
    import pickle
    cache_dir = Path(cache_dir)
    qh, qt = fingerprint(query_audio)
    with open(cache_dir / "arrays.pkl", "rb") as fh:
        blob = pickle.load(fh)
    gh, gt, indptr = blob['hashes'], blob['tis'], blob['indptr']
    scores = []
    n = len(track_paths)
    for i in range(n):
        if not track_paths[i]:
            continue
        s, e = int(indptr[i]), int(indptr[i + 1])
        if e <= s:
            continue
        rh = gh[s:e]
        rt = gt[s:e]
        score = match_score(qh, qt, rh, rt)
        if score:
            scores.append((track_paths[i], score))
    scores.sort(key=lambda x: -x[1])
    return scores[:top_k]


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--ref", nargs="+", required=True, help="曲库音源路径列表")
    args = ap.parse_args()

    qh, qt = fingerprint(load_audio(args.video))
    print(f"查询指纹数：{len(qh)}")
    for ref in args.ref:
        rh, rt = fingerprint(load_audio(ref))
        print(f"{len(rh):6d} 指纹 | 命中 {match_score(qh, qt, rh, rt):5d} | {Path(ref).parent.name}")


if __name__ == "__main__":
    main()
