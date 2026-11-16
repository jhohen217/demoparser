"""Loaded-schema witnesses for explicit pawn-arm and weapon-HUD handles."""
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,string,resolve
from .readonly_scene_owner_2000943_v1 import scene_owner,CLIENT_SHA,CHUNKS

PROFILE=Path(__file__).parents[1]/'profiles/hud_links_2000943.json'
FIELDS={'C_CSPlayerPawn':'m_hHudModelArms','C_EconEntity':'m_hViewmodelAttachment'}


def link_offsets(reader):
    if hasattr(reader,'_hud_link_fields'):return reader._hud_link_fields
    ref,profile=io.document(PROFILE)
    io.require(profile['schema']=='current-hud-model-handle-fields.2000943.v1' and
               profile['client_sha256']==CLIENT_SHA==reader.modules['client.dll']['sha256'] and
               set(profile['classes'])==set(FIELDS),'Current complete HUD link profile required')
    offsets={}
    for name,field_name in FIELDS.items():
        cls=profile['classes'][name];record=reader.client+int(cls['class_record_rva'],16)
        io.require(string(reader,pointer(reader,record+8,1))==name and number(reader,record+32,'I')==cls['size'] and
                   number(reader,record+36,'H')==cls['field_count'],'Loaded HUD link class differs')
        io.require(len(cls['fields'])==1 and cls['fields'][0]['name']==field_name,'One exact HUD handle field required')
        field=cls['fields'][0];array=pointer(reader,record+48);slot=reader.client+int(field['field_record_rva'],16)
        io.require(array<=slot<array+32*cls['field_count'] and (slot-array)%32==0 and
                   string(reader,pointer(reader,slot,1))==field_name and number(reader,slot+16,'I')==field['offset'] and
                   0<=field['offset']<=cls['size']-4,'Loaded HUD handle field differs')
        offsets[field_name]=field['offset']
    reader._hud_link_fields=(ref,offsets)
    return ref,offsets


def hud_links(reader,actor,strict=True):
    ref,offsets=link_offsets(reader);chunks=pointer(reader,reader.client+CHUNKS);result={};raw=[];errors=[]
    for role,entity,field,expected in (
            ('hud_arms',actor['pawn_entity'],'m_hHudModelArms','.?AVC_CS2HudModelArms@@'),
            ('hud_weapon',actor['weapon_entity'],'m_hViewmodelAttachment','.?AVC_CS2HudModelWeapon@@')):
        full=number(reader,entity+offsets[field],'I')
        raw.append(dict(role=role,field=field,source_entity=entity,offset=offsets[field],full_handle=full))
        try:
            target,record=resolve(reader,chunks,full);identity=scene_owner(reader,target)
            io.require(identity['full_handle']==full and identity['record']==record and identity['rtti']['type_name']==expected,
                       'Explicit HUD handle generation/type differs')
            result[role]=dict(entity=target,identity=identity,field=field,source_entity=entity,offset=offsets[field])
        except (ValueError,OSError) as error:
            if strict:raise
            errors.append(dict(role=role,field=field,full_handle=full,error=str(error)))
    return dict(profile=ref,models=result,raw_handles=raw,errors=errors)
