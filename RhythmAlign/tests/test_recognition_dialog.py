"""R5 · RecognitionDialog 候选选择 UI 测试（假结果，不跑真实识别）。"""
import pytest

from domain_models import LocalTrack, RecognitionResult, SongCandidate
from extended_ui import RecognitionDialog


def make_track(tid, title):
    return LocalTrack(
        id=tid, root_id="r1", relative_path=f"ver/{title}/track.mp3",
        title=title, artist="artist", version_folder="ver", variant="",
        audio_path=f"C:/lib/{title}/track.mp3", jacket_path="", available=True,
    )


def test_dialog_lists_candidates_and_accepts(qt_app):
    t1 = make_track("a", "SongA")
    t2 = make_track("b", "SongB")
    cand = SongCandidate("SongA", "artist", song_id="dxrating:a", tracks=(t1, t2), reason="")
    result = RecognitionResult(video_path="C:/v.mp4", title_guess="SongA",
                               candidates=(cand,), achievement="100.9000",
                               track="2/4", confidence=0.8)
    dialog = RecognitionDialog(result)
    try:
        assert dialog.combo.count() == 2
        assert "SongA" in dialog.combo.itemText(0)
        assert dialog.ach_label.text().endswith("100.9000")
        assert dialog.track_label.text().endswith("2/4")
        dialog.combo.setCurrentIndex(1)
        dialog.accept_selection()
        assert dialog.selection is t2
    finally:
        dialog.close()


def test_dialog_without_candidates_disables_use(qt_app):
    result = RecognitionResult(video_path="C:/v.mp4", title_guess="X",
                               candidates=(), achievement="", track="")
    dialog = RecognitionDialog(result)
    try:
        assert not dialog.btn_ok.isEnabled()
        assert dialog.combo.count() == 1
    finally:
        dialog.close()
