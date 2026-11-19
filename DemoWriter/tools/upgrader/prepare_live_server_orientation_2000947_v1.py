"""Bind live server entity resolution, typed state and fixed moving-yaw step."""
import argparse
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_recoil_evaluator_port_2000947_v1 import SERVER_SHA
from .port.port_client_static import Image,Porter,cfg,row,norm,rip_targets,schema_named


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args(argv)
    hr,historical=io.document(io.ROOT/'DemoWriter/reports/build-transition-2000938-20261029/server-terminal-resolver-code-v1.json')
    old=Image(Path(historical['old_server']['path']),historical['old_server']['sha256'])
    server_path=io.GAME/'csgo/bin/win64/server.dll';server_ref=io.pin(server_path);server=Image(server_path,SERVER_SHA)
    mapping=Porter(old,server).port_instruction(historical['old_rva']);entry=mapping.get('new')
    io.require(entry is not None,'Unique complete historical entity resolver mapping required')
    a,ae=cfg(old,historical['old_rva']);b,be=cfg(server,entry)
    io.require(not ae and not be and len(a)==len(b)==31 and all(norm(old,x)==norm(server,y)for x,y in zip(a,b,strict=True)),
               'Complete server resolver CFG must match, not just a short signature')
    global_rows=[row(server,i)for i in b if rip_targets(server,i)]
    io.require(len(global_rows)==1 and global_rows[0]['bytes']=='488b15efbf2a01','Exact entity-list consumer required')
    chunks=int(global_rows[0]['rip_rvas'][0],16)
    functions={};witnesses=[dict(rva=hex(entry),bytes=server.read(entry,83).hex())]
    for name,address in dict(world_tick=0x921aa0,fixed_step=0x305440,moving_yaw=0xa75270).items():
        instructions,external=cfg(server,address);io.require(not external,'Complete live clock/primitive CFG required')
        functions[name]=[row(server,i)for i in instructions]
        witnesses.extend(dict(rva=hex(i.address-server.base),bytes=i.bytes.hex())for i in instructions)
    io.require(functions['fixed_step'][0]['rip_rvas']==['0x1775c0c']and server.read(0x1775c0c,4).hex()=='0000803c',
               'Actual fixed1/64s primitive step required')
    schemas={name:schema_named(server,name)for name in('CBaseEntity','CBasePlayerPawn','CCSPlayerPawn','CCSPlayerController','CCSPlayer_MovementServices','CCSPlayerAnimationState','CGameSceneNode')}
    def field(cls,name):return next(f for f in schemas[cls]['fields']if f['name']==name)
    wanted=dict(movement=('CBasePlayerPawn','m_pMovementServices'),controller=('CBasePlayerPawn','m_hController'),
                controller_pawn=('CCSPlayerController','m_hPlayerPawn'),eye=('CCSPlayerPawn','m_angEyeAngles'),
                health=('CBaseEntity','m_iHealth'),flags=('CBaseEntity','m_fFlags'),simulation_tick=('CBaseEntity','m_nSimulationTick'),
                animation=('CCSPlayer_MovementServices','m_AnimationState'))
    fields={key:dict(class_name=cls,**field(cls,name))for key,(cls,name)in wanted.items()}
    io.require(fields['movement']['offset']==0xb50 and fields['animation']['offset']==0x310 and schemas['CCSPlayerAnimationState']['size']==0xe0,'Exact server animation owner layout required')
    setter,external=cfg(server,0x3e6d70);io.require(not external,'Complete server scene consumer required')
    site=next(i for i in setter if i.address-server.base==0x3e6d79);io.require(site.bytes.hex()=='488b8970020000','Named scene setter owner load required')
    witnesses.append(dict(rva='0x3e6d79',bytes=site.bytes.hex()))
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase live profile required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='live-server-orientation-profile.2000947.v1',producer=io.pin(__file__),server=server_ref,historical_resolver=hr,
                resolver_mapping=mapping,resolver_instructions=[row(server,i)for i in b],chunks_global_rva=chunks,
                globals_slot_rva=0x1e1a590,globals_tick_offset=0x44,fixed_step_rva=0x1775c0c,fixed_step_seconds=1/64,
                fields=fields,schemas=schemas,scene_in_entity=0x270,scene_owner_offset=0x30,scene_absolute_angles=0xd4,
                functions=functions,witnesses=witnesses,static_only=True,server_live_identity_qualified=False,conversion_qualified=False)
    io.require(io.pin(server_path)==server_ref,'Server image changed')
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(profile=io.pin(args.out),chunks=hex(chunks),fixed_step=1/64)))


if __name__=='__main__':main()
