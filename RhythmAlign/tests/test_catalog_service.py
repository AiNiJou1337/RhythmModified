import json
import pytest
from catalog import CatalogService


def legacy():
 return {'updateTime':'test','songs':[{'songId':'ウミユリ海底譚','title':'ウミユリ海底譚','artist':'n-buna','searchAcronyms':['海底捞']}]}


def write(path,data):path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');return path


def test_offline_legacy_and_user_alias_survive_update(tmp_path):
 bundled=write(tmp_path/'bundled.json',legacy())
 service=CatalogService(tmp_path/'cache',bundled)
 assert service.search('海底捞')[0].id.startswith('legacy:')
 sid=service.songs[0].id
 service.add_alias(sid,'我的别名')
 service.import_file(bundled)
 again=CatalogService(tmp_path/'cache',bundled)
 assert again.search('我的别名')[0].id==sid


def test_modern_ids_do_not_mix_with_legacy(tmp_path):
 bundled=write(tmp_path/'legacy.json',legacy())
 service=CatalogService(tmp_path/'cache',bundled)
 modern={'schemaVersion':1,'updatedAt':'now','songs':[{'id':'dsng_23456789ab','title':'ウミユリ海底譚','artist':'n-buna','searchAcronyms':[]}],'aliases':[{'song_id':'dsng_23456789ab','name':'海底捞'}]}
 service.import_file(write(tmp_path/'modern.json',modern))
 assert service.search('海底捞')[0].id=='dxrating:dsng_23456789ab'


def test_invalid_update_and_import_preserve_cache(tmp_path,monkeypatch):
 bundled=write(tmp_path/'valid.json',legacy())
 service=CatalogService(tmp_path/'cache',bundled);service.import_file(bundled)
 before=service.cache_path.read_bytes()
 monkeypatch.setattr(service,'_fetch',lambda *args:({'schemaVersion':9,'songs':legacy()['songs']},'e'))
 assert service.update('https://invalid.test') is False
 assert service.cache_path.read_bytes()==before
 with pytest.raises(ValueError):service.import_file(write(tmp_path/'bad.json',{'songs':[]}))
 assert service.search('海底捞')


def test_etag_304_preserves_data(tmp_path,monkeypatch):
 bundled=write(tmp_path/'valid.json',legacy())
 service=CatalogService(tmp_path/'cache',bundled)
 service._store(legacy(),'"tag"','https://example.test')
 calls=[]
 def fetch(url,etag):calls.append((url,etag));return None,etag
 monkeypatch.setattr(service,'_fetch',fetch)
 assert service.update('https://example.test') is False
 assert calls==[('https://example.test','"tag"')]
 assert service.search('海底捞')


def test_corrupt_cache_falls_back(tmp_path):
 cache=tmp_path/'cache';cache.mkdir();(cache/'catalog.json').write_text('{broken')
 service=CatalogService(cache,write(tmp_path/'valid.json',legacy()))
 assert service.search('海底捞') and '损坏' in service.status
 assert (cache/'catalog.json').read_text()=='{broken'


def test_bundled_snapshot_includes_space_title(tmp_path):
 service=CatalogService(tmp_path/'cache')
 assert len(service.songs)>1700,service.status
 assert any(s.title=='\u3000' for s in service.songs)
 assert any(s.title=='ウミユリ海底譚' for s in service.search('海底捞'))
