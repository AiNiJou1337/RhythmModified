"""Offline-first dxrating metadata with validated, atomic cache updates."""
import base64
from datetime import datetime, timezone
from difflib import SequenceMatcher
from itertools import islice
import json
import math
from pathlib import Path
import sys
import urllib.error
import urllib.request

from app_info import APP_VERSION
from domain_models import CatalogSong, ChartInfo, normalize
from presets import atomic_json

DEFAULT_URL = 'https://miruku.dxrating.net/api/v1/dxdata'
FALLBACK_URL = 'https://api.github.com/repos/gekichumai/dxrating/contents/packages/dxdata/dxdata.json?ref=main'
MAX_BYTES = 32 * 1024 * 1024
TYPE_ORDER = {'std': 0, 'dx': 1, 'utage': 2, 'utage2p': 3}
DIFFICULTY_ORDER = {'basic': 0, 'advanced': 1, 'expert': 2, 'master': 3, 'remaster': 4}


def _decode_charts(row, song_id, current_version=''):
    sheets = row.get('sheets', [])
    if not isinstance(sheets, list):
        raise ValueError('sheets 应为数组')
    charts = []
    ids = set()
    for sheet in sheets:
        if not isinstance(sheet, dict) or not all(isinstance(sheet.get(k), str) for k in ('type', 'difficulty', 'level')):
            raise ValueError('谱面类型、难度和等级必须是文本')
        chart_type, difficulty = sheet['type'], sheet['difficulty']
        chart_id = sheet.get('id', f'{song_id}:{chart_type}:{difficulty}')
        if not isinstance(chart_id, str) or not chart_id or chart_id in ids:
            raise ValueError('无效或重复谱面 ID')
        ids.add(chart_id)
        # Levels such as "14+" are display labels, never a substitute for constants.
        value = sheet.get('internalLevelValue')
        overrides = sheet.get('multiverInternalLevelValue', {})
        if not isinstance(overrides, dict):
            raise ValueError('multiverInternalLevelValue 应为对象')
        current_value = overrides.get(current_version)
        if current_value is not None:
            value = current_value
        constant = float(value) if type(value) in (int, float) and math.isfinite(value) else None
        servers = sheet.get('serverIds')
        if servers is None:
            regions = sheet.get('regions', {})
            if not isinstance(regions, dict):
                raise ValueError('regions 应为对象')
            servers = [key for key, available in regions.items() if available is True]
        if not isinstance(servers, list) or not all(isinstance(s, str) for s in servers):
            raise ValueError('serverIds 应为文本数组')
        version, release_date = sheet.get('version') or '', sheet.get('releaseDate') or ''
        if not isinstance(version, str) or not isinstance(release_date, str):
            raise ValueError('谱面版本和配信日必须是文本')
        charts.append(ChartInfo(chart_id, chart_type, difficulty, sheet['level'], constant,
                                version, release_date, tuple(servers)))
    return tuple(sorted(charts, key=lambda chart: (TYPE_ORDER.get(chart.type, 4),
                                                 DIFFICULTY_ORDER.get(chart.difficulty, 5))))


def decode_catalog(doc):
    if not isinstance(doc, dict) or not isinstance(doc.get('songs'), list) or not doc['songs']:
        raise ValueError('数据缺少有效 songs 列表')
    modern = 'schemaVersion' in doc
    if modern and (type(doc['schemaVersion']) is not int or doc['schemaVersion'] != 1):
        raise ValueError('不支持该 dxrating schemaVersion，保留原数据')
    namespace, key = ('dxrating:', 'id') if modern else ('legacy:', 'songId')
    versions = doc.get('versions', [])
    if not isinstance(versions, list):
        raise ValueError('versions 应为数组')
    available_versions = [v for v in versions if isinstance(v, dict) and isinstance(v.get('version'), str)]
    current_version = max(available_versions, key=lambda v: v.get('releaseDate') or '', default={}).get('version', '')
    aliases = {}
    if modern:
        if not isinstance(doc.get('aliases', []), list): raise ValueError('aliases 应为数组')
        for entry in doc.get('aliases', []):
            if not isinstance(entry, dict) or not isinstance(entry.get('song_id'), str) or not isinstance(entry.get('name'), str):
                raise ValueError('无效的歌曲别名')
            aliases.setdefault(entry['song_id'], []).append(entry['name'])
    songs=[]
    ids=set()
    for row in doc['songs']:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in (key, 'title', 'artist')):
            raise ValueError('歌曲 ID、标题和作者必须是文本')
        # A full-width space is the official title of a real maimai song.
        if not row[key] or not row['title']: raise ValueError('歌曲 ID 或标题为空')
        values=row.get('searchAcronyms', [])
        if not isinstance(values,list) or not all(isinstance(a,str) for a in values): raise ValueError('searchAcronyms 应为文本数组')
        sid=namespace+row[key]
        if sid in ids: raise ValueError('重复歌曲 ID：'+sid)
        ids.add(sid)
        names=tuple(dict.fromkeys(a.strip() for a in [*values,*aliases.get(row[key],[])] if a.strip()))
        songs.append(CatalogSong(sid,row['title'],row['artist'],names,_decode_charts(row,sid,current_version)))
    updated=doc.get('updatedAt' if modern else 'updateTime', '')
    return songs,str(updated or '未知日期'),modern


