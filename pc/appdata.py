import os, sys, shutil, tempfile
from pathlib import Path


def _migrate(base):
    target = base / 'Zhuoban'
    legacy = base / 'RenYuanPet'
    if not target.exists() and legacy.is_dir():
        try:
            legacy.rename(target)
        except OSError:
            try:
                shutil.copytree(legacy, target)
            except OSError:
                target.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    return target


if '--verify-runtime' in sys.argv:
    _test = tempfile.TemporaryDirectory(prefix='zhuoban_test_')
    STATE = Path(_test.name)
else:
    _portable = None
    if getattr(sys, 'frozen', False):
        _candidate = Path(sys.executable).resolve().parent / 'data'
        if _candidate.is_dir():
            _portable = _candidate
    if _portable is not None:
        _portable.mkdir(parents=True, exist_ok=True)
        STATE = _portable
    else:
        STATE = _migrate(Path(os.getenv('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local'))
