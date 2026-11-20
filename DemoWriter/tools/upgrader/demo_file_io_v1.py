"""Explicit large-DEMO IO; ordinary tool/JSON readers keep their smaller limits."""
import hashlib
import os
from pathlib import Path
import stat

from .current_capture_2000938 import destination_dockcase_v1 as io

MAX_DEMO=2*1024**3


def pin_demo(path,maximum=MAX_DEMO):
    path=Path(path)
    io.require(path.suffix.lower()=='.dem' and type(maximum) is int and 0<maximum<=MAX_DEMO,
               'Bounded DEMO file required')
    return pin_large_file(path,maximum,kind='DEMO')


def pin_large_file(path,maximum,*,kind='regular file'):
    io.require(type(maximum) is int and 0<maximum<=MAX_DEMO,'Bounded streamed file required')
    roots=(io.ROOT,io.GAME,io.BUNDLE,io.SCRATCH,io.LEGACY_SCRATCH,io.HISTORICAL_PUBLIC_SCRATCH)
    path=io.ordinary_path(path,roots);digest=hashlib.sha256();total=0
    with path.open('rb') as stream:
        before=os.fstat(stream.fileno())
        io.require(stat.S_ISREG(before.st_mode) and 0<before.st_size<=maximum,f'Opened bounded {kind} required')
        while total<before.st_size:
            block=stream.read(min(1024**2,before.st_size-total))
            io.require(block,'Truncated DEMO input');total+=len(block);digest.update(block)
        io.require(not stream.read(1),'DEMO input grew')
        after=os.fstat(stream.fileno());current=path.stat()
        held=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns')
        physical=('st_dev','st_ino','st_size','st_mtime_ns','st_birthtime_ns')
        io.require(all(getattr(before,k)==getattr(after,k) for k in held) and
                   all(getattr(after,k)==getattr(current,k) for k in physical),'DEMO identity changed during read')
        io.ordinary_path(path,roots)
    return dict(path=str(path),bytes=total,sha256=digest.hexdigest().upper())


def read_demo(path):
    ref=pin_demo(path)
    with Path(ref['path']).open('rb') as stream:data=stream.read(ref['bytes']+1)
    io.require(len(data)==ref['bytes'] and hashlib.sha256(data).hexdigest().upper()==ref['sha256'] and
               pin_demo(path)==ref,'DEMO input changed during bounded allocation')
    return data
