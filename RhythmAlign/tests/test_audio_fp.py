"""R8 · audio_fp 单元测试：同曲（加噪声）匹配显著高于异曲。"""
import numpy as np
import pytest

from recognition import audio_fp


def _tone_seq(notes, sr=16000, note_dur=0.3):
    """按频率序列合成音频（含 2/3 次谐波：纯正弦只有单峰，top2/3 峰会来自
    浮点噪声导致哈希不稳定；真实乐器频谱多峰，此处谐波模拟之）。"""
    n = int(sr * note_dur * len(notes))
    audio = np.zeros(n, dtype=np.float32)
    for i, freq in enumerate(notes):
        t = np.arange(int(sr * note_dur)) / sr
        seg = (np.sin(2 * np.pi * freq * t)
               + 0.5 * np.sin(2 * np.pi * 2 * freq * t)
               + 0.25 * np.sin(2 * np.pi * 3 * freq * t)).astype(np.float32) * 0.4
        start = i * int(sr * note_dur)
        audio[start:start + len(seg)] = seg
    return audio


def test_fingerprint_same_melody_scores_higher_than_different():
    rng = np.random.default_rng(0)
    melody = [440, 554, 659, 880, 659, 554, 440, 554, 659, 880]
    other = [300, 400, 500, 600, 500, 400, 300, 400, 500, 600]
    a = _tone_seq(melody)
    b = _tone_seq(melody) + rng.normal(0, 0.02, a.shape).astype(np.float32)  # 同曲+噪声
    c = _tone_seq(other)

    qh, qt = audio_fp.fingerprint(a)
    bh, bt = audio_fp.fingerprint(b)
    ch, ct = audio_fp.fingerprint(c)

    same = audio_fp.match_score(qh, qt, bh, bt)
    diff = audio_fp.match_score(qh, qt, ch, ct)
    assert same > 0
    assert same > diff * 2, (same, diff)


def test_fingerprint_hash_arrays_sorted():
    a = _tone_seq([440, 554, 659])
    h, t = audio_fp.fingerprint(a)
    assert np.all(np.diff(h) >= 0)          # hash 升序
    assert h.dtype == np.int32


def test_search_cache_ranks_correct_track(tmp_path):
    import scipy.io.wavfile as wavfile
    refs = {
        'A': _tone_seq([440, 554, 659, 880, 659, 554, 440, 554]),
        'B': _tone_seq([300, 400, 500, 600, 500, 400, 300, 400]),
        'C': _tone_seq([700, 800, 900, 1000, 900, 800, 700, 800]),
    }
    paths = []
    for k, audio in refs.items():
        p = tmp_path / f'{k}.wav'
        wavfile.write(p, 16000, (audio * 32767).astype(np.int16))
        paths.append(str(p))
    cache = tmp_path / 'cache'
    audio_fp.build_cache(paths, cache)
    query = refs['A'] + np.random.default_rng(1).normal(0, 0.02, len(refs['A'])).astype(np.float32)
    results = audio_fp.search_cache(query, cache, paths)
    assert results and results[0][0].endswith('A.wav')
    assert results[0][1] >= results[-1][1]
