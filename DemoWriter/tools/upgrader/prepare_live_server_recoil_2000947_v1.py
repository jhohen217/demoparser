"""Bind current server recoil bases, owner-world clock and GameRules pause path."""
import argparse
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .port.port_client_static import Image,Porter,cfg,row,schema_named
from .audit_recoil_evaluator_port_2000947_v1 import SERVER_SHA

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase profile required');io.ordinary_path(a.out.parent,(io.SCRATCH,))
    sr=io.pin(io.GAME/'csgo/bin/win64/server.dll');im=Image(Path(sr['path']),SERVER_SHA)
    pr,port=io.document(io.SCRATCH/'recoil-evaluator-port-static-2000947-v1.json')
    orientation_ref,orientation=io.document(io.SCRATCH/'live-server-orientation-profile-2000947-v1.json')
    io.require(orientation['server']==sr and (port['server']['bytes'],port['server']['sha256'])==(sr['bytes'],sr['sha256'])
        and port['server_getter_advances_world_tick_by_one'],'Exact existing server proof byte identities required')
    porter=Porter(im,im);rules=porter.rtti_find(im,'vtable','.?AVCCSGameRules@@',0,0)
    io.require(len(rules)==1 and rules[0]==0x18b4ec0 and im.u64(rules[0]+0x370)-im.base==0xdd9e40,'Actual primary GameRules clock vtable required')
    damage=porter.rtti_find(im,'vtable','.?AVCCSPlayer_DamageReactServices@@',0,0)
    punch=porter.rtti_find(im,'vtable','.?AVCCSPlayer_AimPunchServices@@',0,0)
    io.require(len(damage)==len(punch)==1,'Unique primary server service RTTI required')
    functions={};witnesses=[]
    for name,entry in dict(world_zero_dispatch=0xddbb00,rules_pause=0xdd9e40,normalize_time=0x13a9650).items():
        ins,external=cfg(im,entry);io.require(not external,'Complete server clock function required')
        functions[name]=dict(entry_rva=hex(entry),instructions=[row(im,i)for i in ins])
    for function in [*port['server_functions'].values(),*functions.values()]:
        for ins in function['instructions']:
            raw=bytes.fromhex(ins['bytes']);io.require(im.read(int(ins['rva'],16),len(raw))==raw,'Saved server code differs')
            witnesses.append(dict(rva=ins['rva'],bytes=ins['bytes']))
    schema=schema_named(im,'CCSPlayer_AimPunchServices');io.require(schema==port['server_service_schema'],'Exact punch service schema required')
    pawn_fields={f['name']:f for f in orientation['schemas']['CCSPlayerPawn']['fields']}
    io.require(pawn_fields['m_pAimPunchServices']['offset']==0xe50 and pawn_fields['m_pDamageReactServices']['offset']==0xe60,'Actual pawn services differ')
    result=dict(schema='live-server-recoil-profile.2000947.v1',producer=io.pin(__file__),server=sr,static_port=pr,orientation_profile=orientation_ref,
        service_schema=schema,pawn_service_fields={n:pawn_fields[n]for n in('m_pAimPunchServices','m_pDamageReactServices')},
        primary_vtables=dict(rules=rules[0],damage=damage[0],punch=punch[0]),rules_clock_method=0xdd9e40,rules_clock_slot=0x370,
        rules_global=0x219e6f0,rules_fields=dict(total_paused_ticks=0xc0,pause_start_tick=0xc4,game_paused=0xc8),
        globals_slot=0x1e1a590,global_tick=0x44,global_fraction=0x50,service_owner=0x38,identity_world=0x38,
        damage_bypass_member=0x50,damage_bypass_width=4,functions=functions,witnesses=witnesses,
        no_function_calls=True,static_only=True,source_recoil_mapping_qualified=False,conversion_qualified=False)
    io.require(io.pin(sr['path'])==sr,'Static image changed')
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(profile=io.pin(a.out),vtables=result['primary_vtables'])))

if __name__=='__main__':main()
