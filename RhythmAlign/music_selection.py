"""Join searchable songs to one or more local audio resources."""
import re
from pathlib import Path
from domain_models import SongCandidate, normalize


def base_title(value):
    return normalize(re.sub(r'^\s*(?:\[[^\]]+\]\s*)+', '', value))


class MusicSelectionService:
    def __init__(self, repository, catalog, tracks=None):
        self.repository = repository
        self.catalog = catalog
        self.refresh(tracks)

    def refresh(self, tracks=None):
        self.tracks = self.repository.list_tracks() if tracks is None else tracks
        self.by_title = {}
        for track in self.tracks:
            self.by_title.setdefault(base_title(track.title), []).append(track)
        self.local_fields = [(t, normalize(' '.join((t.title,t.artist,t.version_folder)))) for t in self.tracks]

    def search(self, query, limit=80):
        query = normalize(query)
        result, seen = [], set()
        if hasattr(self.catalog, 'browse'):
            songs = self.catalog.browse(query, limit=len(self.catalog.songs))
        else:
            if not query:
                return [SongCandidate(t.title,t.artist,tracks=(t,),reason='本地曲库') for t in self.tracks[:limit]]
            songs = self.catalog.search(query, limit=limit)
        for song in songs:
            tracks = list(self.by_title.get(base_title(song.title), ()))
            binding = self.repository.get_binding(song.id)
            if binding:
                bound = self.repository.get_track(binding)
                if bound and all(t.id != bound.id for t in tracks): tracks.append(bound)
            tracks.sort(key=lambda t: (t.id != binding, not t.available, normalize(t.artist) != normalize(song.artist), bool(t.variant), t.version_folder))
            seen.update(t.id for t in tracks)
            result.append(SongCandidate(song.title,song.artist,song.id,tuple(tracks),'别名 / 正式曲名'))
        for track,fields in self.local_fields:
            if track.id not in seen and all(token in fields for token in query.split()):
                result.append(SongCandidate(track.title,track.artist,tracks=(track,),reason='本地曲名 / 作者'))
        return result[:limit]

    def select(self, track_id):
        track = self.repository.get_track(track_id)
        if not track or not track.available or not Path(track.audio_path).is_file():
            raise ValueError('音源不可用，请刷新或重新定位曲库')
        return track
