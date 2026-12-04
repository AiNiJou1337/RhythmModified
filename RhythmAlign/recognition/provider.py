"""R5 · RecognitionProvider 实现（draft → 首个可用实现）。

把 engine 的识别结果封装为 domain_models.RecognitionResult，并把曲名候选
映射到本地音源（复用 MusicSelectionService 的候选逻辑）。识别失败返回空结果。
"""
from __future__ import annotations

from domain_models import RecognitionResult
from . import engine

# 音频指纹兜底：曲名 OCR 对日文假名/艺术字不可靠，音频指纹从视频声道匹配
# 曲库原曲作为决定性来源。此前"退化"实为 build_cache 全局排序打乱 indptr
# 的 bug（已修复），现重新启用。
AUDIO_FP_ENABLED = True


class RecognitionService:
    name = "曲名OCR+曲绘(辅助)"
    available = True

    def __init__(self, repository, catalog):
        self.repository = repository
        self.catalog = catalog

    def recognize(self, video_path: str, jp_model: str = "",
                  progress=None, workdir=None) -> RecognitionResult:
        # 音频指纹索引（若已建）
        audio_cache_dir = None
        audio_track_paths = None
        if AUDIO_FP_ENABLED:
            try:
                import json
                from pathlib import Path
                from app_paths import data_dir
                cache_dir = Path(data_dir()) / "recognition" / "audio_fp_cache"
                paths_file = Path(data_dir()) / "recognition" / "audio_fp_paths.json"
                if cache_dir.is_dir() and paths_file.is_file():
                    audio_cache_dir = str(cache_dir)
                    audio_track_paths = json.loads(paths_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        raw = engine.recognize(video_path, self.catalog, jp_model=jp_model,
                               progress=progress, workdir=workdir,
                               audio_cache_dir=audio_cache_dir,
                               audio_track_paths=audio_track_paths)
        title = raw.get("title_guess") or ""
        candidates = ()
        if title:
            try:
                from music_selection import MusicSelectionService
                service = MusicSelectionService(self.repository, self.catalog)
                found = list(service.search(title, limit=5))
                # catalog 默认按配信日排序，模糊匹配可能排在精确匹配前；
                # 按曲名与识别结果的质量重排（精确 > 互含 > 模糊）。
                found.sort(key=lambda c: (engine.match_score(c.title, title), c.title))
                candidates = tuple(found)
            except Exception:
                candidates = ()
        confidence = 0.8 if title else 0.0
        return RecognitionResult(
            video_path=raw["video_path"],
            title_guess=title,
            candidates=candidates,
            achievement=raw.get("achievement") or "",
            track=raw.get("track") or "",
            rank=raw.get("rank") or "",
            clear_badge=raw.get("clear_badge") or "",
            confidence=confidence,
        )
