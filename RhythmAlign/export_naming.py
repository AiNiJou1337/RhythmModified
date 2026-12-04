"""Resolve user naming templates without executing expressions."""
from datetime import datetime
import os
from pathlib import Path
import re
import string

FIELDS = {'title', 'artist', 'video_stem', 'preset', 'date', 'time', 'version_folder',
          'achievement', 'rank', 'clear_badge', 'dx_score', 'result'}
RESERVED = re.compile(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', re.I)


def validate_template(template):
    if not isinstance(template, str) or not template.strip():
        raise ValueError('文件名模板不能为空')
    if '/' in template or '\\' in template or '..' in template:
        raise ValueError('模板只能包含文件名，目录请单独选择')
    try:
        parts = list(string.Formatter().parse(template))
    except ValueError as exc:
        raise ValueError('模板括号不完整') from exc
    for _, field, spec, conversion in parts:
        if field is not None and (field not in FIELDS or spec or conversion):
            raise ValueError(f'不支持的模板变量：{field}')
    return template


def clean_filename(value):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip().rstrip('. ')
    if not value:
        value = 'untitled'
    if RESERVED.match(value):
        value = '_' + value
    return value


def resolve_output(video_path, preset, metadata=None, *, now=None):
    validate_template(preset.filename_template)
    video = Path(video_path).absolute()
    now = now or datetime.now().astimezone()
    metadata = metadata or {}
    fields = {key: str(metadata.get(key, '') or '') for key in
              ('title', 'artist', 'version_folder', 'achievement', 'rank',
               'clear_badge', 'dx_score', 'result')}
    fields.update(video_stem=video.stem, preset=preset.name, date=now.strftime('%Y%m%d'), time=now.strftime('%H%M%S'))
    fields['title'] = fields['title'] or video.stem
    # Normalize substitutions individually so metadata cannot create directories.
    fields = {k: clean_filename(v) if v else '' for k, v in fields.items()}
    stem = clean_filename(preset.filename_template.format_map(fields))
    if stem.lower().endswith('.mp4'):
        stem = stem[:-4]
    directory = Path(preset.output_dir).expanduser() if preset.output_dir.strip() else video.parent
    if not directory.is_absolute():
        raise ValueError('请选择绝对导出目录')
    # Leave space for .mp4 and conflict suffix, measured in Windows UTF-16 units.
    budget = min(180, 235 - len(str(directory).encode('utf-16-le')) // 2)
    if budget < 12:
        raise ValueError('导出目录过长，请选择较短目录')
    while len(stem.encode('utf-16-le')) // 2 > budget:
        stem = stem[:-1]
    target = directory / (stem.rstrip('. ') + '.mp4')
    try:
        if target.resolve() == video.resolve() or (target.exists() and video.exists() and os.path.samefile(target, video)):
            raise ValueError('导出文件不能与源视频相同')
    except OSError:
        pass
    if preset.collision == 'number':
        number = 1
        while target.exists():
            target = directory / f'{stem} ({number}).mp4'
            number += 1
    elif preset.collision == 'skip' and target.exists():
        raise FileExistsError('目标已存在，按预设跳过')
    return target


def validate_destination(target, sources):
    target = Path(target)
    if not target.parent.is_dir():
        raise ValueError('导出目录不存在，请先选择已有目录')
    for source in sources:
        p = Path(source)
        if p.resolve() == target.resolve() or (p.exists() and target.exists() and os.path.samefile(p, target)):
            raise ValueError('导出路径不能覆盖输入素材')
    # Probe only the chosen output directory, never the source files.
    import tempfile
    with tempfile.TemporaryFile(dir=target.parent):
        pass
