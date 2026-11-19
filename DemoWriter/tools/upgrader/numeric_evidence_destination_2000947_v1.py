"""Explicit256MiB numeric evidence hashing; original small-document IO stays unchanged."""
import hashlib
import os
from pathlib import Path
import stat
from .current_capture_2000938.destination_dockcase_v1 import (ROOT,GAME,BUNDLE,SCRATCH,LEGACY_SCRATCH,
    HISTORICAL_PUBLIC_SCRATCH,require,ordinary_path,unique_pairs,document)
MAX_FILE=256*1024**2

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
