"""Real media roundtrip through library selection, presets, alignment and export."""
import hashlib
from pathlib import Path
import subprocess
import wave
import numpy as np
import imageio_ffmpeg
from library import LibraryRepository, scan_library
from catalog import CatalogService
from music_selection import MusicSelectionService
from presets import ExportPreset, PresetStore
from export_naming import resolve_output, validate_destination
from alignment_engine_v2 import find_offset_v2, STATUS_ACCEPTED
from auto_sync import mix_and_export, _subprocess_no_window_kwargs
from experiments.low_snr_alignment.synthetic_eval import make_music, make_recording


def wav(path,samples):
    with wave.open(str(path),'wb') as stream:
        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(22050)
        stream.writeframes((np.clip(samples,-1,1)*32767).astype('<i2').tobytes())


def test_alias_to_playable_export_preserves_chart(tmp_path):
    root=tmp_path/'MaimaiChart'
    folder=root/'06. ORANGE PLUS'/'ウミユリ海底譚';folder.mkdir(parents=True)
    metadata=folder/'maidata.txt';metadata.write_text('&title=ウミユリ海底譚\n&artist=n-buna\n',encoding='utf-8')
    music=make_music(duration_s=45)
    audio=folder/'track.wav';wav(audio,music)
    recording=tmp_path/'recording.wav'
    wav(recording,make_recording(music,true_offset=5.0,music_gain=.5,noise_gain=.004,seed=41))
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
    video=tmp_path/'素材.mp4'
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','color=c=black:s=160x90:r=10:d=92','-i',str(recording),'-c:v','libx264','-preset','ultrafast','-c:a','aac','-shortest',str(video)],check=True,**_subprocess_no_window_kwargs())
    repo=LibraryRepository(tmp_path/'index.sqlite3');library=repo.add_root(root)
    assert not scan_library(repo,library.id).errors
    service=MusicSelectionService(repo,CatalogService(tmp_path/'catalog'))
    candidate=next(c for c in service.search('海底捞') if c.tracks)
    track=service.select(candidate.tracks[0].id)
    presets=PresetStore(tmp_path/'presets.json')
    preset=presets.save(ExportPreset(name='测试预设',output_dir=str(tmp_path),filename_template='{title}_{preset}'))
    output=resolve_output(video,preset,{'title':track.title})
    validate_destination(output,[video,track.audio_path])
    decision=find_offset_v2(str(video),track.audio_path)
    assert decision.status==STATUS_ACCEPTED,decision.reason_code
    assert abs(decision.offset-5.0)<=.2
    mix_and_export(str(video),track.audio_path,decision.offset,str(output),vol_original=preset.original_volume/100,vol_music=preset.music_volume/100,stream_copy=preset.stream_copy,overwrite_output=False)
    assert output.stat().st_size>1000
    subprocess.run([ffmpeg,'-v','error','-i',str(output),'-map','0:v:0','-map','0:a:0','-f','null','-'],check=True,**_subprocess_no_window_kwargs())
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
