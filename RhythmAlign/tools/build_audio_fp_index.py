"""R8 · 建曲库音频指纹索引（后台一次性）。

输出到 data_dir()/recognition/audio_fp_cache/ 与 audio_fp_paths.json。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_paths import data_dir  # noqa: E402
from library import LibraryRepository  # noqa: E402
from recognition import audio_fp  # noqa: E402


def main():
    repo = LibraryRepository(data_dir() / "library.sqlite3")
    tracks = [t for t in repo.list_tracks(check_files=False) if t.audio_path]
    paths = [t.audio_path for t in tracks]
    print(f"音源数：{len(paths)}")

    cache_dir = data_dir() / "recognition" / "audio_fp_cache"
    saved = audio_fp.build_cache(paths, cache_dir,
                                 progress=lambda p, m: print(f"\r{p}% {m}", end="", flush=True))
    print()
    Path(data_dir() / "recognition" / "audio_fp_paths.json").write_text(
        json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    ok = sum(1 for p in saved if p)
    print(f"索引完成：{ok}/{len(saved)} 首 → {cache_dir}")
    repo.close()


if __name__ == "__main__":
    main()
