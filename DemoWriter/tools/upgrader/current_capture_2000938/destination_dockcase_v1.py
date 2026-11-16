"""Bounded destination readers and explicit historical-reference relocation.

No alias is created, no historical JSON is rewritten, and byte identity does
not admit an old capture plan or prove a current native ABI.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import stat

ROOT = Path(__file__).absolute().parents[4]
GAME = Path('D:/SteamLibrary/steamapps/common/Counter-Strike Global Offensive/game')
BUNDLE = ROOT.parent / '_codex_migration/demo-upgrader-20261028'
LEGACY_SCRATCH = Path(os.environ.get('LOCALAPPDATA', 'C:/Users/josh/AppData/Local')) / 'demo-upgrader'
HISTORICAL_PUBLIC_SCRATCH = Path('C:/Users/Public/demo-upgrader')
SCRATCH = ROOT / '.scratch' / 'demo-upgrader'
MAX_FILE = 64 * 1024**2


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ordinary_path(path, roots):
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts, 'Absolute non-traversing input required')
    require(not str(path).startswith(('\\\\', '//')), 'Local physical input required')
    require(any(path.is_relative_to(Path(root)) for root in roots), 'Outside explicit destination roots')
    for parent in (path, *path.parents):
        info = parent.lstat()
        require(not info.st_file_attributes & 0x400, 'No reparse ancestors: ' + str(parent))
    return path


def opened(path, maximum=MAX_FILE, *, keep=False, roots=None):
    require(type(maximum) is int and 0 < maximum <= MAX_FILE, 'Bounded file read required')
    require(not keep or maximum <= 2*1024**2, 'JSON allocation limited to 2 MiB')
    path = ordinary_path(path, (ROOT, GAME, BUNDLE, SCRATCH, LEGACY_SCRATCH, HISTORICAL_PUBLIC_SCRATCH) if roots is None else roots)
    digest, total, chunks = hashlib.sha256(), 0, []
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= maximum, 'Opened bounded regular file required')
        while total < before.st_size:
            block = stream.read(min(1024**2, before.st_size-total))
            require(bool(block), 'Truncated held input')
            total += len(block)
            digest.update(block)
            if keep:
                chunks.append(block)
        require(not stream.read(1), 'Held input grew')
        after, current = os.fstat(stream.fileno()), path.stat()
        fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
        require(tuple(getattr(before, key) for key in fields) == tuple(getattr(after, key) for key in fields),
                'Held identity changed during read')
        # Windows Python 3.12 fstat reports change time while path stat can
        # report creation time in st_ctime. Compare like fields; birth time
        # remains explicit and the held handle change time stays checked.
        path_fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_birthtime_ns')
        require(tuple(getattr(after, key) for key in path_fields) == tuple(getattr(current, key) for key in path_fields),
                'Held physical path changed during read')
        ordinary_path(path, (ROOT, GAME, BUNDLE, SCRATCH, LEGACY_SCRATCH, HISTORICAL_PUBLIC_SCRATCH) if roots is None else roots)
    return dict(path=str(path), bytes=total, sha256=digest.hexdigest().upper()), b''.join(chunks) if keep else None


def pin(path, maximum=MAX_FILE):
    return opened(path, maximum)[0]


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON key')
        result[key] = value
    return result


def document(path):
    ref, raw = opened(path, 2*1024**2, keep=True)
    value = json.loads(raw, object_pairs_hook=unique_pairs,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))
    return ref, value


def relocated_path(original):
    old = PureWindowsPath(original)
    require(old.is_absolute() and '..' not in old.parts, 'Absolute historical path required')
    mappings = (
        (PureWindowsPath('C:/demoparser'), ROOT),
        (PureWindowsPath('B:/demoparser'), ROOT),
        (PureWindowsPath('B:/_codex_migration/demo-upgrader-20261028'), BUNDLE),
        (PureWindowsPath('D:/December24'), BUNDLE/'portable/drive-D/December24'),
        (PureWindowsPath('C:/Users/JIMMY/tools/ghidra-cs2/data/inputs'), BUNDLE/'portable/analysis/inputs'),
        (PureWindowsPath('C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game'), GAME),
    )
    for source, destination in mappings:
        if old.is_relative_to(source):
            return destination.joinpath(*old.relative_to(source).parts)
    raise ValueError('No explicit relocation mapping: ' + original)


def verify_relocated(ref):
    require(type(ref) is dict and {'path', 'bytes', 'sha256'} <= ref.keys(), 'Pinned historical reference required')
    require(type(ref['bytes']) is int and 0 < ref['bytes'] <= MAX_FILE, 'Bounded historical extent')
    require(type(ref['sha256']) is str and len(ref['sha256']) == 64 and
            all(c in '0123456789ABCDEF' for c in ref['sha256']), 'Exact uppercase SHA256 required')
    current = pin(relocated_path(ref['path']))
    require((current['bytes'], current['sha256']) == (ref['bytes'], ref['sha256']), 'Relocated byte identity differs')
    return dict(original_reference=dict(ref), destination_reference=current,
                bytes_preserved=True, historical_reference_rewritten=False,
                native_plan_admitted=False)
