"""Application-owned SQLite index for local charts."""

import os
import sqlite3
import uuid
from pathlib import Path

from domain_models import LibraryRoot, LocalTrack


def is_link(path: Path) -> bool:
    stat = path.lstat()
    return path.is_symlink() or bool(getattr(stat, "st_file_attributes", 0) & 0x400)


def canonical_root(path: str | Path) -> Path:
    given = Path(path).expanduser()
    if not given.is_dir() or is_link(given):
        raise ValueError(f"Library root is not a regular directory: {given}")
    return given.resolve(strict=True)


def overlaps(a: Path, b: Path) -> bool:
    left = os.path.normcase(os.path.normpath(str(a)))
    right = os.path.normcase(os.path.normpath(str(b)))
    try:
        return os.path.commonpath((left, right)) in (left, right)
    except ValueError:
        return False


def safe_file(root: Path, path: Path) -> bool:
    try:
        if is_link(root):
            return False
        relative = path.relative_to(root)
        current = root
        for part in relative.parts:
            current = current / part
            if is_link(current):
                return False
        return path.is_file() and path.resolve(strict=True).is_relative_to(root)
    except (OSError, ValueError):
        return False


class LibraryRepository:
    """Use one instance (and SQLite connection) per thread."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.db_path, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS roots (
                id TEXT PRIMARY KEY, path TEXT NOT NULL, name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tracks (
                id TEXT PRIMARY KEY,
                root_id TEXT NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
                relative_path TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                version_folder TEXT NOT NULL,
                variant TEXT NOT NULL,
                jacket_relative_path TEXT NOT NULL DEFAULT '',
                available INTEGER NOT NULL DEFAULT 1,
                audio_mtime_ns INTEGER NOT NULL,
                audio_size INTEGER NOT NULL,
                metadata_mtime_ns INTEGER NOT NULL,
                metadata_size INTEGER NOT NULL,
                UNIQUE(root_id, relative_path)
            );
            CREATE TABLE IF NOT EXISTS bindings (
                song_id TEXT PRIMARY KEY,
                track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS tracks_root_idx ON tracks(root_id);
        """)

    def close(self) -> None:
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def list_roots(self) -> list[LibraryRoot]:
        rows = self.connection.execute("SELECT id, path, name FROM roots ORDER BY name, id")
        return [LibraryRoot(**dict(row)) for row in rows]

    def _root(self, root_id: str) -> LibraryRoot:
        row = self.connection.execute("SELECT id, path, name FROM roots WHERE id = ?", (root_id,)).fetchone()
        if row is None:
            raise KeyError(root_id)
        return LibraryRoot(**dict(row))

    def add_root(self, path: str | Path) -> LibraryRoot:
        selected = canonical_root(path)
        if self.db_path.is_relative_to(selected):
            raise ValueError("Index database must be outside the source library")
        for root in self.list_roots():
            existing = Path(root.path)
            if overlaps(selected, existing):
                if os.path.normcase(str(selected)) == os.path.normcase(str(existing)):
                    return root
                raise ValueError(f"Library roots overlap: {selected} and {existing}")
        root = LibraryRoot(uuid.uuid4().hex, str(selected), selected.name)
        with self.connection:
            self.connection.execute("INSERT INTO roots VALUES (?, ?, ?)", (root.id, root.path, root.name))
        return root

    def relocate_root(self, root_id: str, path: str | Path) -> None:
        self._root(root_id)
        selected = canonical_root(path)
        if self.db_path.is_relative_to(selected):
            raise ValueError("Index database must be outside the source library")
        for root in self.list_roots():
            if root.id != root_id and overlaps(selected, Path(root.path)):
                raise ValueError(f"Library roots overlap: {selected} and {root.path}")
        existing = self.connection.execute(
            "SELECT relative_path FROM tracks WHERE root_id = ?", (root_id,)
        ).fetchall()
        if existing and not any(safe_file(selected, selected / row["relative_path"]) for row in existing):
            raise ValueError("New root contains none of the indexed audio files")
        with self.connection:
            self.connection.execute(
                "UPDATE roots SET path = ?, name = ? WHERE id = ?",
                (str(selected), selected.name, root_id),
            )

    def remove_root(self, root_id: str) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM roots WHERE id = ?", (root_id,))

    def _track(self, row: sqlite3.Row, root: Path, check_files=True) -> LocalTrack:
        audio = root / row["relative_path"]
        jacket = root / row["jacket_relative_path"] if row["jacket_relative_path"] else None
        return LocalTrack(
            id=row["id"], root_id=row["root_id"], relative_path=row["relative_path"],
            title=row["title"], artist=row["artist"], version_folder=row["version_folder"],
            variant=row["variant"], audio_path=str(audio),
            jacket_path=str(jacket) if jacket and (not check_files or safe_file(root, jacket)) else "",
            available=bool(row["available"]) and (not check_files or safe_file(root, audio)),
        )

    def list_tracks(self, *, check_files=True) -> list[LocalTrack]:
        rows = self.connection.execute("""
            SELECT tracks.*, roots.path AS root_path FROM tracks
            JOIN roots ON roots.id = tracks.root_id
            ORDER BY roots.name, tracks.version_folder, tracks.title,
                     CASE WHEN lower(tracks.relative_path) LIKE '%/track.mp3' OR lower(tracks.relative_path) = 'track.mp3' THEN 0 ELSE 1 END,
                     tracks.relative_path
        """)
        return [self._track(row, Path(row["root_path"]), check_files) for row in rows]

    def track_counts(self):
        return {row['root_id']: row['count'] for row in self.connection.execute(
            'SELECT root_id, COUNT(*) AS count FROM tracks GROUP BY root_id')}

    def find_audio(self, audio_path):
        """Find one indexed audio without loading/checking the whole library."""
        selected = Path(audio_path).absolute()
        for root in self.list_roots():
            try:
                relative = selected.relative_to(Path(root.path)).as_posix()
            except ValueError:
                continue
            row = self.connection.execute(
                'SELECT id FROM tracks WHERE root_id = ? AND relative_path = ? COLLATE NOCASE',
                (root.id, relative)).fetchone()
            if row:
                return self.get_track(row['id'])
        return None

    def get_track(self, track_id: str) -> LocalTrack | None:
        row = self.connection.execute("""
            SELECT tracks.*, roots.path AS root_path FROM tracks
            JOIN roots ON roots.id = tracks.root_id WHERE tracks.id = ?
        """, (track_id,)).fetchone()
        return self._track(row, Path(row["root_path"])) if row else None

    def set_binding(self, song_id: str, track_id: str) -> None:
        if self.get_track(track_id) is None:
            raise KeyError(track_id)
        with self.connection:
            self.connection.execute("""
                INSERT INTO bindings(song_id, track_id) VALUES (?, ?)
                ON CONFLICT(song_id) DO UPDATE SET track_id = excluded.track_id
            """, (song_id, track_id))

    def get_binding(self, song_id: str) -> str | None:
        row = self.connection.execute(
            "SELECT track_id FROM bindings WHERE song_id = ?", (song_id,)
        ).fetchone()
        return row["track_id"] if row else None

    def clear_binding(self, song_id: str) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM bindings WHERE song_id = ?", (song_id,))
