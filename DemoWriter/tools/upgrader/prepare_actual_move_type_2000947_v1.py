"""Bind the actual-movement-type value setter to installed code and schemas.

This proves the value-selection rule, not the setter's physics side effects or
availability of its private inputs in an older SourceTV recording.
"""
import argparse
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .port.port_client_static import Image, Porter, cfg, row, schema_named


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    parent_ref,parent=document(io.SCRATCH/'actual-versus-network-move-type-2000947-v1.json')
    image=Image(Path(parent['server']['path']),parent['server']['sha256'])
    fields={}
    for key,cls,name,offset in [
        ('network','CBaseEntity','m_MoveType',0x2f3),
        ('actual','CBaseEntity','m_nActualMoveType',0x2f5),
        ('move_done','CBaseEntity','m_flMoveDoneTime',0x318),
        ('scene_parent','CGameSceneNode','m_pParent',0x38),
        ('scene_owner','CGameSceneNode','m_pOwner',0x30),
        ('controller','CBasePlayerPawn','m_hController',0xc98),
        ('noclip','CBasePlayerController','m_bNoClipEnabled',0x718)]:
        matches=[f for f in schema_named(image,cls)['fields']if f['name']==name]
        io.require(len(matches)==1 and matches[0]['offset']==offset,'Exact named setter field required: '+key)
        fields[key]=dict(class_name=cls,**matches[0])
    vtables=Porter(image,image).rtti_find(image,'vtable','.?AVCCSPlayerPawn@@',0,0)
    io.require(len(vtables)==1,'Unique primary pawn RTTI required')
    predicate=image.u64(vtables[0]+0x558)-image.base
    io.require(predicate==0xb56a90 and image.read(predicate,3).hex()=='b001c3','Actual pawn predicate returns true')
    functions={};witnesses=[]
    for name,entry in dict(getter=0x3d61c0,setter=0x3e1f60,parent_owner=0xbfb7a0,controller_noclip=0xb56910,pawn_predicate=predicate).items():
        instructions,external=cfg(image,entry)
        io.require(not external,'Complete setter/helper control flow required')
        functions[name]=dict(entry_rva=hex(entry),instructions=[row(image,i)for i in instructions],external=external)
        witnesses.extend(dict(rva=hex(i.address-image.base),bytes=i.bytes.hex())for i in instructions)
    io.require(image.read(0x3e205e,7).hex()=='4088b3f5020000','Actual type write required')
    witnesses.append(dict(rva=hex(vtables[0]+0x558),bytes=image.read(vtables[0]+0x558,8).hex()))
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase profile required')
    result=dict(schema='actual-move-type-profile.2000947.v1',producer=io.pin(__file__),previous=parent_ref,
        server=parent['server'],fields=fields,functions=functions,witnesses=witnesses,
        primary_pawn_vtable=hex(vtables[0]),pawn_predicate_slot='0x558',
        scene_pointer_offset='0x270',scene_pointer_provenance='Direct setter load; no named CBaseEntity schema field at this offset is asserted.',
        controller_resolution=dict(entity_list_global='0x1f2b378',index_mask='0x7fff',chunk_shift=9,record_bytes=112,exact_handle_offset=16),
        rule='Start with network type. A parent scene with an owner forces0 except type8 or type6 with positive/NaN move-done time. Otherwise a resolved player controller with noclip enabled forces7. Parenting forced0 returns before controller override.',
        private_input_warning='m_bNoClipEnabled and actual type are not in the original pawn/controller network schema. Missing private inputs must not become false.',
        physics_side_effects_ported=False,native_qualified=False,old_source_mapping_qualified=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(profile=io.pin(a.out),witnesses=len(witnesses))))


if __name__=='__main__':main()
