"""Versioned presets, independent of QConfig and of media tasks."""
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import tempfile
import uuid


@dataclass(frozen=True)
class ExportPreset:
    id: str = ''
    name: str = '自定义'
    original_volume: int = 120
    music_volume: int = 60
    output_dir: str = ''
    filename_template: str = '{video_stem}_synced'
    collision: str = 'number'
    stream_copy: bool = True
    use_gpu: bool = False
    bitrate: str = '10000k'
    open_folder: bool = True
    manual_offset_ms: int | None = None

    def validate(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('预设名称不能为空')
        if not isinstance(self.id, str) or not self.id:
            raise ValueError('预设 ID 不能为空')
        for value in (self.original_volume, self.music_volume):
            if type(value) is not int or not 0 <= value <= 200:
                raise ValueError('音量应为 0–200%')
        if self.manual_offset_ms is not None and (type(self.manual_offset_ms) is not int or not -500 <= self.manual_offset_ms <= 500):
            raise ValueError('手动偏移应在 -500 至 500 ms 之间')
        if self.collision not in ('number', 'ask', 'skip'):
            raise ValueError('未知同名处理策略')
        if self.bitrate not in ('6000k', '10000k', '20000k'):
            raise ValueError('不支持该码率')
        if not isinstance(self.output_dir, str) or not isinstance(self.filename_template, str):
            raise ValueError('目录和模板必须是文本')
        for value in (self.stream_copy, self.use_gpu, self.open_folder):
            if type(value) is not bool:
                raise ValueError('画质和打开目录选项必须是布尔值')
        from export_naming import validate_template
        validate_template(self.filename_template)
        return self


BUILTINS = (
    ExportPreset('builtin:arcade', '街机模式', 120, 70),
    ExportPreset('builtin:mobile', '移动端模式', 200, 50),
    ExportPreset('builtin:desktop', '桌面端模式', 100, 90),
)


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name+'.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class PresetStore:
    def __init__(self, path):
        self.path = Path(path)
        self.custom = []
        self.default_id = ''
        self.quick_ids = [p.id for p in BUILTINS]
        self.error = ''
        if self.path.exists():
            try:
                self.custom, self.default_id, self.quick_ids = self._decode(json.loads(self.path.read_text(encoding='utf-8-sig')))
            except (ValueError, TypeError, KeyError, OSError) as exc:
                self.error = f'预设文件无法读取，原文件保留：{exc}'

    @staticmethod
    def _decode(doc):
        if not isinstance(doc, dict) or doc.get('schema_version') != 1 or not isinstance(doc.get('presets'), list):
            raise ValueError('不支持的预设文件版本')
        values = [ExportPreset(**item).validate() for item in doc['presets']]
        if len({p.id for p in values}) != len(values) or any(p.id.startswith('builtin:') for p in values):
            raise ValueError('重复或保留的预设 ID')
        default = doc.get('default_id', '')
        known_ids = {p.id for p in (*BUILTINS, *values)}
        if not isinstance(default, str) or (default and default not in known_ids):
            raise ValueError('默认预设不存在')
        # Missing means legacy defaults; an explicit empty list is intentional.
        quick = doc.get('quick_ids', [p.id for p in BUILTINS])
        if not isinstance(quick, list) or any(not isinstance(value, str) for value in quick):
            raise ValueError('快捷预设必须是 ID 数组')
        if len(set(quick)) != len(quick) or any(value not in known_ids for value in quick):
            raise ValueError('快捷预设重复或不存在')
        return values, default, quick

    def all(self):
        return [*BUILTINS, *self.custom]

    def get(self, preset_id):
        return next((p for p in self.all() if p.id == preset_id), None)

    def quick_presets(self):
        presets = {p.id: p for p in self.all()}
        return [presets[preset_id] for preset_id in self.quick_ids if preset_id in presets]

    def _write(self, custom, default, quick=None):
        if self.error:
            raise ValueError(self.error + '；请备份并修复该文件后重启。')
        quick = list(self.quick_ids if quick is None else quick)
        atomic_json(self.path, {'schema_version': 1, 'default_id': default, 'quick_ids': quick, 'presets': [asdict(p) for p in custom]})
        self.custom, self.default_id, self.quick_ids = custom, default, quick

    def save(self, preset, *, copy=False):
        if copy or not preset.id or preset.id.startswith('builtin:'):
            preset = replace(preset, id=uuid.uuid4().hex)
        preset.validate()
        self._write([p for p in self.custom if p.id != preset.id] + [preset], self.default_id)
        return preset

    def delete(self, preset_id):
        if preset_id.startswith('builtin:'):
            raise ValueError('内置预设不能删除，可从快捷栏移除')
        self._write([p for p in self.custom if p.id != preset_id],
                    '' if self.default_id == preset_id else self.default_id,
                    [value for value in self.quick_ids if value != preset_id])

    def set_default(self, preset_id):
        if preset_id and not self.get(preset_id):
            raise ValueError('预设不存在')
        self._write(self.custom, preset_id)

    def set_quick(self, preset_id, enabled):
        if not self.get(preset_id):
            raise ValueError('预设不存在')
        if type(enabled) is not bool:
            raise ValueError('快捷选项必须是布尔值')
        quick = list(self.quick_ids)
        if enabled and preset_id not in quick:
            quick.append(preset_id)
        elif not enabled:
            quick = [value for value in quick if value != preset_id]
        self._write(self.custom, self.default_id, quick)

    def move_quick(self, preset_id, direction):
        if type(direction) is not int or direction not in (-1, 1):
            raise ValueError('移动方向必须为 -1 或 1')
        if preset_id not in self.quick_ids:
            raise ValueError('预设不在快捷栏中')
        index = self.quick_ids.index(preset_id)
        target = index + direction
        if not 0 <= target < len(self.quick_ids):
            return
        quick = list(self.quick_ids)
        quick[index], quick[target] = quick[target], quick[index]
        self._write(self.custom, self.default_id, quick)

    def export_file(self, path):
        atomic_json(Path(path), {'schema_version': 1, 'default_id': self.default_id, 'quick_ids': self.quick_ids, 'presets': [asdict(p) for p in self.custom]})

    def import_file(self, path):
        incoming, _, incoming_quick = self._decode(json.loads(Path(path).read_text(encoding='utf-8-sig')))
        # Imports are copies: local edits and defaults are never overwritten.
        copies = [replace(p, id=uuid.uuid4().hex) for p in incoming]
        id_map = {original.id: copied.id for original, copied in zip(incoming, copies)}
        # Only imported customs join the tail; the local builtin selection/order stays intact.
        quick = self.quick_ids + [id_map[value] for value in incoming_quick if value in id_map]
        self._write(self.custom + copies, self.default_id, quick)
        return len(copies)
