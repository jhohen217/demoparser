"""Stream identities of bounded generated schedules; ordinary JSON limits stay small."""
import hashlib
import os
from pathlib import Path
import stat
from .current_capture_2000938 import destination_dockcase_v1 as io

MAX_SCHEDULE=256*1024**2


def pin_schedule(path):
    path=Path(path);io.require(path.suffix.lower()=='.json','Generated JSON schedule required')
    io.ordinary_path(path,(io.SCRATCH,));digest=hashlib.sha256();total=0
    with path.open('rb')as stream:
        before=os.fstat(stream.fileno())
        io.require(stat.S_ISREG(before.st_mode)and 0<before.st_size<=MAX_SCHEDULE,'Bounded generated schedule required')
        while total<before.st_size:
            data=stream.read(min(1024**2,before.st_size-total));io.require(data,'Truncated schedule')
            total+=len(data);digest.update(data)
        io.require(not stream.read(1),'Schedule grew')
        after=os.fstat(stream.fileno());current=path.stat()
        io.require(all(getattr(before,k)==getattr(after,k)for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns'))and
            all(getattr(after,k)==getattr(current,k)for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_birthtime_ns')),
            'Held schedule identity changed')
        io.ordinary_path(path,(io.SCRATCH,))
    return dict(path=str(path),bytes=total,sha256=digest.hexdigest().upper())
