"""Shared catalog/library contracts v1."""
from dataclasses import dataclass, field
import unicodedata


def normalize(value: str) -> str:
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


@dataclass(frozen=True)
class LibraryRoot:
    id: str
    path: str
    name: str


@dataclass(frozen=True)
class LocalTrack:
    id: str
    root_id: str
    relative_path: str
    title: str
    artist: str
    version_folder: str
    variant: str
    audio_path: str
    jacket_path: str = ''
    available: bool = True


@dataclass(frozen=True)
class ChartInfo:
    id: str
    type: str
    difficulty: str
    level: str
    constant: float | None
    version: str = ''
    release_date: str = ''
    server_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class CatalogSong:
    id: str
    title: str
    artist: str
    aliases: tuple[str, ...] = ()
    charts: tuple[ChartInfo, ...] = ()


@dataclass(frozen=True)
class SongCandidate:
    title: str
    artist: str
    song_id: str = ''
    tracks: tuple[LocalTrack, ...] = ()
    reason: str = ''


@dataclass(frozen=True)
class RecognitionResult:
    """识别结果（冻结共享类型 v2）。识别只给出候选与证据，不静默采用。"""
    video_path: str
    title_guess: str = ''                       # OCR 最佳曲名文本
    catalog_songs: tuple[CatalogSong, ...] = () # catalog 匹配候选（按质量排序）
    candidates: tuple[SongCandidate, ...] = ()  # 本地音源候选（UI 绑定后）
    achievement: str = ''                       # 如 100.9722
    track: str = ''                             # 曲目序号 如 3/4
    rank: str = ''                              # S/SS/SSS/SSS+（A类才有）
    clear_badge: str = ''                       # FC/FC+/AP/AP+（A类才有）
    confidence: float = 0.0                     # 0~1，仅提示用，非概率


@dataclass
class ScanReport:
    scanned: int = 0
    updated: int = 0
    missing: int = 0
    cancelled: bool = False
    errors: list[str] = field(default_factory=list)
