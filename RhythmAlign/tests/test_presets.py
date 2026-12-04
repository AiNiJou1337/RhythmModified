from dataclasses import asdict, replace
import json
import pytest
from presets import BUILTINS, PresetStore, ExportPreset


def test_presets_roundtrip_and_copy(tmp_path):
    store = PresetStore(tmp_path/'presets.json')
    p = store.save(ExportPreset(name='我的预设', output_dir=str(tmp_path), filename_template='{title}_{preset}', manual_offset_ms=None))
    store.set_default(p.id)
    restored = PresetStore(store.path)
    assert restored.get(p.id) == p and restored.default_id == p.id
    other = restored.save(replace(p, name='副本'), copy=True)
    assert other.id != p.id
    bundle = tmp_path/'bundle.json'
    store.export_file(bundle)
    assert restored.import_file(bundle) == 1
    assert len(restored.custom) == 3
    restored.delete(p.id)
    assert restored.default_id == ''


def test_invalid_import_and_corrupt_store_are_preserved(tmp_path):
    path = tmp_path/'presets.json'
    path.write_text('{oops')
    store = PresetStore(path)
    with pytest.raises(ValueError):
        store.save(ExportPreset())
    assert path.read_text() == '{oops'
    bad = tmp_path/'bad.json'
    bad.write_text(json.dumps({'schema_version': 9, 'presets': []}))
    valid = PresetStore(tmp_path/'valid.json')
    with pytest.raises(ValueError):
        valid.import_file(bad)
    assert valid.custom == []


@pytest.mark.parametrize('quick', [None, []])
def test_legacy_quick_migration_and_explicit_empty_survive_save(tmp_path, quick):
    path = tmp_path/'presets.json'
    preset = ExportPreset(id='legacy-custom', name='旧预设')
    doc = {'schema_version': 1, 'default_id': preset.id, 'presets': [asdict(preset)]}
    if quick is not None:
        doc['quick_ids'] = quick
    path.write_text(json.dumps(doc), encoding='utf-8')
    store = PresetStore(path)
    expected = [p.id for p in BUILTINS] if quick is None else []
    assert store.error == ''
    assert store.quick_ids == expected
    assert [p.id for p in store.quick_presets()] == expected
    store.save(replace(preset, name='改过的旧预设'))
    restored = PresetStore(path)
    assert restored.quick_ids == expected
    assert restored.default_id == preset.id
    assert json.loads(path.read_text(encoding='utf-8'))['quick_ids'] == expected


def test_quick_add_remove_reorder_and_delete_are_persistent(tmp_path):
    store = PresetStore(tmp_path/'presets.json')
    preset = store.save(ExportPreset(name='自定义快捷'))
    builtin_ids = [p.id for p in BUILTINS]
    store.set_quick(builtin_ids[1], False)
    store.set_quick(preset.id, True)
    store.set_quick(preset.id, True)
    store.move_quick(preset.id, -1)
    store.move_quick(builtin_ids[0], -1)  # Boundary preserves order.
    assert PresetStore(store.path).quick_ids == [builtin_ids[0], preset.id, builtin_ids[2]]
    store.move_quick(preset.id, 1)
    assert [p.id for p in store.quick_presets()] == [builtin_ids[0], builtin_ids[2], preset.id]
    store.set_default(preset.id)
    store.delete(preset.id)
    restored = PresetStore(store.path)
    assert restored.quick_ids == [builtin_ids[0], builtin_ids[2]]
    assert restored.get(preset.id) is None
    assert restored.default_id == ''
    for preset_id in restored.quick_ids[:]:
        restored.set_quick(preset_id, False)
    assert PresetStore(store.path).quick_presets() == []


def test_builtin_edit_creates_copy_and_can_be_removed_from_quick(tmp_path):
    store = PresetStore(tmp_path/'presets.json')
    builtin = BUILTINS[0]
    edited = store.save(replace(builtin, name='我的街机模式', original_volume=80))
    assert edited.id != builtin.id and not edited.id.startswith('builtin:')
    assert store.get(builtin.id) == builtin
    store.set_quick(builtin.id, False)
    store.set_quick(edited.id, True)
    assert builtin.id not in PresetStore(store.path).quick_ids
    assert PresetStore(store.path).get(edited.id) == edited
    with pytest.raises(ValueError):
        store.delete(builtin.id)
    assert store.get(builtin.id) == builtin


def test_import_maps_custom_quick_ids_without_changing_local_selection(tmp_path):
    source = PresetStore(tmp_path/'source.json')
    first = source.save(ExportPreset(name='来源一'))
    second = source.save(ExportPreset(name='来源二'))
    source.set_quick(second.id, True)
    source.set_quick(first.id, True)
    source.set_default(first.id)
    bundle = tmp_path/'bundle.json'
    source.export_file(bundle)
    target = PresetStore(tmp_path/'target.json')
    local = target.save(replace(first, name='本地同 ID'))
    for builtin in BUILTINS:
        target.set_quick(builtin.id, False)
    target.set_quick(local.id, True)
    target.set_default(local.id)
    assert target.import_file(bundle) == 2
    imported = target.custom[1:]
    assert all(p.id not in (first.id, second.id) for p in imported)
    assert target.get(local.id) == local
    restored = PresetStore(target.path)
    assert restored.quick_ids == [local.id, imported[1].id, imported[0].id]
    assert restored.default_id == local.id
    assert [p.name for p in restored.quick_presets()] == ['本地同 ID', '来源二', '来源一']


def test_legacy_import_does_not_restore_locally_removed_builtin_quick(tmp_path):
    bundle = tmp_path/'legacy.json'
    bundle.write_text(json.dumps({'schema_version': 1, 'presets': [asdict(ExportPreset(id='old', name='旧预设'))]}), encoding='utf-8')
    target = PresetStore(tmp_path/'target.json')
    for builtin in BUILTINS:
        target.set_quick(builtin.id, False)
    assert target.import_file(bundle) == 1
    assert PresetStore(target.path).quick_ids == []


@pytest.mark.parametrize('quick', [['missing'], [BUILTINS[0].id, BUILTINS[0].id], 'bad', [42]])
def test_invalid_quick_import_leaves_local_file_unchanged(tmp_path, quick):
    target = PresetStore(tmp_path/'target.json')
    target.set_default(BUILTINS[0].id)
    original = target.path.read_bytes()
    bundle = tmp_path/'invalid.json'
    bundle.write_text(json.dumps({'schema_version': 1, 'presets': [], 'quick_ids': quick}), encoding='utf-8')
    with pytest.raises(ValueError):
        target.import_file(bundle)
    assert target.path.read_bytes() == original
    assert target.custom == []


def test_invalid_quick_actions_preserve_configuration(tmp_path):
    store = PresetStore(tmp_path/'presets.json')
    store.set_default(BUILTINS[0].id)
    original = store.path.read_bytes()
    for action in (lambda: store.set_quick('missing', True),
                   lambda: store.set_quick(BUILTINS[0].id, 1),
                   lambda: store.move_quick('missing', -1),
                   lambda: store.move_quick(BUILTINS[0].id, 0)):
        with pytest.raises(ValueError):
            action()
        assert store.path.read_bytes() == original
