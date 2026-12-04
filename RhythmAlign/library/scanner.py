"""Read-only filesystem scan; index changes commit only after a complete pass."""

import os
import re
import uuid
from pathlib import Path
from typing import Callable

from domain_models import ScanReport

from .repository import LibraryRepository, is_link, safe_file


AUDIO_SUFFIXES = {".mp3", ".ogg", ".wav", ".flac", ".m4a", ".aac", ".opus"}
JACKET_NAMES = ("bg", "jacket")  # Extension and case vary between chart packs.
JACKET_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
FIELD = re.compile(r"^\s*&(title|artist)\s*=\s*(.*?)\s*$", re.IGNORECASE)
VARIANT = re.compile(r"^\s*(\[[^\]]+\]|【[^】]+】)")


def read_metadata(path: Path, fallback: str) -> tuple[str, str]:
    raw = path.read_bytes()
    encodings = ["utf-8-sig"]
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings.insert(0, "utf-16")
    encodings += ["cp932", "gb18030"]
    for encoding in encodings:
        try:
            decoded = raw.decode(encoding)
            break
        except UnicodeError:
            continue
    else:
        raise UnicodeError(f"Cannot decode metadata: {path}")
    fields = {}
    for line in decoded.splitlines():
        match = FIELD.match(line)
        if match and match.group(1).lower() not in fields:
            fields[match.group(1).lower()] = match.group(2)
    return fields.get("title") or fallback, fields.get("artist") or ""


def find_jacket(files) -> Path | None:
    """Pick the folder's jacket; packs ship bg.jpg, bg.png or jacket.* named variants."""
    images = [path for path in files if path.stem.casefold() in JACKET_NAMES
              and path.suffix.lower() in JACKET_SUFFIXES]
    if not images:
        return None
    return min(images, key=lambda path: (
        JACKET_NAMES.index(path.stem.casefold()),
        JACKET_SUFFIXES.index(path.suffix.lower()),
        path.name.casefold(),
    ))


def entries_in(directory: Path):
    with os.scandir(directory) as iterator:
        for entry in iterator:
            path = Path(entry.path)
            if is_link(path):
                continue
            yield entry, path


def scan_library(repository: LibraryRepository, root_id: str,
                 cancel: Callable[[], bool] = lambda: False,
                 progress: Callable[[int, str], None] = lambda count, message: None,
                 force: bool = False) -> ScanReport:
    report = ScanReport()
    root = repository._root(root_id)
    base = Path(root.path)
    if not base.is_dir() or is_link(base):
        report.errors.append(f"Library root unavailable: {base}")
        return report
    prior = {row["relative_path"]: row for row in repository.connection.execute(
        "SELECT * FROM tracks WHERE root_id = ?", (root_id,)
    )}
    found = []
    stack = [base]
    diagnostic = False
    try:
        while stack:
            if cancel():
                report.cancelled = True
                report.updated = 0
                return report
            directory = stack.pop()
            if is_link(directory) or not directory.resolve(strict=True).is_relative_to(base):
                raise OSError(f"Directory changed during scan: {directory}")
            entries = sorted(entries_in(directory), key=lambda item: item[0].name.casefold())
            folders = []
            files = []
            for entry, path in entries:
                if entry.is_dir(follow_symlinks=False):
                    folders.append(path)
                elif entry.is_file(follow_symlinks=False):
                    files.append(path)
            stack.extend(reversed(folders))
            audio_files = sorted(
                (path for path in files if path.suffix.lower() in AUDIO_SUFFIXES),
                key=lambda path: (path.name.casefold() != "track.mp3", path.name.casefold()),
            )
            if not audio_files:
                continue
            metadata = next((path for path in files if path.name.casefold() == "maidata.txt"), None)
            jacket = find_jacket(files)
            if metadata and not safe_file(base, metadata):
                raise OSError(f"Metadata changed during scan: {metadata}")
            metadata_stat = metadata.stat() if metadata else None
            parts = directory.relative_to(base).parts
            version = parts[0] if len(parts) > 1 else ""
            parsed = None
            for audio in audio_files:
                if cancel():
                    report.cancelled = True
                    report.updated = 0
                    return report
                relative = audio.relative_to(base).as_posix()
                old = prior.get(relative)
                if not safe_file(base, audio):
                    raise OSError(f"Audio changed during scan: {audio}")
                stat = audio.stat()
                signature = (
                    stat.st_mtime_ns, stat.st_size,
                    metadata_stat.st_mtime_ns if metadata_stat else -1,
                    metadata_stat.st_size if metadata_stat else -1,
                )
                unchanged = old and not force and signature == tuple(old[key] for key in (
                    "audio_mtime_ns", "audio_size", "metadata_mtime_ns", "metadata_size"
                ))
                if unchanged:
                    title, artist, variant = old["title"], old["artist"], old["variant"]
                else:
                    if parsed is None:
                        try:
                            parsed = read_metadata(metadata, directory.name) if metadata else (directory.name, "")
                        except UnicodeError as exc:
                            parsed = directory.name, ""
                            report.errors.append(f"{metadata}: {exc}")
                            diagnostic = True
                    title, artist = parsed
                    marker = VARIANT.match(title) or VARIANT.match(directory.name)
                    variant = marker.group(1) if marker else ""
                jacket_relative = jacket.relative_to(base).as_posix() if jacket else ""
                found.append((
                    old["id"] if old else uuid.uuid4().hex, root_id, relative,
                    title, artist, version, variant, jacket_relative, *signature,
                ))
                report.scanned += 1
                if not unchanged or not old or not old["available"] or old["jacket_relative_path"] != jacket_relative:
                    report.updated += 1
                progress(report.scanned, relative)
    except (OSError, ValueError) as exc:
        report.errors.append(str(exc))
        report.updated = 0
        return report
    if cancel():
        report.cancelled = True
        report.updated = 0
        return report
    seen = {item[2] for item in found}
    missing = [relative for relative, old in prior.items()
               if relative not in seen and old["available"]]
    with repository.connection:
        repository.connection.executemany("""
            INSERT INTO tracks(
                id, root_id, relative_path, title, artist, version_folder, variant,
                jacket_relative_path, audio_mtime_ns, audio_size,
                metadata_mtime_ns, metadata_size, available
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(root_id, relative_path) DO UPDATE SET
                title=excluded.title, artist=excluded.artist,
                version_folder=excluded.version_folder, variant=excluded.variant,
                jacket_relative_path=excluded.jacket_relative_path,
                audio_mtime_ns=excluded.audio_mtime_ns, audio_size=excluded.audio_size,
                metadata_mtime_ns=excluded.metadata_mtime_ns,
                metadata_size=excluded.metadata_size, available=1
        """, found)
        if not diagnostic:
            repository.connection.executemany(
                "UPDATE tracks SET available = 0 WHERE root_id = ? AND relative_path = ?",
                ((root_id, relative) for relative in missing),
            )
    report.missing = 0 if diagnostic else len(missing)
    return report
