"""HLAE raw-pixel consumer configuration; outputs are numeric JSON only.

The executable is selected separately by HLAE's ffmpeg.ini, even for
ffmpegEx. Callers must restore any temporary executable override after
closing their owned client. No visibility or animation pass is implied.
"""
from pathlib import Path
import re

from .current_capture_2000938 import destination_dockcase_v1 as io


def console_command(text):
    # Actual NetCon tests truncated a 260-character settings command to 255.
    # Leave room for framing, and reject before launching a native client.
    if not text or any(c in text for c in '\r\n\x00') or len(text.encode('utf8')) > 250:
        raise ValueError('One console command of at most 250 UTF-8 bytes required')
    return text


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9]{0,23}', value):
        raise ValueError('HLAE stream names must be short and alphanumeric')
    return value


def wrapper_source(names):
    if not names or len(names) > 32 or len(set(names)) != len(names):
        raise ValueError('Distinct bounded numeric output names required')
    for name in names:
        identifier(name)
    # Derive the workspace from this pinned module, not the game's cwd.
    root = Path(__file__).resolve().parents[3]
    return (
        'import os,sys\nfrom pathlib import Path\n'
        "os.environ['OPENBLAS_NUM_THREADS']='1'\n"
        f'sys.path[:0]={[str(root / "DemoWriter"), str(io.SCRATCH / "python-deps-py312-v1")]!r}\n'
        'from tools.upgrader.inmemory_matte_consumer_v1 import main\n'
        'w,h,f,key=sys.argv[1:]\n'
        f'names={list(names)!r}\n'
        "if not key.isdecimal() or not 0<=int(key)<len(names):raise ValueError('Unknown numeric stream route')\n"
        'n=names[int(key)]\n'
        "sys.argv=[sys.argv[0],'--width',w,'--height',h,'--format',f,'--frames','4',"
        "'--out',str(Path(__file__).with_name(n+'-metrics.json'))]\n"
        'raise SystemExit(main())\n'
    )


def stream_commands(kind, name, preset, wrapper, route):
    if kind not in ('normal', 'playersMatte', 'weaponsMatte', 'viewModelMatte'):
        raise ValueError('Reviewed RGBA stream kind required')
    identifier(name)
    identifier(preset)
    wrapper = Path(wrapper)
    if not wrapper.is_absolute() or not wrapper.is_relative_to(io.SCRATCH) or '..' in wrapper.parts:
        raise ValueError('Consumer wrapper must be on Dockcase scratch')
    if any(c in str(wrapper) for c in '\r\n\x00"{}') or type(route) is not int or not 0 <= route < 32:
        raise ValueError('Literal bounded wrapper path and route required')
    options = ('{QUOTE}{FFMPEG_PATH}{QUOTE} -B {QUOTE}' + str(wrapper)
               + '{QUOTE} {WIDTH} {HEIGHT} {PIXEL_FORMAT} ' + str(route))
    return [console_command(command) for command in (
        f'mirv_streams settings add ffmpegEx {preset} ""',
        f'mirv_streams settings edit {preset} options "{options}"',
        f'mirv_streams add {kind} {name}',
        f'mirv_streams edit {name} capture beforeUi',
        f'mirv_streams edit {name} captureType rgba',
        f'mirv_streams edit {name} settings {preset}',
    )]


def entity_witnesses(text, indices):
    """Retain current HLAE handles; server weapon classes may be generic."""
    rows = {}
    for line in text.splitlines():
        match = re.fullmatch(r'\s*(\d+) / (-?\d+) / (.*?) / (.*?) / (.*?) / \[.*\]\s*', line)
        if not match:
            continue
        index, handle = int(match[1]), int(match[2]) & 0xffffffff
        if index not in indices:
            continue
        if index in rows or handle == 0xffffffff or handle & 32767 != index:
            raise ValueError('Ambiguous or inconsistent current HLAE entity handle')
        rows[index] = dict(handle=handle, debug_name=match[3], class_name=match[4], client_class=match[5])
    if set(rows) != set(indices):
        raise ValueError('Current HLAE entity handle witnesses absent')
    return rows
