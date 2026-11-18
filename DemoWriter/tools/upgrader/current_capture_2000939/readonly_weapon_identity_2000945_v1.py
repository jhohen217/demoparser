"""Paired schema-witnessed item identity of a bound actor's active weapon."""
import math
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,string

PROFILE=Path(__file__).parents[1]/'profiles/weapon_identity_2000945.json'
REQUIRED={'C_BaseEntity':{'m_nSubclassID'},'C_EconEntity':{'m_bAttributesInitialized','m_AttributeManager',
          'm_nFallbackPaintKit','m_nFallbackSeed','m_flFallbackWear','m_nFallbackStatTrak'},
          'C_AttributeContainer':{'m_Item'},'C_EconItemView':{'m_iItemDefinitionIndex','m_bInitialized'}}


def identity_offsets(reader):
    if hasattr(reader,'_weapon_identity_fields'):return reader._weapon_identity_fields
    ref,profile=io.document(PROFILE)
    io.require(profile['schema']=='native-weapon-identity-schema.2000945.v1' and
               profile['client']['sha256']==reader.modules['client.dll']['sha256'] and
               set(profile['classes'])==set(REQUIRED),'Current complete item identity profile required')
    offsets={}
    for name,fields in REQUIRED.items():
        cls=profile['classes'][name];record=reader.client+int(cls['class_record_rva'],16)
        io.require(string(reader,pointer(reader,record+8,1))==name and number(reader,record+32,'I')==cls['size'] and
                   number(reader,record+36,'H')==cls['field_count'],'Loaded item identity class differs')
        array=pointer(reader,record+48);selected={}
        for field in cls['fields']:
            slot=reader.client+int(field['field_record_rva'],16)
            io.require(array<=slot<array+32*cls['field_count'] and (slot-array)%32==0 and
                       string(reader,pointer(reader,slot,1))==field['name'] and number(reader,slot+16,'I')==field['offset'] and
                       0<=field['offset']<cls['size'],'Loaded item identity field differs')
            io.require(field['name'] not in selected,'Duplicate item identity field')
            selected[field['name']]=field['offset']
        io.require(set(selected)==fields,'Complete item identity fields required')
        offsets[name]=selected
    reader._weapon_identity_fields=(ref,offsets)
    return ref,offsets


def weapon_identity(reader,actor):
    ref,offsets=identity_offsets(reader)
    before=reader.bound_actor(actor['index'],actor['source_wire_handle'])
    io.require(before['active_weapon_full_handle']==actor['active_weapon_full_handle'] and
               before['weapon_entity']==actor['weapon_entity'],'Weapon identity lifetime differs from pose')
    entity=before['weapon_entity'];econ=offsets['C_EconEntity']
    item=entity+econ['m_AttributeManager']+offsets['C_AttributeContainer']['m_Item']
    def take():
        values=dict(m_iItemDefinitionIndex=number(reader,item+offsets['C_EconItemView']['m_iItemDefinitionIndex'],'H'),
                    m_nSubclassID=number(reader,entity+offsets['C_BaseEntity']['m_nSubclassID'],'I'),
                    item_initialized=bool(number(reader,item+offsets['C_EconItemView']['m_bInitialized'],'B')),
                    attributes_initialized=bool(number(reader,entity+econ['m_bAttributesInitialized'],'B')))
        for name in ['m_nFallbackPaintKit','m_nFallbackSeed','m_flFallbackWear','m_nFallbackStatTrak']:
            values[name]=number(reader,entity+econ[name],'f' if name=='m_flFallbackWear' else 'i')
        io.require(math.isfinite(values['m_flFallbackWear']),'Nonfinite fallback wear')
        return values
    first=take();second=take();after=reader.bound_actor(actor['index'],actor['source_wire_handle'])
    io.require(first==second and before==after,'Weapon identity changed across paired reads')
    return dict(profile=ref,values=first,two_pass_equal=True,weapon_full_handle=before['active_weapon_full_handle'])
