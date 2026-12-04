"""R5 · recognition.engine / provider 单元测试（合成视频 + 假 catalog）。"""
import subprocess
import sys

import pytest

cv2 = pytest.importorskip("cv2")

from recognition import engine, provider


class FakeCatalog:
    def __init__(self):
        self.songs = []

    def search(self, query, limit=50):
        return []


@pytest.fixture(scope="module")
def synthetic_video(tmp_path_factory):
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    video = tmp_path_factory.mktemp("vid") / "sample.mp4"
    subprocess.run([ff, "-v", "error", "-f", "lavfi",
                    "-i", "color=c=black:s=320x568:r=10:d=5", "-pix_fmt", "yuv420p",
                    "-y", str(video)], check=True)
    return str(video)


def test_engine_recognize_returns_structure(synthetic_video):
    r = engine.recognize(synthetic_video, FakeCatalog())
    assert r["video_path"] == synthetic_video
    assert set(r) >= {"title_guess", "achievement", "track", "fragments", "details"}
    # 纯色黑视频无文字：不应抛错，曲名与达成率为空
    assert r["title_guess"] == ""
    assert r["achievement"] == ""


def test_engine_missing_file_returns_empty():
    r = engine.recognize("/nonexistent/no.mp4", FakeCatalog())
    assert r["title_guess"] == "" and r["achievement"] == ""


def test_provider_returns_recognition_result(synthetic_video):
    svc = provider.RecognitionService(repository=None, catalog=FakeCatalog())
    result = svc.recognize(synthetic_video)
    assert result.video_path == synthetic_video
    assert result.title_guess == "" and result.candidates == ()
    assert result.confidence == 0.0
