"""R2 · 构建曲库封面 pHash 索引（独立 JSON 缓存，不动 DB）。

用法：
    .venv/Scripts/python.exe tools/build_jacket_index.py
输出到 data_dir()/recognition/jacket_hashes.json。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_paths import data_dir  # noqa: E402
from library import LibraryRepository  # noqa: E402
from recognition import jacket  # noqa: E402


def main():
    repo = LibraryRepository(data_dir() / "library.sqlite3")
    tracks = repo.list_tracks(check_files=False)
    paths = [t.jacket_path for t in tracks if t.jacket_path]
    print(f"封面数：{len(paths)}（共 {len(tracks)} 首曲目）")

    t0 = time.time()
    index = jacket.build_index(paths)
    out = data_dir() / "recognition" / "jacket_hashes.json"
    jacket.save_index(index, out)
    print(f"索引完成：{len(index)} 张，耗时 {time.time() - t0:.1f}s → {out}")
    repo.close()


if __name__ == "__main__":
    main()
