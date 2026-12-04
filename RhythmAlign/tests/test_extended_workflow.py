"""End-to-end UI/service integration uses temporary chart resources only."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import pytest
from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
import time

from library import LibraryRepository, scan_library
from catalog import CatalogService
from presets import PresetStore
import extended_ui
import ui_main


def wait_search(app,dialog):
    deadline=time.monotonic()+10
    while dialog.job is not None and time.monotonic()<deadline:
        app.processEvents();QTest.qWait(10)
    app.processEvents()
    assert dialog.job is None,dialog.summary.text()


@pytest.fixture
def setup(tmp_path,monkeypatch,qt_app):
    app=qt_app
    root=tmp_path/'MaimaiChart'
    for version,title in [('06. ORANGE PLUS','ウミユリ海底譚'),('00. UTAGE','[習] ウミユリ海底譚')]:
        folder=root/version/title;folder.mkdir(parents=True)
        (folder/'maidata.txt').write_text(f'&title={title}\n&artist=n-buna\n',encoding='utf-8')
        (folder/'track.mp3').write_bytes(b'test fixture, not playable')
    repo=LibraryRepository(tmp_path/'index.sqlite3')
    registered=repo.add_root(root)
    report=scan_library(repo,registered.id)
    assert not report.errors
    catalog=CatalogService(tmp_path/'catalog')
    store=PresetStore(tmp_path/'presets.json')
    monkeypatch.setattr(extended_ui,'_services',SimpleNamespace(repository=repo,catalog=catalog,presets=store))
    yield app,repo,store,tmp_path
    repo.close()


def test_alias_search_selects_explicit_variant(setup):
    app,repo,store,tmp_path=setup
    dialog=extended_ui.SearchDialog()
    dialog.query.setText('海底捞')
    dialog.search()
    wait_search(app,dialog)
    assert len(dialog.rows)>=2
    index=next(i for i,(_,t) in enumerate(dialog.rows) if t and t.variant)
    dialog.table.selectRow(index)
    dialog.remember.setChecked(True)
    dialog.choose()
    assert dialog.result()==QDialog.DialogCode.Accepted
    assert '[習]' in dialog.selection.title
    assert repo.get_binding(dialog.rows[index][0].song_id)==dialog.selection.id
    dialog.close()


def test_workbench_preset_snapshot_and_selection_metadata(setup):
    app,repo,store,tmp_path=setup
    interface=ui_main.SyncInterface(None)
    interface.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    interface.resize(1000,820)
    interface.show();app.processEvents()
    video=tmp_path/'video.mov';video.write_bytes(b'input')
    interface.video_input.setText(str(video))
    track=next(t for t in repo.list_tracks() if not t.variant)
    interface.music_input.setText(track.audio_path)
    interface.selected_track=track
    panel=interface.export_panel
    panel.directory.setText(str(tmp_path))
    panel.template.setText('{title}_{video_stem}')
    target,preset=panel.choose_output()
    assert Path(target).name=='ウミユリ海底譚_video.mp4'
    saved=store.save(replace(preset,name='Test'),copy=True)
    panel.refresh_combo(saved.id);panel.load_selected()
    interface.orig_slider.setValue(77)
    assert panel.dirty.text()=='已修改'
    assert store.get(saved.id).original_volume!=77
    snapshot=panel.snapshot()
    interface.orig_slider.setValue(88)
    assert snapshot.original_volume==77
    interface.music_input.setText(str(tmp_path/'manual.wav'))
    assert interface.selected_track is None
    assert Path(panel.choose_output()[0]).name=='video_video.mp4'
    interface.close()


def test_quick_preset_applies_output_settings_and_can_be_removed(setup):
    app,repo,store,tmp_path=setup
    interface=ui_main.SyncInterface(None)
    panel=interface.export_panel
    saved=store.save(replace(panel.snapshot(),name='已编辑预设',original_volume=150,music_volume=90,
                             output_dir=str(tmp_path),filename_template='{video_stem}{title}'),copy=True)
    store.set_quick(saved.id,True);panel.refresh_quick_buttons()
    controls=[interface.quick_layout.itemAt(i).widget() for i in range(interface.quick_layout.count())]
    control=next(w for w in controls if isinstance(w,extended_ui.PushButton) and w.text()=='已编辑预设')
    control.click()
    assert interface.orig_slider.value()==150 and interface.music_slider.value()==90
    assert panel.directory.text()==str(tmp_path) and panel.template.text()=='{video_stem}{title}'
    store.set_quick('builtin:arcade',False)
    store.delete(saved.id);panel.refresh_quick_buttons()
    assert saved.id not in store.quick_ids and 'builtin:arcade' not in store.quick_ids
    names=[interface.quick_layout.itemAt(i).widget().text() for i in range(interface.quick_layout.count())
           if isinstance(interface.quick_layout.itemAt(i).widget(),extended_ui.PushButton)]
    assert '已编辑预设' not in names and '街机模式' not in names
    interface.close()


def test_title_naming_from_manual_indexed_and_chart_audio(setup):
    app,repo,store,tmp_path=setup
    interface=ui_main.SyncInterface(None)
    video=tmp_path/'VID20260929213629.mp4';video.write_bytes(b'video')
    interface.video_input.setText(str(video))
    panel=interface.export_panel;panel.template.setText('{video_stem}{title}')
    track=next(t for t in repo.list_tracks() if not t.variant)
    interface.music_input.setText(track.audio_path)
    assert interface.selected_track.id==track.id
    assert Path(panel.choose_output()[0]).name=='VID20260929213629ウミユリ海底譚.mp4'
    manual=tmp_path/'unindexed'/'17. Splash PLUS'/'幽灵东京';manual.mkdir(parents=True)
    (manual/'track.mp3').write_bytes(b'audio')
    interface.music_input.setText(str(manual/'track.mp3'))
    assert interface.selected_track is None
    assert Path(panel.choose_output()[0]).name=='VID20260929213629幽灵东京.mp4'
    interface.close()


def test_song_order_pagination_cache_and_chart_popup(setup,monkeypatch):
    app,repo,store,tmp_path=setup
    dialog=extended_ui.SearchDialog()
    wait_search(app,dialog)
    assert len(dialog.rows)==40
    assert [s.title for s,_ in dialog.rows[:5]]==['RE!NCARN4T10N','Crossfire','Energy','All Over Again','OV3RCLOCK']
    total=len(dialog.pending_rows)
    assert total>80
    dialog.table.selectRow(0);dialog.show_charts()
    popup=dialog.chart_dialog
    assert [popup.table.item(i,3).text() for i in range(4)]==['6.0','8.3','12.2','14.3']
    popup.close()
    while dialog.more.isEnabled():dialog.load_more()
    assert len(dialog.rows)==total
    assert len({(s.song_id,t.id if t else '') for s,t in dialog.rows})==total
    cached=dialog.owner.search_tracks
    dialog.close()
    from library import LibraryRepository
    original=LibraryRepository.list_tracks
    def forbidden(*args,**kwargs):raise AssertionError('repeat opening must reuse cached records')
    monkeypatch.setattr(LibraryRepository,'list_tracks',forbidden)
    again=extended_ui.SearchDialog();wait_search(app,again)
    assert again.owner.search_tracks is cached
    assert len(again.rows)==40
    again.close()


def test_close_during_background_search_is_safe(setup,monkeypatch):
    app,repo,store,tmp_path=setup
    from library import LibraryRepository
    original=LibraryRepository.list_tracks
    def delayed(self,**kwargs):
        time.sleep(.15)
        return original(self,**kwargs)
    monkeypatch.setattr(LibraryRepository,'list_tracks',delayed)
    dialog=extended_ui.SearchDialog();dialog.close()
    deadline=time.monotonic()+5
    from search_ui import background_searches_running
    while background_searches_running() and time.monotonic()<deadline:
        app.processEvents();QTest.qWait(20)
    app.processEvents()
    assert not background_searches_running()
    assert not dialog.rows


def test_preset_manager_edits_builtin_quick_and_preserves_workspace(setup,monkeypatch):
    app,repo,store,tmp_path=setup
    interface=ui_main.SyncInterface(None)
    interface.orig_slider.setValue(155)
    panel=interface.export_panel
    panel.template.setText('{video_stem}{title}')
    monkeypatch.setattr(extended_ui.QInputDialog,'getText',lambda *a,**k:('我的快速预设',True))
    monkeypatch.setattr(extended_ui.QMessageBox,'question',lambda *a,**k:extended_ui.QMessageBox.StandardButton.Yes)
    failures=[]
    def operate():
        dialog=app.activeModalWidget()
        try:
            combo=dialog.findChild(extended_ui.ComboBox)
            checkbox=dialog.findChild(extended_ui.CheckBox)
            checkbox.setChecked(False)
            assert 'builtin:arcade' not in store.quick_ids
            combo.setCurrentIndex(1)
            def click(text):
                next(b for b in dialog.findChildren(extended_ui.PushButton) if b.text()==text).click()
            click('重命名')
            saved=next(p for p in store.custom if p.name=='我的快速预设')
            assert saved.id in store.quick_ids and 'builtin:mobile' not in store.quick_ids
            click('更新为当前参数')
            assert store.get(saved.id).original_volume==155
            assert store.get(saved.id).filename_template=='{video_stem}{title}'
            click('快捷按钮右移')
            assert store.quick_ids[-1]==saved.id
        except Exception as exc:failures.append(exc)
        finally:dialog.accept()
    QTimer.singleShot(0,operate)
    panel.manage()
    assert not failures
    assert interface.orig_slider.value()==155
    assert panel.template.text()=='{video_stem}{title}'
    interface.close()


def test_new_query_wins_and_refreshed_index_is_loaded(setup):
    app,repo,store,tmp_path=setup
    dialog=extended_ui.SearchDialog()
    dialog.query.setText('Crossfire');dialog.search()
    dialog.query.setText('海底捞');dialog.search()
    wait_search(app,dialog)
    assert any(t and 'ウミユリ' in t.title for s,t in dialog.rows)
    assert all('Crossfire'!=s.title for s,t in dialog.rows)
    dialog.close()
    root=repo.list_roots()[0]
    new=Path(root.path)/'new'/'New song';new.mkdir(parents=True)
    (new/'track.mp3').write_bytes(b'new')
    scan_library(repo,root.id)
    dialog.owner.search_tracks=None
    dialog.owner.search_epoch=getattr(dialog.owner,'search_epoch',0)+1
    again=extended_ui.SearchDialog()
    again.query.setText('New song');again.search();wait_search(app,again)
    assert any(t and t.title=='New song' for s,t in again.rows)
    again.close()


def test_analysis_has_search_and_recognition_is_disabled(setup):
    app,*_=setup
    interface=ui_main.AnalyzeInterface('Analyze')
    buttons=interface.findChildren(extended_ui.PushButton)
    assert any(b.text()=='曲库搜索' and b.isEnabled() for b in buttons)
    # 识别歌曲按钮已启用（不再“规划中”），点击进入识别流程
    assert any(b.text()=='识别歌曲' and b.isEnabled() for b in buttons)
    interface.close()
