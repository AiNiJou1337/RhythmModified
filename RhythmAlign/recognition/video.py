"""R1 · 视频帧加载与上屏裁切（v1，规则式定位）。

已核事实（见 docs/v1.6-识别歌曲-开发计划.md §2）：
- 手元视频为竖拍（如 810x1440），机台「上屏」（曲名/达成率/DX 分数条）
  位于画面顶部 ~22% 条带内，拍摄角度带来小幅透视/平移；
- 结算信息窗口在曲目结束后持续数秒，用稳定帧检测取终值；
- 中文路径下 cv2.imread 不可用，统一走 PIL 解码。

本模块不依赖 Qt，不访问网络。
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

TOP_RATIO = 0.22  # 上屏条带高度占整帧比例


def load_image(path: str | Path) -> np.ndarray:
    """读取图片为 BGR ndarray，兼容中文路径。"""
    with Image.open(path) as im:
        rgb = np.array(im.convert("RGB"))
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def top_screen_crop(frame: np.ndarray, ratio: float = TOP_RATIO) -> np.ndarray:
    """裁取帧顶部的上屏条带。"""
    h = frame.shape[0]
    return frame[: int(h * ratio)]


def frame_diff(prev: np.ndarray, cur: np.ndarray) -> float:
    """归一化平均绝对差（0~255），用于稳定帧判定。"""
    if prev.shape != cur.shape:
        return 255.0
    return float(np.mean(cv2.absdiff(prev, cur)))


def find_stable_tail(frames: list[np.ndarray], threshold: float = 2.0,
                     min_run: int = 3) -> tuple[int, int] | None:
    """在按时间排序的帧序列里找最后一个「连续 min_run 帧几乎不变」的窗口。

    返回 (起始索引, 结束索引]（半开区间语义：frames[start:end] 为稳定段），
    无稳定段时返回 None。用于达成率/DX 分数停止变化后的终值读取。
    """
    if len(frames) < min_run:
        return None
    run_start = 0
    for i in range(1, len(frames)):
        if frame_diff(frames[i - 1], frames[i]) > threshold:
            run_start = i
        if i - run_start + 1 >= min_run:
            return (run_start, i + 1)
    return None


def scan_video_frames(video_dir: str | Path) -> dict[str, list[Path]]:
    """读取 sample_frames 输出目录，按 scene 分组返回帧路径。"""
    d = Path(video_dir)
    return {
        "select": sorted(d.glob("head_*.jpg")),
        "result": sorted(d.glob("tail_*.jpg")),
    }
