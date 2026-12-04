"""Keep application state outside the original app and chart libraries."""
import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get('RHYTHMMODIFIED_DATA_DIR')
    if override:
        path = Path(override)
    else:
        base = Path(os.environ.get('APPDATA', Path.home())) if os.name == 'nt' else Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
        path = base / 'RhythmModified'
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_library_candidates() -> list[Path]:
    base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    return list(dict.fromkeys(p for root in (base, base.parent, base.parent.parent) for p in (root / 'MaimaiChart', root / 'CIRCLE') if p.is_dir()))
