"""Resolve a followed player's name from its recorded pawn/controller generation."""
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import resident_path
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo


def u32(value):
    io.require(value.startswith('U32(') and value.endswith(')'), 'Recorded U32 handle required')
    return int(value[4:-1])


def resolve(source, pawn, pawn_wire, label, query_path):
    io.require(pin_demo(source['path']) == source and pawn_wire & 0x3fff == pawn,
               'Unchanged original source and exact pawn generation required')
    io.require(query_path.is_absolute() and query_path.is_relative_to(io.SCRATCH)
               and not query_path.exists(), 'Fresh Dockcase temporary name query required')
    io.ordinary_path(query_path.parent, (io.SCRATCH,))
    data = Path(source['path']).read_bytes()
    tools = Toolset()
    created = False

    def fields(entity, serial, cid):
        nonlocal created
        query = dict(queries=[dict(tick=label, entity_id=entity, serial=serial,
                                   class_id=cid, field_paths=[])])
        with query_path.open('w' if created else 'x', encoding='utf8', newline='') as stream:
            created = True
            json.dump(query, stream)
        raw = subprocess.check_output([str(tools.tool('audit-entity-fields')),
                                       source['path'], str(query_path)], timeout=180)
        io.require(len(raw) < 2*1024**2, 'Bounded recorded identity fields required')
        rows = json.loads(raw)
        io.require(rows and all(r['tick'] == label and r['entity_id'] == entity
                   and r['serial'] == serial and r['class_id'] == cid for r in rows),
                   'Exact recorded controller/pawn generation required')
        return rows

    try:
        rows = fields(pawn, pawn_wire >> 14, class_id(data, 'CCSPlayerPawn'))
        path = resident_path(rows, 'm_hController')
        link = [r for r in rows if r['field_path'] == path]
        io.require(len(link) == 1, 'One original pawn-controller handle required')
        handle = u32(link[0]['value'])
        rows = fields(handle & 0x3fff, handle >> 14, class_id(data, 'CCSPlayerController'))
        path = resident_path(rows, 'm_iszPlayerName')
        names = [r for r in rows if r['field_path'] == path]
        io.require(len(names) == 1 and names[0]['schema_type'] == 'char[128]',
                   'One exact recorded player name required')
        value = names[0]['value']
        io.require(value.startswith('String(') and value.endswith(')'), 'Recorded string primitive required')
        name = json.loads(value[7:-1])
        io.require(isinstance(name, str) and 0 < len(name) <= 127
                   and not any(ord(c) < 32 for c in name), 'Bounded literal player name required')
        tools.check_unchanged()
        io.require(pin_demo(source['path']) == source, 'Source changed during name resolution')
        return dict(producer=io.pin(__file__), source=source, pawn=pawn, pawn_wire_handle=pawn_wire,
                    packet_label=label, controller_handle=handle, pawn_controller_field=link[0],
                    recorded_name_field=names[0], name=name, toolset=tools.receipt())
    finally:
        if created:
            io.ordinary_path(query_path, (io.SCRATCH,))
            subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                '$p=$env:SOURCE_NAME_QUERY; $f=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop'],
                env={**os.environ, 'SOURCE_NAME_QUERY': str(query_path)}, capture_output=True, check=True)
