"""Observer-mode names and values witnessed in the installed client enum."""
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,string

IN_EYE=2
CHASE=3
PROFILE=Path(__file__).parents[1]/'profiles/observer_modes_2000947.json'


def require_follow_target(before,after,mode,actor):
    """The selected pawn generation must bracket the complete pose read."""
    for witness in (before,after):
        io.require(witness.get('mode')==mode and
                   witness.get('target_wire_handle')==actor['source_wire_handle'] and
                   witness.get('target_full_handle')==actor['pawn_full_handle'],
                   'Observer target differs from the measured pawn generation')


def validate_observer_modes(reader):
    ref,profile=io.document(PROFILE)
    io.require(profile['schema']=='native-observer-modes.2000947.v1' and
               profile['client']['sha256']==reader.modules['client.dll']['sha256'],'Current observer enum witness required')
    values={}
    for row in profile['entries']:
        slot=reader.client+int(row['record_rva'],16)
        name=reader.client+int(row['name_rva'],16)
        io.require(pointer(reader,slot,1)==name and string(reader,name)==row['name'] and
                   number(reader,slot+8,'q')==row['value'],'Loaded observer enum differs')
        values[row['name']]=row['value']
    io.require(values.get('OBS_MODE_IN_EYE')==IN_EYE and values.get('OBS_MODE_CHASE')==CHASE,
               'Observed camera mode values differ')
    for field in profile['observer_fields']:
        slot=reader.client+int(field['field_record_rva'],16)
        expected={'m_iObserverMode':0x48,'m_hObserverTarget':0x4c}[field['name']]
        io.require(string(reader,pointer(reader,slot,1))==field['name'] and
                   number(reader,slot+16,'I')==field['offset']==expected,'Loaded observer field differs')
    return ref
