"""Paired schema-guarded reads of an owned actor's active weapon state."""
from pathlib import Path
import math
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, string

PROFILE=Path(__file__).parents[1]/'profiles/weapon_native_state_2000943.json'
FORMATS={'m_iWeaponGameplayAnimState':'I','m_flWeaponGameplayAnimStateTimestamp':'f',
         'm_nDeployTick':'i','m_flWeaponActionPlaybackRate':'f'}


def weapon_state(reader, actor, *, profile_path=PROFILE, schema='native-weapon-state-schema.2000943.v1'):
    cached = getattr(reader, '_weapon_state_fields', None)
    if cached is None or cached[0] != (profile_path, schema):
        ref,profile=io.document(profile_path)
        io.require(profile['schema']==schema and
                   profile['class_name']=='C_CSWeaponBase','Expected weapon schema witness required')
        io.require(profile['client']['sha256']==reader.modules['client.dll']['sha256'],
                   'Native weapon schema belongs to a different client')
        record=reader.client+int(profile['class_record_rva'],16)
        io.require(string(reader,pointer(reader,record+8,1))==profile['class_name'] and
                   number(reader,record+32,'I')==profile['size'] and
                   number(reader,record+36,'H')==profile['field_count'],'Loaded weapon class record differs')
        array=pointer(reader,record+48);offsets={}
        for field in profile['fields']:
            slot=reader.client+int(field['field_record_rva'],16)
            io.require(array<=slot<array+32*profile['field_count'] and (slot-array)%32==0 and
                       string(reader,pointer(reader,slot,1))==field['name'] and
                       number(reader,slot+16,'I')==field['offset'] and
                       0<=field['offset']<=profile['size']-4,'Loaded weapon state field differs')
            offsets[field['name']]=field['offset']
        io.require(set(offsets)==set(FORMATS),'Complete weapon-state field witness required')
        reader._weapon_state_fields=((profile_path,schema),ref,offsets)
    _,ref,offsets=reader._weapon_state_fields
    before=reader.bound_actor(actor['index'],actor['source_wire_handle'])
    io.require(before['active_weapon_full_handle']==actor['active_weapon_full_handle'] and
               before['weapon_entity']==actor['weapon_entity'],'Native weapon state lifetime differs from pose')
    def snapshot():
        return {name:number(reader,before['weapon_entity']+offset,FORMATS[name]) for name,offset in offsets.items()}
    first=snapshot();second=snapshot()
    io.require(all(math.isfinite(v) for v in first.values()),'Nonfinite native weapon state')
    after=reader.bound_actor(actor['index'],actor['source_wire_handle'])
    io.require(first==second and before==after,'Native weapon state changed across paired reads')
    return dict(values=first,profile=ref,two_pass_equal=True,weapon_full_handle=before['active_weapon_full_handle'])
