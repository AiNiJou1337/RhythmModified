from dataclasses import replace
from datetime import datetime
import pytest
from export_naming import resolve_output, validate_destination, validate_template
from presets import ExportPreset


def test_unicode_metadata_conflicts_and_input_safety(tmp_path):
    video = tmp_path/'视频.mov'
    video.write_bytes(b'original')
    preset = ExportPreset(output_dir=str(tmp_path), filename_template='{date}_{title}')
    path = resolve_output(video, preset, {'title': 'ウミユリ海底譚'}, now=datetime(2026,10,9))
    assert path.name == '20261009_ウミユリ海底譚.mp4'
    path.write_bytes(b'existing')
    assert resolve_output(video,preset,{'title': 'ウミユリ海底譚'},now=datetime(2026,10,9)).name.endswith(' (1).mp4')
    assert path.read_bytes() == b'existing'
    with pytest.raises(ValueError):
        validate_destination(video, [video])


@pytest.mark.parametrize('template', ['../{title}', '{bad}', '{title.__class__}', '{title!r}', '{title:20}', 'C:\\{title}', '{title'])
def test_invalid_templates(template):
    with pytest.raises(ValueError): validate_template(template)


def test_missing_title_and_reserved_names(tmp_path):
    preset = ExportPreset(output_dir=str(tmp_path),filename_template='{title}')
    assert resolve_output(tmp_path/'input.mov',preset).name == 'input.mp4'
    assert resolve_output(tmp_path/'input.mov',preset,{'title':'CON'}).name == '_CON.mp4'
    assert resolve_output(tmp_path/'input.mov',preset,{'title':'a/b:c'}).name == 'a_b_c.mp4'
    with pytest.raises(ValueError): resolve_output(tmp_path/'same.mp4',preset,{'title':'same'})


def test_result_fields_in_template(tmp_path):
    video = tmp_path / '手元.mp4'
    video.write_bytes(b'x')
    preset = ExportPreset(output_dir=str(tmp_path), filename_template='{video_stem}{title}{result}')
    # 识别成绩字段组合进 result
    meta = {'title': 'ベノム', 'achievement': '100.9551', 'rank': 'SSS+',
            'clear_badge': 'FC+', 'result': '[100.9551 SSS+ FC+]'}
    path = resolve_output(video, preset, meta, now=datetime(2026, 10, 21))
    assert path.name == '手元ベノム[100.9551 SSS+ FC+].mp4'


def test_result_empty_is_clean(tmp_path):
    video = tmp_path / '手元.mp4'
    video.write_bytes(b'x')
    preset = ExportPreset(output_dir=str(tmp_path), filename_template='{video_stem}{title}{result}')
    # 无识别结果时 result 为空，模板干净无多余括号
    path = resolve_output(video, preset, {'title': 'ベノム'}, now=datetime(2026, 10, 21))
    assert path.name == '手元ベノム.mp4'


def test_individual_result_fields(tmp_path):
    video = tmp_path / 'v.mp4'
    video.write_bytes(b'x')
    preset = ExportPreset(output_dir=str(tmp_path), filename_template='{video_stem} {rank}{clear_badge} {achievement}')
    path = resolve_output(video, preset, {'rank': 'SSS+', 'clear_badge': 'AP+', 'achievement': '101.0000'}, now=datetime(2026, 10, 21))
    assert path.name == 'v SSS+AP+ 101.0000.mp4'
