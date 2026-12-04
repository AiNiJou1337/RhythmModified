"""recognition 包：识别歌曲（视频 → 曲目/成绩）。

模块：
- video：帧加载、上屏条带裁切、稳定帧检测（R1）
- jacket：曲绘 pHash 索引与匹配（R2，辅助）
- ocr：上屏 OCR 与字段规则提取（R3/R4）
- engine：视频 → 曲名候选 + 达成率（离线引擎）
- provider：RecognitionService，封装为 domain_models.RecognitionResult
"""
from typing import Protocol

from domain_models import SongCandidate

__all__ = ["RecognitionProvider", "PLANNED_PROVIDERS", "video", "ocr", "engine", "provider"]


class RecognitionProvider(Protocol):
    name: str
    available: bool

    def recognize(self, video_path: str) -> list[SongCandidate]: ...


PLANNED_PROVIDERS = ('曲名 OCR', '曲绘识别', '音频指纹')

from . import video, ocr, engine, provider  # noqa: E402