class CatalogService:
    def __init__(self,cache_dir,bundled_path=None):
        self.cache_dir=Path(cache_dir)
        self.cache_dir.mkdir(parents=True,exist_ok=True)
        self.cache_path=self.cache_dir/'catalog.json'
        self.alias_path=self.cache_dir/'user_aliases.json'
        base=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))
        current=base/'data'/'dxdata_current.json'
        self.bundled_path=Path(bundled_path) if bundled_path else (current if current.exists() else base/'data'/'dxdata.json')
        self.songs=[]
        self.updated_at=''
        self.status='尚无可用别名数据，可搜索本地曲名'
        self.etag=''
        self.source_url=''
        self.document=None
        self._bundled_document=None
        if self.bundled_path.exists():
            try:
                bundled=json.loads(self.bundled_path.read_text(encoding='utf-8-sig'))
                decode_catalog(bundled)
                self._bundled_document=bundled
            except (ValueError,TypeError,OSError):
                pass
        self.user_aliases={}
        self.alias_error=''
        if self.alias_path.exists():
            try:
                payload=json.loads(self.alias_path.read_text(encoding='utf-8'))
                aliases=payload['aliases']
                if payload.get('schema_version')!=1 or not isinstance(aliases,dict) or not all(isinstance(k,str) and isinstance(v,list) and all(isinstance(a,str) for a in v) for k,v in aliases.items()):
                    raise ValueError('无效自定义别名文件')
                self.user_aliases=aliases
            except (ValueError,KeyError,TypeError,OSError) as exc:
                self.alias_error='自定义别名无法读取，原文件保留：'+str(exc)
        cache_error=''
        if self.cache_path.exists():
            try:
                payload=json.loads(self.cache_path.read_text(encoding='utf-8'))
                if payload.get('schema_version')!=1: raise ValueError('缓存版本不支持')
                self._apply(payload['document'])
                self.etag=str(payload.get('etag',''))
                self.source_url=str(payload.get('source_url',''))
                self.status='已加载离线缓存'
            except (ValueError,KeyError,TypeError,OSError) as exc:
                cache_error=str(exc)
        if self.document is None and self.bundled_path.exists():
            try:
                self._apply(json.loads(self.bundled_path.read_text(encoding='utf-8-sig')))
                self.status='已加载内置离线快照'
                if cache_error:self.status+='；缓存损坏，已回退快照'
            except (ValueError,TypeError,OSError) as exc:
                self.status='快照不可用：'+str(exc)
        if self.document and 'schemaVersion' not in self.document:self.status+='（兼容版数据）'
        if self.alias_error:self.status+='；'+self.alias_error
        self._build_search()

    def _apply(self,document):
        document=self._fill_missing_charts(document)
        songs,updated,_=decode_catalog(document)
        self.document=document
        self.songs=songs
        self.updated_at=updated
        self._build_search()

    def _fill_missing_charts(self,document):
        """Enrich pre-chart caches by identity, without overriding live chart values."""
        bundled=self._bundled_document
        if not bundled or ('schemaVersion' in bundled)!=('schemaVersion' in document):
            return document
        key='id' if 'schemaVersion' in document else 'songId'
        rows=bundled.get('songs', [])
        by_id={row[key]:row for row in rows}
        document_rows=document.get('songs')
        if not isinstance(document_rows,list):
            return document
        enriched=[]
        changed=False
        for row in document_rows:
            if isinstance(row,dict) and 'sheets' not in row:
                reference=by_id.get(row.get(key))
                if reference and 'sheets' in reference:
                    row={**row,'sheets':reference['sheets']}
                    changed=True
            enriched.append(row)
        if not changed:
            return document
        result={**document,'songs':enriched}
        for field in ('servers','versions'):
            if field not in result and field in bundled:
                result[field]=bundled[field]
        return result

    def _build_search(self):
        self._index=[]
        for song in self.songs:
            aliases=tuple(dict.fromkeys([*song.aliases,*self.user_aliases.get(song.id,[])]))
            fields=tuple(normalize(v) for v in (song.title,song.artist,*aliases) if v)
            enriched=CatalogSong(song.id,song.title,song.artist,aliases,song.charts)
            self._index.append((enriched,fields))
        self._by_id={song.id:song for song,_ in self._index}
        # Match dxrating's latest-known-date fallback for charts without a date.
        latest={}
        for song in self.songs:
            for chart in song.charts:
                if chart.release_date:
                    latest[chart.version]=max(latest.get(chart.version,''),chart.release_date)
        for version in (self.document or {}).get('versions',[]):
            if isinstance(version,dict) and version.get('version') and version.get('releaseDate'):
                latest.setdefault(version['version'],version['releaseDate'])
        def browse_key(indexed):
            position,song=indexed
            date=max((chart.release_date or latest.get(chart.version,'') for chart in song.charts),default='')
            return date,position
        self._browse_order=[song.id for _,song in sorted(enumerate(self.songs),key=browse_key,reverse=True)]

    def get_song(self,song_id):
        return self._by_id.get(song_id)

    def browse(self,query='',offset=0,limit=50):
        offset,limit=max(0,int(offset)),max(0,int(limit))
        if not limit:
            return []
        matching={song.id for song in self.search(query,limit=len(self.songs))} if normalize(query) else None
        ids=(sid for sid in self._browse_order if matching is None or sid in matching)
        return [self._by_id[sid] for sid in islice(ids,offset,offset+limit)]

    def search(self,query,limit=50):
        q=normalize(query)
        if not q:return self.browse(limit=limit)
        if limit<=0:return []
        tokens=q.split()
        ranked=[]
        for song,fields in self._index:
            if q in fields:score=0
            elif any(f.startswith(q) for f in fields):score=1
            elif any(q in f for f in fields):score=2
            elif all(any(t in f for f in fields) for t in tokens):score=3
            elif len(q)>=3:
                similarity=max((SequenceMatcher(None,q,f).ratio() for f in fields if len(f)<=max(70,len(q)*3)),default=0)
                if similarity<.65:continue
                score=4+(1-similarity)
            else:continue
            ranked.append((score,song.title,song))
        ranked.sort(key=lambda row:(row[0],row[1]))
        return [row[2] for row in ranked[:limit]]

    def _store(self,document,etag='',url=''):
        decode_catalog(document)  # Validate before touching the current cache or memory.
        atomic_json(self.cache_path,{'schema_version':1,'document':document,'etag':etag,'source_url':url,'fetched_at':datetime.now(timezone.utc).isoformat()})
        self._apply(document)
        self.etag,self.source_url=etag,url

    def import_file(self,path):
        document=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        self._store(document)
        self.status='离线数据已导入'+('（兼容版数据）' if 'schemaVersion' not in document else '')

    @staticmethod
    def _fetch(url,etag=''):
        headers={'User-Agent':f'RhythmModified/{APP_VERSION}','Accept':'application/vnd.github.raw+json' if 'api.github.com' in url else 'application/json'}
        if etag:headers['If-None-Match']=etag
        request=urllib.request.Request(url,headers=headers)
        try:
            with urllib.request.urlopen(request,timeout=20) as response:
                raw=response.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES:raise ValueError('曲库数据超过大小限制')
                doc=json.loads(raw.decode('utf-8-sig'))
                if isinstance(doc,dict) and doc.get('encoding')=='base64' and doc.get('content'):
                    doc=json.loads(base64.b64decode(doc['content']).decode('utf-8-sig'))
                return doc,response.headers.get('ETag','')
        except urllib.error.HTTPError as exc:
            if exc.code==304:return None,etag
            raise

    def update(self,url=DEFAULT_URL):
        endpoints=[url]+([FALLBACK_URL] if url==DEFAULT_URL else [])
        errors=[]
        for endpoint in endpoints:
            try:
                document,etag=self._fetch(endpoint,self.etag if endpoint==self.source_url else '')
                if document is None:
                    if self.document is None: raise ValueError('服务器返回 304，但本地无有效缓存')
                    self.status='数据未变化，继续使用离线缓存'
                    return False
                self._store(document,etag,endpoint)
                self.status='数据更新成功'+('（GitHub 兼容快照）' if endpoint==FALLBACK_URL else '')
                return True
            except (OSError,ValueError,TypeError) as exc:errors.append(str(exc))
        self.status='更新失败，保留现有数据：'+'；'.join(errors)
        return False

    def add_alias(self,song_id,alias):
        if self.alias_error:raise ValueError(self.alias_error)
        if not any(s.id==song_id for s in self.songs):raise ValueError('找不到该歌曲')
        alias=alias.strip()
        if not alias:raise ValueError('别名不能为空')
        values={k:list(v) for k,v in self.user_aliases.items()}
        values[song_id]=list(dict.fromkeys([*values.get(song_id,[]),alias]))
        atomic_json(self.alias_path,{'schema_version':1,'aliases':values})
        self.user_aliases=values
        self._build_search()
