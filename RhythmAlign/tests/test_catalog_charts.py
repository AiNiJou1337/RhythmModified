"""Chart fidelity and browse order, including the actual bundled dxrating data."""
import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from catalog import CatalogService
from catalog.service import decode_catalog
from domain_models import CatalogSong, ChartInfo


def write(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
    return path


def chart(chart_type='dx', difficulty='basic', constant=6.0, **values):
    return dict(type=chart_type, difficulty=difficulty, level='6',
                internalLevelValue=constant, version='MAGiCAL',
                releaseDate='2026-10-02', serverIds=['jp'], **values)


def modern(rows):
    return dict(schemaVersion=1, updatedAt='test', songs=rows, aliases=[])


def song(sid, sheets=None, **values):
    row=dict(id=sid, title=sid, artist='artist', searchAcronyms=[], **values)
    if sheets is not None:
        row['sheets']=sheets
    return row


def test_shared_chart_contract_preserves_old_calls():
    assert CatalogSong('s', 'title', 'artist').charts == ()
    info=ChartInfo('c', 'dx', 'master', '14', 14.3)
    assert info.server_ids == () and info.release_date == ''
    with pytest.raises(FrozenInstanceError):
        info.constant=14.0


def test_real_snapshot_default_order_and_constants(tmp_path, monkeypatch):
    def network_forbidden(*args, **kwargs):
        raise AssertionError('Catalog construction must be offline')
    monkeypatch.setattr('urllib.request.urlopen', network_forbidden)
    service=CatalogService(tmp_path)
    assert [s.title for s in service.browse(limit=5)] == [
        'RE!NCARN4T10N', 'Crossfire', 'Energy', 'All Over Again', 'OV3RCLOCK']
    first=service.browse(limit=1)[0]
    assert [c.constant for c in first.charts] == [6.0, 8.3, 12.2, 14.3]
    assert [c.difficulty for c in first.charts] == ['basic', 'advanced', 'expert', 'master']
    assert all(c.server_ids == ('jp',) for c in first.charts)
    assert service.get_song(first.id) == first
    assert service.get_song('missing') is None
    assert service.search('', limit=5) == service.browse(limit=5)
    assert service.search('RE!NCARN4T10N')[0].charts == first.charts


def test_chart_type_and_difficulty_order_and_null_constants(tmp_path):
    sheets=[chart('dx', 'remaster', 14.8), chart('utage', '宴', None),
            chart('std', 'master', 13.4), chart('dx', 'basic', None),
            chart('std', 'basic', 2.0), chart('utage2p', '宴', None)]
    service=CatalogService(tmp_path/'cache', write(tmp_path/'bundle.json',modern([song('both',sheets)])))
    charts=service.get_song('dxrating:both').charts
    assert [(c.type, c.difficulty) for c in charts] == [
        ('std', 'basic'), ('std', 'master'), ('dx', 'basic'), ('dx', 'remaster'),
        ('utage', '宴'), ('utage2p', '宴')]
    assert [c.constant for c in charts] == [2.0,13.4,None,14.8,None,None]
    assert len({c.id for c in charts}) == len(charts)


@pytest.mark.parametrize('value', [None, 'unknown', True, float('nan'), float('inf')])
def test_unknown_constant_never_uses_display_level(value):
    sheet=chart(constant=value)
    sheet['level']='14+'
    decoded,_,_=decode_catalog(modern([song('null',[sheet])]))
    assert decoded[0].charts[0].constant is None
    assert decoded[0].charts[0].level == '14+'


def test_latest_version_constant_override_and_null_semantics():
    sheets=[chart('dx','basic',6.0,multiverInternalLevelValue={'MAGiCAL':6.4}),
            chart('dx','advanced',8.3,multiverInternalLevelValue={'MAGiCAL':None}),
            chart('dx','expert',None,multiverInternalLevelValue={'older':12.2})]
    document=modern([song('versioned',sheets)])
    document['versions']=[dict(version='MAGiCAL',releaseDate='2026-09-17'),
                          dict(version='older',releaseDate='2025-09-18')]
    decoded,_,_=decode_catalog(document)
    assert [c.constant for c in decoded[0].charts]==[6.4,8.3,None]


def test_real_legacy_sheet_shape():
    document=json.loads((Path(__file__).resolve().parents[1]/'data'/'dxdata.json').read_text('utf-8'))
    songs,_,modern_format=decode_catalog(document)
    assert not modern_format
    assert len(songs)==1799
    original=next(s for s in document['songs'] if s['title']=='RE!NCARN4T10N')
    result=next(s for s in songs if s.title=='RE!NCARN4T10N')
    assert result.id=='legacy:RE!NCARN4T10N'
    assert [c.constant for c in result.charts] == [6.0,8.3,12.2,14.3]
    assert result.charts[0].server_ids == tuple(k for k,v in original['sheets'][0]['regions'].items() if v)


def test_old_cache_enriches_only_matching_ids_and_keeps_live_null(tmp_path):
    bundled=modern([song('known',[chart(constant=14.3)]),song('live',[chart(constant=14.8)])])
    cached=modern([song('known'),song('live',[chart(constant=None)]),song('different')])
    path=write(tmp_path/'bundle.json',bundled)
    cache=tmp_path/'cache'
    cache.mkdir()
    cache_path=write(cache/'catalog.json',dict(schema_version=1,document=cached))
    before=cache_path.read_bytes()
    service=CatalogService(cache,path)
    assert service.get_song('dxrating:known').charts[0].constant==14.3
    assert service.get_song('dxrating:live').charts[0].constant is None
    assert service.get_song('dxrating:different').charts==()
    assert cache_path.read_bytes()==before
    assert 'sheets' not in cached['songs'][0]


def test_explicit_empty_live_charts_are_not_replaced(tmp_path):
    bundled=write(tmp_path/'bundle.json',modern([song('same',[chart()])]))
    cache=tmp_path/'cache'
    cache.mkdir()
    write(cache/'catalog.json',dict(schema_version=1,document=modern([song('same',[])])))
    assert CatalogService(cache,bundled).get_song('dxrating:same').charts==()


def test_cache_never_enriches_across_legacy_namespace(tmp_path):
    bundled=write(tmp_path/'bundle.json',modern([song('same',[chart()])]))
    cache=tmp_path/'cache'
    cache.mkdir()
    legacy=dict(songs=[dict(songId='same',title='same',artist='artist')])
    write(cache/'catalog.json',dict(schema_version=1,document=legacy))
    service=CatalogService(cache,bundled)
    assert service.get_song('legacy:same').charts==()


def test_browse_page_boundaries_and_grouping(tmp_path):
    service=CatalogService(tmp_path)
    pages=[service.browse(offset=i,limit=37) for i in range(0,len(service.songs),37)]
    all_songs=[s for page in pages for s in page]
    assert len(all_songs)==len(service.songs)
    assert len({s.id for s in all_songs})==len(all_songs)
    assert all_songs==service.browse(limit=len(service.songs))
    assert service.browse(offset=len(all_songs))==[]
    assert service.browse(limit=0)==[]
    matches=service.browse('energy',limit=999)
    assert len({s.id for s in matches})==len(matches)
    assert service.browse('energy',offset=1,limit=1)==matches[1:2]


def test_release_date_grouping_tie_and_missing_date_fallback(tmp_path):
    first=chart()
    old=chart('std','basic',1.0)
    old.update(releaseDate='2020-01-01',version='old')
    missing=chart()
    missing['releaseDate']=''
    document=modern([song('earlier',[first]),song('later',[first]),
                     song('fallback',[missing]),song('latest_chart',[old,first]),song('no_dates',[])])
    service=CatalogService(tmp_path/'cache',write(tmp_path/'bundle.json',document))
    assert [s.title for s in service.browse()]==['latest_chart','fallback','later','earlier','no_dates']
    service.add_alias('dxrating:earlier','custom')
    assert service.get_song('dxrating:earlier').aliases==('custom',)
    assert service.browse('custom')[0].charts[0].constant==6.0
