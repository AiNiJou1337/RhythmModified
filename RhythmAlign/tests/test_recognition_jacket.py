"""R2 · recognition.jacket 单元测试：pHash 距离、索引构建、匹配。"""
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from recognition import jacket


def _noise(rng, shape, sigma=2.0):
    return rng.normal(0, sigma, shape).astype(np.float32)


def test_phash_is_deterministic_and_distinguishes():
    rng = np.random.default_rng(0)
    a = cv2.resize(rng.integers(0, 255, (64, 64, 3), np.uint8), (256, 256))
    b = cv2.resize(rng.integers(0, 255, (64, 64, 3), np.uint8), (256, 256))
    assert jacket.phash(a) == jacket.phash(a)
    # 不同图哈希不应全等（概率上几乎必不同）
    assert jacket.phash(a) != jacket.phash(b)


def test_similar_images_closer_than_random():
    rng = np.random.default_rng(1)
    base = rng.integers(0, 255, (64, 64, 3), np.uint8)
    base = cv2.resize(base, (256, 256))
    # 轻微扰动 + 亮度偏移模拟压缩/色偏
    perturbed = np.clip(base.astype(np.float32) + _noise(rng, base.shape, 6), 0, 255).astype(np.uint8)
    bright = np.clip(base.astype(np.float32) + 20, 0, 255).astype(np.uint8)
    other = cv2.resize(rng.integers(0, 255, (64, 64, 3), np.uint8), (256, 256))

    d_pert = jacket.hamming(jacket.phash(base), jacket.phash(perturbed))
    d_bright = jacket.hamming(jacket.phash(base), jacket.phash(bright))
    d_other = jacket.hamming(jacket.phash(base), jacket.phash(other))
    assert d_pert < 20, d_pert
    assert d_bright < 20, d_bright
    assert d_other > d_pert and d_other > d_bright


def test_build_and_match_index(tmp_path):
    rng = np.random.default_rng(2)
    imgs = []
    for i in range(5):
        im = cv2.resize(rng.integers(0, 255, (48, 48, 3), np.uint8), (160, 160))
        imgs.append(im)
    paths = []
    for i, im in enumerate(imgs):
        p = tmp_path / f"cover_{i}.jpg"
        ok, buf = cv2.imencode(".jpg", im)
        assert ok
        p.write_bytes(buf.tobytes())
        paths.append(p)
    index = jacket.build_index(paths)
    assert len(index) == 5
    top = jacket.match(imgs[2], index, top_k=1)
    assert Path(top[0][0]).name == "cover_2.jpg"
    assert top[0][1] == 0


def test_save_load_index_roundtrip(tmp_path):
    index = {"/a/b/封.jpg": 123456789, "/a/c/面.jpg": 987654321}
    p = tmp_path / "index.json"
    jacket.save_index(index, p)
    assert jacket.load_index(p) == index
