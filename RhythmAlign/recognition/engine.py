"""R3/R4 引擎 · 视频 → 曲名候选 + 达成率（离线，不依赖 UI）。

流程：ffmpeg 抽 head/tail 段帧到临时目录 → 上屏条带 OCR → 噪声过滤 →
catalog 检索按质量排序取曲名候选；tail 段采样扫描达成率（取最大、值域校验）。

仅供 RecognitionProvider 调用；识别失败返回空结果而非抛错。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from . import ocr, video

NOISE_RE = re.compile(
    r"^(?:ver[\.\s]?c?n?|master|expert|advanced|basic|remaster|"
    r"(?:master|expert|advanced|remaster)?\s*大师|标准|等级|"
    r"dx|std|曲目|b-monitor|sub-monitor|double|triple|"
    r"最大同步|最大月步|晨大月步|量大月步|可用点数|达成[率事寒]?|"
    r"[\d\.\s\+%\-/:,ms]+|ainijou?[g@!]*)$",
    re.IGNORECASE,
)
ACHIEVEMENT_RE = re.compile(r"(\d{2,3}\.\d{3,4})")
TRACK_RE = re.compile(r"曲目\s*(\d+)\s*/\s*(\d+)")


def rank_from_achievement(achievement: str) -> str:
    """达成率 → 评级（用户确认：SSS+ 起自 100.5000）。"""
    try:
        v = float(achievement)
    except (TypeError, ValueError):
        return ""
    if v >= 100.5: return "SSS+"
    if v >= 100.0: return "SSS"
    if v >= 99.5: return "SS+"
    if v >= 99.0: return "SS"
    if v >= 98.0: return "S+"
    if v >= 97.0: return "S"
    return ""


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError("未找到 ffmpeg")


def _no_window_kwargs():
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}
    return {}


def probe_duration(ff: str, video: str | Path) -> float:
    proc = subprocess.run([ff, "-i", str(video)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **_no_window_kwargs())
    for line in (proc.stderr or "").splitlines():
        if line.strip().startswith("Duration:"):
            hms = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = hms.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    raise ValueError(f"无法读取时长：{video}")


HEAD_SECONDS = 40.0   # 视频开头固定抽取时长（选曲+游玩开头，含曲名）
TAIL_SECONDS = 40.0   # 视频末尾固定抽取时长（游玩结尾+结算，含达成率终值）


def _extract_head(ff: str, video: str, out: Path, fps: float) -> list[Path]:
    vf = f"scale=iw*0.75:ih*0.75,fps={fps}"
    pattern = out / "head_%06d.jpg"
    subprocess.run([ff, "-v", "error", "-ss", "0", "-t", str(HEAD_SECONDS),
                    "-i", str(video), "-vf", vf, "-q:v", "3", "-y", str(pattern)],
                   check=True, **_no_window_kwargs())
    return sorted(out.glob("head_*.jpg"))


def _extract_tail(ff: str, video: str, out: Path, fps: float) -> list[Path]:
    """从文件末尾回退 TAIL_SECONDS 抽取（-sseof，无需事先知道总时长）。"""
    vf = f"scale=iw*0.75:ih*0.75,fps={fps}"
    pattern = out / "tail_%06d.jpg"
    subprocess.run([ff, "-v", "error", "-sseof", str(-TAIL_SECONDS),
                    "-i", str(video), "-vf", vf, "-q:v", "3", "-y", str(pattern)],
                   check=True, **_no_window_kwargs())
    return sorted(out.glob("tail_*.jpg"))


def _norm(s: str) -> str:
    return "".join(s.lower().split())


def match_score(frag: str, title: str) -> int:
    nf, nt = _norm(frag), _norm(title)
    if nf == nt:
        return 0
    if nf and nt and (nf in nt or nt in nf):
        return 1
    return 2


def title_candidates(fragments: list[str], catalog) -> tuple[str, list]:
    scored = []
    for frag in fragments:
        if len(frag) < 5:
            continue   # 过短片段模糊命中噪声曲名的概率高（如 'er.'→Resolution）
        try:
            hits = catalog.search(frag, limit=1)
        except Exception:
            continue
        if hits:
            scored.append((match_score(frag, hits[0].title), -len(frag), frag, hits[0]))
    scored.sort(key=lambda x: (x[0], x[1]))
    return (scored[0][3].title if scored else ""), [(f, s) for _, _, f, s in scored[:6]]


def scan_achievement(tail_paths: list[Path], engine=None, progress=None):
    """扫描 tail 段，返回 (achievement, track, clear_badge, best_frame_idx)。

    达成率 stride=2 采样（fps4 下每 0.5s 一帧；结算达成率可能只显示约 0.5s，
    stride=4 会跳过）、值域 70~101 取最大；同时捕获圆屏大字
    （FULL COMBO / ALL PERFECT / 全连击）判断 FC/FC+/AP/AP+。
    """
    hits = []
    track = ""
    badge = ""
    best_idx = None
    total = max(1, len(tail_paths))
    for i in range(0, len(tail_paths), 1):
        band = video.top_screen_crop(video.load_image(tail_paths[i]))
        texts = ocr.read_texts(band, engine=engine)
        joined = " ".join(t for t, _, _ in texts)
        m = ACHIEVEMENT_RE.search(joined)
        if m:
            try:
                val = float(m.group(1))
            except ValueError:
                val = None
            if val is not None and 70.0 <= val <= 101.0:
                hits.append((i, m.group(1)))
        if not track:
            tm = TRACK_RE.search(joined)
            if tm:
                track = f"{tm.group(1)}/{tm.group(2)}"
        if progress:
            progress(60 + int(30 * i / total), f'扫描成绩 {i + 1}/{total}')
    if hits:
        best_idx, achievement = max(hits, key=lambda x: float(x[1]))
    else:
        achievement = ""
    # 圆屏大字判定 FC/FC+/AP/AP+：扫描全程取最高等级（丢帧能被更强证据覆盖）
    BADGE_RANK = {"FC": 1, "FC+": 2, "AP": 3, "AP+": 4}
    best_badge = ""
    for i in range(0, len(tail_paths), 4):
        frame = video.load_image(tail_paths[i])
        h, w = frame.shape[:2]
        crop = frame[int(h * 0.28):int(h * 0.98), int(w * 0.08):int(w * 0.92)]
        joined_u = " ".join(t for t, _, _ in ocr.read_texts(crop, engine=engine)).upper()
        cur = ""
        if re.search(r"ALL\s*PERFECT", joined_u):
            cur = "AP+" if re.search(r"PERFECT\s*\+|\+\s*PERFECT", joined_u) else "AP"
        elif re.search(r"FULL|COMBO", joined_u) or re.search(r"全[连連]击", joined_u):
            cur = "FC+" if re.search(r"(?:FULL|COMBO)\s*\+", joined_u) else "FC"
        if cur and BADGE_RANK.get(cur, 0) > BADGE_RANK.get(best_badge, 0):
            best_badge = cur
    badge = best_badge
    # 用户规则：达成率 101.0000（理论值）必为 AP+
    if achievement and float(achievement) >= 101.0:
        badge = "AP+"
    return achievement, track, badge, best_idx


def match_audio(video_path: str, cache_dir, track_paths: list[str],
                top_k: int = 3) -> list[tuple[str, int]]:
    """视频音频 vs 曲库指纹：多段采样（跳过开头设置），取各段最高分合并。

    返回 [(曲库音源路径, 得分)] 降序。
    """
    from . import audio_fp
    best: dict[str, int] = {}
    for start in (15, 30):
        try:
            audio = audio_fp.load_audio(video_path, 30, start)
        except Exception:
            continue
        for path, score in audio_fp.search_cache(audio, cache_dir, track_paths, top_k=top_k):
            best[path] = max(best.get(path, 0), score)
    return sorted(best.items(), key=lambda x: -x[1])[:top_k]


def recognize(video_path: str, catalog, jp_model: str = "",
              workdir: str | Path | None = None, progress=None,
              audio_cache_dir=None, audio_track_paths=None) -> dict:
    """主入口。返回 dict（与 domain_models.RecognitionResult 字段对应）。

    progress: 可选回调 progress(pct: int, message: str)。
    """
    def report(pct, msg):
        if progress:
            try:
                progress(int(pct), msg)
            except Exception:
                pass

    video_path = str(video_path)
    if not Path(video_path).is_file():
        return {"video_path": video_path, "title_guess": "", "achievement": "",
                "track": "", "rank": "", "clear_badge": "",
                "fragments": [], "details": []}
    report(5, "准备识别")
    ff = _ffmpeg()
    base = Path(workdir) if workdir else Path(__file__).resolve().parent.parent / ".runtime" / "recognize"
    out = base / uuid.uuid4().hex
    out.mkdir(parents=True, exist_ok=True)
    engine = ocr.make_engine(jp_model) if jp_model else None
    try:
        # head 段（选曲+游玩开头，含曲名）+ tail 段（末尾，含达成率终值）
        report(10, "抽取开头帧")
        head = _extract_head(ff, video_path, out, 2.0)
        report(30, "抽取结算帧")
        tail = _extract_tail(ff, video_path, out, 4.0)
        # 曲名帧：head 中后部 2 帧 + tail 前/中 3 帧
        picks = []
        if len(head) >= 4:
            picks += [head[len(head) // 3], head[2 * len(head) // 3]]
        if len(tail) >= 8:
            picks += [tail[len(tail) // 8], tail[len(tail) // 4], tail[len(tail) // 2]]
        texts = []
        for p in picks:
            band = video.top_screen_crop(video.load_image(p))
            texts.extend(t for t, c, b in ocr.read_texts(band, engine=engine))
        seen, fragments = set(), []
        for t in texts:
            t = t.strip()
            if len(t) < 2 or NOISE_RE.match(t) or t in seen:
                continue
            seen.add(t)
            fragments.append(t)
        achievement, track, badge, best_idx = scan_achievement(
            tail, engine=engine, progress=progress)
        # 结算帧圆屏文本并入曲名候选池（结算画面曲名优先于游玩小字）
        if best_idx is not None and best_idx < len(tail):
            try:
                frame = video.load_image(tail[best_idx])
                h, w = frame.shape[:2]
                crop = frame[int(h * 0.28):int(h * 0.60), int(w * 0.08):int(w * 0.92)]
                extra = [t.strip() for t, c, b in ocr.read_texts(crop, engine=engine)]
                extra = [t for t in extra if len(t) >= 2 and not NOISE_RE.match(t)]
                fragments = [t for t in extra if t not in fragments] + fragments
            except Exception:
                pass
        report(90, "匹配曲库")
        title_guess, details = title_candidates(fragments, catalog)
        rank = rank_from_achievement(achievement)
        # 音频指纹兜底：曲名 OCR 对斜拍小字不可靠，用视频声道匹配曲库原曲
        if audio_cache_dir and audio_track_paths and Path(audio_cache_dir).is_dir():
            report(93, "音频指纹匹配")
            try:
                hits = match_audio(video_path, audio_cache_dir, audio_track_paths)
                if hits:
                    audio_title = Path(hits[0][0]).parent.name
                    if audio_title:
                        title_guess = audio_title
            except Exception:
                pass
        report(98, "完成")
        return {"video_path": video_path, "title_guess": title_guess,
                "achievement": achievement, "track": track,
                "rank": rank, "clear_badge": badge,
                "fragments": fragments[:12],
                "details": [(f, s.title) for f, s in details[:6]]}
    finally:
        shutil.rmtree(out, ignore_errors=True)
