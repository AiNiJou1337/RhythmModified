"""Opt-in packaged dependency checks; no user libraries or settings involved."""
import importlib
import json
from pathlib import Path
import subprocess
import tempfile


def check_search():
    """Verify asynchronous catalog browsing and difficulty details in the bundle."""
    import time
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtTest import QTest
    from search_ui import SearchDialog, ChartDetailsDialog
    from extended_ui import services
    from app_paths import data_dir
    app=QApplication.instance() or QApplication([])
    dialog=SearchDialog()
    deadline=time.monotonic()+20
    while dialog.job is not None and time.monotonic()<deadline:
        app.processEvents();QTest.qWait(10)
    assert dialog.job is None and len(dialog.rows)==40,dialog.summary.text()
    assert dialog.rows[0][0].title=='RE!NCARN4T10N'
    song=services().catalog.get_song(dialog.rows[0][0].song_id)
    popup=ChartDetailsDialog(song)
    assert [popup.table.item(i,3).text() for i in range(4)]==['6.0','8.3','12.2','14.3']
    popup.close();dialog.close();app.processEvents()
    (data_dir()/'smoke-search.json').write_text(json.dumps({'status':'passed','first_page':40,'first_song':song.title,
                                                        'constants':[c.constant for c in song.charts]}),encoding='utf-8')
    services().repository.close()


def check_media():
    import numpy as np
    import librosa
    import imageio_ffmpeg
    from auto_sync import mix_and_export, _subprocess_no_window_kwargs
    from catalog import CatalogService
    from app_paths import data_dir
    from library import LibraryRepository, scan_library
    from music_selection import MusicSelectionService
    with tempfile.TemporaryDirectory(prefix='rhythmmodified-media-') as folder:
        base = Path(folder)
        chart = base/'MaimaiChart'/'06. ORANGE PLUS'/'ウミユリ海底譚'
        chart.mkdir(parents=True)
        (chart/'maidata.txt').write_text('&title=ウミユリ海底譚\n&artist=n-buna\n', encoding='utf-8')
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        def run(arguments):
            return subprocess.run([ffmpeg, '-v', 'error', *arguments], check=True, **_subprocess_no_window_kwargs())
        audio = chart/'track.wav'
        video = base/'video.mp4'
        run(['-f','lavfi','-i','sine=frequency=440:duration=4','-ar','22050',str(audio)])
        run(['-f','lavfi','-i','color=c=black:s=160x90:r=10:d=6','-c:v','libx264','-preset','ultrafast',str(video)])
        with LibraryRepository(base/'library.sqlite3') as repository:
            root = repository.add_root(base/'MaimaiChart')
            report = scan_library(repository,root.id)
            assert not report.errors, report.errors
            catalog = CatalogService(base/'catalog')
            assert len(catalog.songs) > 1700, catalog.status
            assert [s.title for s in catalog.browse(limit=2)] == ['RE!NCARN4T10N','Crossfire']
            assert [c.constant for c in catalog.browse(limit=1)[0].charts] == [6.0,8.3,12.2,14.3]
            service = MusicSelectionService(repository,catalog)
            candidate = next(c for c in service.search('海底捞') if c.tracks)
            track = service.select(candidate.tracks[0].id)
            # Exercise lazy audio dependencies inside the frozen executable.
            samples,rate = librosa.load(track.audio_path,sr=22050)
            features = librosa.feature.melspectrogram(y=samples,sr=rate)
            assert np.isfinite(features).all()
            output = base/'result.mp4'
            mix_and_export(str(video),track.audio_path,1.0,str(output),stream_copy=True,overwrite_output=False)
            run(['-i',str(output),'-map','0:v:0','-map','0:a:0','-f','null','-'])
            assert output.stat().st_size > 1000
    (data_dir()/'smoke-media.json').write_text(json.dumps({'status':'passed','songs':len(catalog.songs),'audio_features':True,'export_decode':True}),encoding='utf-8')


def check_ocr():
    """Verify the offline OCR engine inside the bundle.

    rapidocr loads ch_ppocr_v2_cls / ch_ppocr_v3_det / ch_ppocr_v3_rec through
    importlib at run time, so their third-party dependencies (six, pyclipper,
    shapely, cv2, onnxruntime) stay invisible to PyInstaller's static analysis
    and get dropped from the bundle. This check forces the whole chain —
    import submodules, build engine, detect, recognise — with both the bundled
    Chinese and Japanese recognition models.
    """
    import cv2
    import numpy as np
    from app_paths import data_dir
    from recognition import ocr

    for name in ('ch_ppocr_v2_cls', 'ch_ppocr_v3_det', 'ch_ppocr_v3_rec'):
        importlib.import_module(f'rapidocr_onnxruntime.{name}')

    jp_model = Path(__file__).resolve().parent/'assets'/'ocr'/'japan_PP-OCRv4_rec_mobile.onnx'
    assert jp_model.is_file(), f'缺少日文识别模型: {jp_model}'

    image = np.full((200, 720, 3), 255, dtype=np.uint8)
    cv2.putText(image, 'RHYTHM 1234', (40, 130), cv2.FONT_HERSHEY_SIMPLEX,
                3.0, (0, 0, 0), 6, cv2.LINE_AA)

    sample = ''
    for label, engine in (('zh', ocr._engine()), ('jp', ocr.make_engine(jp_model))):
        texts = ocr.read_texts(image, engine=engine)
        assert texts, f'{label} 引擎未返回任何文本框'
        sample = sample or max((t for t, _, _ in texts), key=len)
    (data_dir()/'smoke-ocr.json').write_text(json.dumps(
        {'status': 'passed', 'engines': ['zh', 'jp'], 'sample_text': sample}), encoding='utf-8')
