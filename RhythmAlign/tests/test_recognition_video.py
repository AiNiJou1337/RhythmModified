"""R1 · recognition.video 单元测试：条带裁切与稳定帧检测（合成图，不入真实帧）。"""
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from recognition import video


def make_frame(text_bars: int, size=(100, 240)) -> np.ndarray:
    """合成竖帧：顶部条带内画 text_bars 个数字条，其余纯色。"""
    im = np.full((size[1], size[0], 3), 40, np.uint8)
    for i in range(text_bars):
        x = 6 + i * 30
        im[10:40, x:x + 22] = (255, 255, 255)
    return im


def test_top_screen_crop_takes_top_band():
    frame = make_frame(3)
    crop = video.top_screen_crop(frame)
    assert crop.shape[0] == int(240 * video.TOP_RATIO)
    assert crop.shape[1] == 100
    assert crop[:30, 6:28].mean() > 150  # 数字条（20行白）+ 背景（10行）混合
    # 条带外内容不进入：ratio 压到数字条之上（仅背景）
    thin = video.top_screen_crop(frame, ratio=0.02)
    assert thin.shape[0] == int(240 * 0.02)
    assert thin.mean() < 60


def test_load_image_supports_unicode_path(tmp_path):
    p = tmp_path / "曲名_テスト.png"
    frame = make_frame(1)
    ok, buf = cv2.imencode(".png", frame)
    assert ok
    p.write_bytes(buf.tobytes())
    loaded = video.load_image(p)
    assert loaded.shape == frame.shape
    assert np.abs(loaded.astype(int) - frame.astype(int)).max() <= 2


def test_find_stable_tail_prefers_last_unchanged_run():
    frames = [make_frame(1), make_frame(1), make_frame(2), make_frame(2),
              make_frame(2), make_frame(3)]
    got = video.find_stable_tail(frames, threshold=2.0, min_run=3)
    assert got is not None
    start, end = got
    assert (start, end) == (2, 5)


def test_find_stable_tail_returns_none_when_always_changing():
    frames = [make_frame(i + 1) for i in range(4)]
    assert video.find_stable_tail(frames, threshold=2.0, min_run=3) is None


def test_find_stable_tail_short_sequence():
    frames = [make_frame(1), make_frame(1)]
    assert video.find_stable_tail(frames, threshold=2.0, min_run=3) is None
    got = video.find_stable_tail(frames, threshold=2.0, min_run=2)
    assert got is not None
