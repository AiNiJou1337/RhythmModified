from pathlib import Path
import pytest
import auto_sync


def test_export_rejects_input_as_output_before_ffmpeg(tmp_path, monkeypatch):
    video=tmp_path/'input.mp4';video.write_bytes(b'original')
    monkeypatch.setattr(auto_sync.imageio_ffmpeg,'get_ffmpeg_exe',lambda:pytest.fail('FFmpeg must not start'))
    with pytest.raises(ValueError):
        auto_sync.mix_and_export(str(video),'music.wav',0,str(video),overwrite_output=False)
    assert video.read_bytes()==b'original'


def test_race_does_not_replace_other_export(tmp_path,monkeypatch):
    destination=tmp_path/'result.mp4'
    monkeypatch.setattr(auto_sync.imageio_ffmpeg,'get_ffmpeg_exe',lambda:'ffmpeg')
    monkeypatch.setattr(auto_sync,'get_video_duration',lambda *_:1.0)
    monkeypatch.setattr(auto_sync,'_has_audio_stream',lambda *_:False)
    class Writer:
        def __init__(self,cmd,**kwargs):
            Path(cmd[-1]).write_bytes(b'our media')
            destination.write_bytes(b'other task')
            self.stdout=iter([])
            self.returncode=0
        def wait(self):return 0
    monkeypatch.setattr(auto_sync.subprocess,'Popen',Writer)
    with pytest.raises(FileExistsError):
        auto_sync.mix_and_export('video.mp4','music.wav',0,str(destination),overwrite_output=False)
    assert destination.read_bytes()==b'other task'
    assert list(tmp_path.iterdir())==[destination]
