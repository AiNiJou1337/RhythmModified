from pathlib import Path
from domain_models import CatalogSong, LocalTrack
from music_selection import MusicSelectionService


class Repository:
    def __init__(self, tracks):
        self.tracks=tracks
        self.binding=None
    def list_tracks(self): return self.tracks
    def get_track(self,key): return next((t for t in self.tracks if t.id==key),None)
    def get_binding(self,key): return self.binding


class Catalog:
    def search(self,query,limit=50):
        return [CatalogSong('dxrating:test','ウミユリ海底譚','n-buna',('海底捞',))] if query=='海底捞' else []


def test_alias_retains_variants_and_explicit_selection(tmp_path):
    a=tmp_path/'a.mp3';a.write_bytes(b'a')
    b=tmp_path/'b.mp3';b.write_bytes(b'b')
    regular=LocalTrack('a','root','a.mp3','ウミユリ海底譚','n-buna','06. ORANGE PLUS','',str(a))
    variant=LocalTrack('b','root','b.mp3','[習] ウミユリ海底譚','n-buna','00. UTAGE','[習]',str(b))
    repo=Repository([regular,variant]); service=MusicSelectionService(repo,Catalog())
    result=service.search('海底捞')
    assert len(result)==1 and len(result[0].tracks)==2
    assert service.select('b').audio_path==str(b)
    repo.binding='b'
    assert service.search('海底捞')[0].tracks[0].id=='b'


def test_stale_audio_cannot_be_selected(tmp_path):
    import pytest
    track=LocalTrack('a','root','a.mp3','Local song','','v','',str(tmp_path/'missing.mp3'))
    service=MusicSelectionService(Repository([track]),Catalog())
    assert service.search('Local')[0].tracks[0].id=='a'
    with pytest.raises(ValueError): service.select('a')
