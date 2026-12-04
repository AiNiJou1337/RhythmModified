# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

datas = [
    ('assets', 'assets'),
    ('data', 'data'),
    ('LICENSE', '.'),
    ('UPSTREAM.md', '.'),
    ('locales', 'locales'),
    ('config.json', '.'),
    ('bundled_update.json', '.'),
]
datas += copy_metadata('imageio_ffmpeg')
datas += collect_data_files('certifi')

# rapidocr_onnxruntime：内置 OCR 模型（.onnx/.yaml）与动态加载的子模块（.py）需物理落盘。
# 子模块经 importlib.import_module + sys.path 定位，不进 PYZ，必须作为数据文件复制到包目录。
import rapidocr_onnxruntime
_rp_dir = Path(rapidocr_onnxruntime.__file__).resolve().parent
datas += collect_data_files('rapidocr_onnxruntime')
# 子模块 .py 需按子目录名落盘（PyInstaller 对目录源会拍平，dest 必须带上子目录名）
for _sub in ('ch_ppocr_v2_cls', 'ch_ppocr_v3_det', 'ch_ppocr_v3_rec'):
    datas.append((str(_rp_dir / _sub), f'rapidocr_onnxruntime/{_sub}'))


def _drop_dev_only_data(toc):
    dev_only_markers = (
        'sklearn/datasets/tests/',
    )
    filtered = []
    for entry in toc:
        normalized = '/'.join(str(value).replace('\\', '/') for value in entry[:2]).lower()
        if any(marker in normalized for marker in dev_only_markers):
            continue
        filtered.append(entry)
    return filtered


a = Analysis(
    ['ui_main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    # rapidocr 子模块（ch_ppocr_v2_cls/v3_det/v3_rec）经 importlib.import_module 动态加载，
    # PyInstaller 静态分析看不到它们内部的 import，其依赖会漏打包（已踩坑：pyclipper、shapely、six）。
    # collect_submodules 把子模块本身也纳入静态分析，依赖随分析自动收集，避免逐个补 hiddenimports。
    hiddenimports=collect_submodules('rapidocr_onnxruntime') + ['pyclipper', 'shapely', 'six'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # PySide6: the app is PyQt6-only. Exclude the extraneous Qt bindings
    # so builds stay deterministic on dev machines that happen to have
    # PySide6 installed (PyInstaller aborts on multiple Qt bindings).
    excludes=['pytest', '_pytest', 'PySide6'],
    noarchive=False,
    optimize=0,
)
a.datas = _drop_dev_only_data(a.datas)
a.binaries = _drop_dev_only_data(a.binaries)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='RhythmModified',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/logo.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='RhythmModified',
)
