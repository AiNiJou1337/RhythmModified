"""界面统一：折叠卡片、dxrating 徽章与谱面浮窗。"""
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

import ui_components as uc
from domain_models import CatalogSong, ChartInfo
from search_ui import ChartDetailsDialog, SearchDialog


def test_collapsible_card_keeps_children_and_emits(qt_app):
    card = uc.CollapsibleCard('混音与微调', '摘要')
    child = QWidget()
    card.content_layout.addWidget(child)
    states = []
    card.expandedChanged.connect(states.append)
    assert card.is_expanded() and not card.content.isHidden()
    card.set_expanded(False)
    assert not card.is_expanded() and card.content.isHidden()
    assert child.parent() is card.content, 'folding must not rebuild the body'
    assert states == [False]
    card.set_expanded(False)
    assert states == [False], 'no duplicate signal for an unchanged state'
    card.set_expanded(True)
    assert states == [False, True] and not card.content.isHidden()


def test_header_button_toggles_the_body(qt_app):
    card = uc.CollapsibleCard('导出预设')
    card.toggle.click()
    assert not card.is_expanded()
    card.toggle.click()
    assert card.is_expanded()


def test_summary_follows_workbench_sliders(qt_app):
    import ui_main
    interface = ui_main.SyncInterface(None)
    interface.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    try:
        assert interface.mix_card.is_expanded()
        interface.orig_slider.setValue(155)
        interface.offset_slider.setValue(-30)
        assert '155%' in interface.mix_card.summary.text()
        assert '-30 ms' in interface.mix_card.summary.text()
        interface.mix_card.set_expanded(False)
        assert interface.orig_slider.isVisible() is False
        assert interface.export_panel.is_expanded()
        interface.export_panel.set_expanded(False)
        interface.export_panel.set_expanded(True)
        assert interface.export_panel.template.text() == '{video_stem}{title}{result}'
    finally:
        interface.close()


def test_type_icons_are_bundled_and_paintable():
    for name in ('std', 'dx', 'utage', 'utage2p'):
        assert Path(uc.resource_file('assets/chart/' + name + '.png')).is_file(), name
    assert not uc.type_pixmap('std').isNull()
    assert not uc.type_pixmap('dx').isNull()
    assert not uc.type_pixmap('utage2p').isNull()


def test_difficulty_colors_match_dxrating():
    assert uc.DIFFICULTY_COLORS == {'basic': '#22bb5b', 'advanced': '#fb9c2d',
                                    'expert': '#f64861', 'master': '#9e45e2',
                                    'remaster': '#ba67f8'}
    assert uc.DIFFICULTIES['remaster'] == 'Re:MASTER'


def test_groups_pair_every_type_with_its_difficulties():
    charts = (ChartInfo('a', 'std', 'basic', '6', 6.0),
              ChartInfo('b', 'std', 'master', '14', 14.3),
              ChartInfo('c', 'dx', 'expert', '13', 13.2),
              ChartInfo('d', 'utage', '宴', '?', None))
    groups = uc.chart_groups(charts)
    assert [group[0] for group in groups] == ['std', 'dx', 'utage']
    assert groups[0][2] == ('basic', 'master')
    assert groups[1][2] == ('expert',)
    assert groups[2][1] == '宴' and groups[2][2] == (), 'utage difficulty rides the canvas'
    assert 'STD' in uc.chart_summary_text(groups)


