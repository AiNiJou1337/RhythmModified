"""Persistence, incremental scans and source-library safety."""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from library import LibraryRepository, scan_library
import library.scanner as scanner


def make_song(root, relative, title="Metadata Title", artist="Composer", encoding="utf-8-sig"):
    folder = root / relative
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "track.mp3").write_bytes(b"original audio")
    (folder / "maidata.txt").write_text(
        f"&title={title}\n&artist={artist}\n&first=0\n", encoding=encoding
    )
    (folder / "bg.jpg").write_bytes(b"original jacket")
    (folder / "pv.mp4").write_bytes(b"video is not an audio candidate")
    return folder


def snapshot(root):
    return {
        str(path.relative_to(root)): (path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
        for path in root.rglob("*") if path.is_file()
    }


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "Anything"
    root.mkdir()
    with LibraryRepository(tmp_path / "state" / "index.sqlite") as repository:
        entry = repository.add_root(root)
        yield repository, entry, root


def test_metadata_versions_variants_audio_and_readonly(library):
    repository, entry, root = library
    song = make_song(root, "01. Version/Folder Name", title="Different Title")
    (song / "alternate.wav").write_bytes(b"alternate audio")
    make_song(root, "00. UTAGE/[習] Folder", title="[習] Different Title")
    make_song(root, "02. Version/Folder Name", title="Different Title")
    before = snapshot(root)

    report = scan_library(repository, entry.id)
    tracks = repository.list_tracks()

    assert not report.errors and report.scanned == 4 and report.updated == 4
    assert snapshot(root) == before
    assert len({track.id for track in tracks}) == 4
    assert all(track.artist == "Composer" and track.available for track in tracks)
    assert {track.version_folder for track in tracks} == {"00. UTAGE", "01. Version", "02. Version"}
    assert {track.variant for track in tracks} == {"", "[習]"}
    choices = [track for track in tracks if track.version_folder == "01. Version"]
    assert [Path(track.audio_path).name for track in choices] == ["track.mp3", "alternate.wav"]
    assert all(Path(track.jacket_path).name == "bg.jpg" for track in tracks)
    assert all("Folder Name" in track.relative_path for track in choices)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp932"])
def test_metadata_encodings(library, encoding):
    repository, entry, root = library
    make_song(root, "version/directory", title="[習] 海", artist="作曲", encoding=encoding)
    report = scan_library(repository, entry.id)
    assert not report.errors
    track = repository.list_tracks()[0]
    assert (track.title, track.artist, track.variant) == ("[習] 海", "作曲", "[習]")


def test_arbitrary_depth_missing_metadata_and_no_video(library):
    repository, entry, root = library
    song = root / "Loose"
    song.mkdir()
    (song / "mix.ogg").write_bytes(b"ogg")
    (song / "pv.mp4").write_bytes(b"video")
    nested = root / "version/deeper/other"
    nested.mkdir(parents=True)
    (nested / "track.flac").write_bytes(b"flac")
    scan_library(repository, entry.id)
    tracks = repository.list_tracks()
    assert len(tracks) == 2
    assert {track.title for track in tracks} == {"Loose", "other"}
    assert all(not track.artist for track in tracks)
    assert all(not track.jacket_path for track in tracks)


def test_jacket_name_and_extension_variants(library):
    repository, entry, root = library
    for name in ("BG.PNG", "bg.png", "jacket.jpeg", "jacket.webp"):
        folder = make_song(root, f"Version/{name.replace('.', '_')}")
        (folder / "bg.jpg").unlink()
        (folder / name).write_bytes(b"image")
    none = make_song(root, "Version/none")
    (none / "bg.jpg").unlink()
    scan_library(repository, entry.id)
    found = {Path(track.jacket_path).name.lower() for track in repository.list_tracks() if track.jacket_path}
    assert found == {"bg.png", "jacket.jpeg", "jacket.webp"}
    assert all(Path(track.jacket_path).is_file() for track in repository.list_tracks() if track.jacket_path)
    assert not next(track for track in repository.list_tracks() if "none" in track.relative_path).jacket_path


def test_incremental_and_force_reparse_even_with_unchanged_stat(library, monkeypatch):
    repository, entry, root = library
    song = make_song(root, "Version/Song", title="First")
    scan_library(repository, entry.id)
    original = scanner.read_metadata
    calls = []

    def counted(*args):
        calls.append(args[0])
        return original(*args)

    monkeypatch.setattr(scanner, "read_metadata", counted)
    second = scan_library(repository, entry.id)
    assert second.updated == 0 and calls == []
    metadata = song / "maidata.txt"
    old_stat = metadata.stat()
    metadata.write_text(metadata.read_text(encoding="utf-8-sig").replace("First", "Other"), encoding="utf-8-sig")
    os.utime(metadata, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    assert metadata.stat().st_size == old_stat.st_size
    assert scan_library(repository, entry.id).updated == 0
    assert repository.list_tracks()[0].title == "First"
    forced = scan_library(repository, entry.id, force=True)
    assert forced.updated == 1 and len(calls) == 1
    assert repository.list_tracks()[0].title == "Other"
    metadata.write_text("&title=Changed with different size\n&artist=Updated\n", encoding="utf-8")
    assert scan_library(repository, entry.id).updated == 1
    assert repository.list_tracks()[0].artist == "Updated"


def test_binding_persistence_relocation_and_removal(tmp_path):
    root = tmp_path / "Old Root"
    make_song(root, "Version/Song")
    db_path = tmp_path / "index.sqlite"
    with LibraryRepository(db_path) as repository:
        entry = repository.add_root(root)
        scan_library(repository, entry.id)
        track = repository.list_tracks()[0]
        repository.set_binding("dxrating:dsng_1", track.id)
    moved = root.rename(tmp_path / "New Root")
    with LibraryRepository(db_path) as repository:
        assert repository.get_binding("dxrating:dsng_1") == track.id
        assert not repository.get_track(track.id).available
        repository.relocate_root(entry.id, moved)
        assert repository.get_track(track.id).available
        assert Path(repository.get_track(track.id).audio_path).is_relative_to(moved)
        assert scan_library(repository, entry.id).updated == 0
        assert repository.list_tracks()[0].id == track.id
        repository.clear_binding("dxrating:dsng_1")
        assert repository.get_binding("dxrating:dsng_1") is None
        repository.set_binding("dxrating:dsng_1", track.id)
        repository.remove_root(entry.id)
        assert repository.list_roots() == [] and repository.list_tracks() == []
        assert repository.get_binding("dxrating:dsng_1") is None


def test_duplicate_overlapping_roots_and_relocation_validation(library, tmp_path):
    repository, entry, root = library
    song = make_song(root, "Version/Song")
    scan_library(repository, entry.id)
    assert repository.add_root(root / ".").id == entry.id
    for path in (song, root.parent):
        with pytest.raises(ValueError):
            repository.add_root(path)
    other = tmp_path / "Other"
    other.mkdir()
    other_entry = repository.add_root(other)
    with pytest.raises(ValueError):
        repository.relocate_root(entry.id, other)
    empty = tmp_path / "Empty"
    empty.mkdir()
    with pytest.raises(ValueError):
        repository.relocate_root(entry.id, empty)
    assert repository.list_roots() == sorted([entry, other_entry], key=lambda item: (item.name, item.id))


def test_cancelled_scan_keeps_entire_previous_snapshot(library):
    repository, entry, root = library
    removed = make_song(root, "Version/Deleted")
    make_song(root, "Version/Unchanged")
    scan_library(repository, entry.id)
    old = repository.connection.execute("SELECT * FROM tracks ORDER BY id").fetchall()
    (removed / "track.mp3").unlink()
    make_song(root, "Version/Added")
    callbacks = []
    report = scan_library(
        repository, entry.id, cancel=lambda: bool(callbacks),
        progress=lambda count, message: callbacks.append((count, message)),
    )
    assert report.cancelled and report.missing == 0 and report.updated == 0
    assert repository.connection.execute("SELECT * FROM tracks ORDER BY id").fetchall() == old
    success = scan_library(repository, entry.id)
    assert not success.cancelled and success.missing == 1 and success.updated == 1


def test_offline_and_failed_scan_do_not_mark_missing(library, monkeypatch):
    repository, entry, root = library
    song = make_song(root, "Version/Song")
    scan_library(repository, entry.id)
    old = repository.connection.execute("SELECT * FROM tracks").fetchall()

    def denied(_):
        raise PermissionError("simulated directory permission failure")

    with monkeypatch.context() as patch:
        patch.setattr(scanner, "entries_in", denied)
        report = scan_library(repository, entry.id)
    assert report.errors and report.missing == 0
    assert repository.connection.execute("SELECT * FROM tracks").fetchall() == old
    offline = root.rename(root.with_name("Offline"))
    report = scan_library(repository, entry.id)
    assert report.errors and report.missing == 0
    assert not repository.list_tracks()[0].available
    assert repository.connection.execute("SELECT * FROM tracks").fetchall() == old
    offline.rename(root)
    assert repository.list_tracks()[0].available


def test_success_marks_missing_and_recovers_same_id(library):
    repository, entry, root = library
    song = make_song(root, "Version/Song")
    scan_library(repository, entry.id)
    track = repository.list_tracks()[0]
    audio = song / "track.mp3"
    contents = audio.read_bytes()
    audio.unlink()
    assert scan_library(repository, entry.id).missing == 1
    assert not repository.get_track(track.id).available
    assert scan_library(repository, entry.id).missing == 0
    audio.write_bytes(contents)
    assert scan_library(repository, entry.id).updated == 1
    assert repository.get_track(track.id).available


def test_symlink_escape_is_skipped(library, tmp_path):
    repository, entry, root = library
    outside = tmp_path / "Outside"
    make_song(outside, "Song", title="Must not read")
    try:
        (root / "linked").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Current host does not allow symlink creation")
    scan_library(repository, entry.id)
    assert repository.list_tracks() == []
    song = make_song(root, "Version/Song")
    scan_library(repository, entry.id)
    track = repository.list_tracks()[0]
    (song / "track.mp3").unlink()
    (song / "track.mp3").symlink_to(outside / "Song/track.mp3")
    assert not repository.get_track(track.id).available


def test_independent_connections_work_on_background_thread(library):
    repository, entry, root = library
    make_song(root, "Version/Song")

    def worker():
        with LibraryRepository(repository.db_path) as other:
            return scan_library(other, entry.id)

    with ThreadPoolExecutor(max_workers=1) as pool:
        report = pool.submit(worker).result()
    assert report.scanned == 1
    assert len(repository.list_tracks()) == 1


def test_index_cannot_be_inside_source_library(tmp_path):
    source = tmp_path / "Source"
    source.mkdir()
    with LibraryRepository(source / "index.sqlite") as repository:
        with pytest.raises(ValueError, match="outside"):
            repository.add_root(source)
