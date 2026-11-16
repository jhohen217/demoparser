"""Validate fresh local Dockcase scratch outputs without following reparse points."""
from pathlib import Path
import os
from .current_capture_2000938 import destination_dockcase_v1 as io


def fresh_directory(path: Path) -> Path:
    path=Path(path)
    io.require(path.is_absolute() and '..' not in path.parts and path.is_relative_to(io.SCRATCH),
               'Absolute, non-traversing Dockcase scratch output required')
    io.require(not os.path.lexists(path), 'Fresh output directory required')
    parent=io.ordinary_path(path.parent,(io.SCRATCH,))
    io.require(parent.is_dir(), 'Existing ordinary parent directory required')
    io.require(path.parent.resolve(strict=True).is_relative_to(io.SCRATCH.resolve(strict=True)),
               'Resolved output parent escapes Dockcase scratch')
    return path