def test_chart_dialog_keeps_constants_and_shows_badges(qt_app):
    song = CatalogSong('dxrating:x', '曲名', '作者', ('别名',), (
        ChartInfo('a', 'std', 'basic', '6', 6.0, 'MAGiCAL', '2026-10-02'),
        ChartInfo('b', 'std', 'advanced', '8', 8.3, 'MAGiCAL', '2026-10-02'),
        ChartInfo('c', 'dx', 'expert', '12', 12.2, 'MAGiCAL', '2026-10-02'),
        ChartInfo('d', 'dx', 'master', '14', None, 'MAGiCAL', '2026-10-02'),
    ))
    dialog = ChartDetailsDialog(song)
    try:
        assert [dialog.table.item(i, 3).text() for i in range(4)] == ['6.0', '8.3', '12.2', '—']
        assert dialog.table.item(0, 0).data(uc.BADGES_ROLE) == [('std', '', ())]
        assert dialog.table.item(2, 0).data(uc.BADGES_ROLE) == [('dx', '', ())]
        assert dialog.table.item(1, 1).data(uc.BADGES_ROLE) == [('std', '', ('advanced',))]
        assert dialog.table.item(3, 1).data(uc.BADGES_ROLE) == [('dx', '', ('master',))]
    finally:
        dialog.close()


def test_title_click_copies_song_name(qt_app):
    song = CatalogSong('dxrating:y', 'GO GO PARADISE!!', 'GRANRODEO',
                       charts=(ChartInfo('a', 'dx', 'master', '13', 13.0, 'MAGiCAL'),))
    dialog = ChartDetailsDialog(song)
    try:
        dialog.show()
        qt_app.processEvents()
        QApplication.clipboard().setText('sentinel')
        QTest.mouseClick(dialog.title_label, Qt.MouseButton.LeftButton)
        assert QApplication.clipboard().text() == 'GO GO PARADISE!!'
        assert dialog.title_label.text() == 'GO GO PARADISE!!', 'copying must not rewrite the heading'
        toast = dialog.title_label._toast
        assert toast is not None and toast.isVisible(), 'a confirmation toast must appear'
        assert toast.title == '已复制标题至剪贴板'
        QTest.mouseClick(dialog.title_label, Qt.MouseButton.RightButton)
        assert QApplication.clipboard().text() == 'GO GO PARADISE!!', 'only left click copies'
        QApplication.clipboard().setText('sentinel')
        QTest.mouseClick(dialog.copy_button, Qt.MouseButton.LeftButton)
        assert QApplication.clipboard().text() == 'GO GO PARADISE!!', 'the icon button copies too'
    finally:
        dialog.close()


@pytest.fixture
def catalog_services(tmp_path, monkeypatch):
    from library import LibraryRepository, scan_library
    from catalog import CatalogService
    from presets import PresetStore
    import extended_ui
    root = tmp_path / 'library'
    for version, title in [('13. MURASAKI PLUS', 'Energy'), ('00. UTAGE', '[宴] 宴曲')]:
        folder = root / version / title
        folder.mkdir(parents=True)
        (folder / 'maidata.txt').write_text(f'&title={title}\n&artist=x\n', encoding='utf-8')
        (folder / 'track.mp3').write_bytes(b'fixture')
    repository = LibraryRepository(tmp_path / 'index.sqlite3')
    scan_library(repository, repository.add_root(root).id)
    namespace = SimpleNamespace(repository=repository,
                                catalog=CatalogService(tmp_path / 'catalog'),
                                presets=PresetStore(tmp_path / 'presets.json'),
                                search_tracks=None, search_epoch=0)
    monkeypatch.setattr(extended_ui, '_services', namespace)
    yield namespace
    repository.close()


def test_search_rows_carry_dxrating_groups(qt_app, catalog_services):
    dialog = SearchDialog()
    deadline = time.monotonic() + 10
    while dialog.job is not None and time.monotonic() < deadline:
        qt_app.processEvents(); QTest.qWait(10)
    qt_app.processEvents()
    try:
        assert dialog.job is None, dialog.summary.text()
        assert dialog.table.horizontalHeaderItem(4).text() == '谱面'
        groups = dialog.table.item(0, 4).data(uc.BADGES_ROLE)
        assert groups, 'the chart column must carry badge data'
        assert groups[0][0] in ('std', 'dx', 'utage', 'utage2p')
        assert isinstance(groups[0][2], tuple)
        assert dialog.table.rowHeight(0) >= uc.TYPE_ICON_HEIGHT
        assert dialog.table.item(0, 4).toolTip()
    finally:
        dialog.close()
