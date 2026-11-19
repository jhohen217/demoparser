"""Bind complete stationary branch code, constants, and named weapon-state input."""
import argparse
import json
from pathlib import Path
import struct
import pefile
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .port.port_client_static import Image,cfg,row,rip_targets,schema_named


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase profile required')
    ref,base=document(io.SCRATCH/'server-body-yaw-static-2000947-v1.json')
    server=Image(Path(base['server']['path']),base['server']['sha256']);functions={};witnesses=[];seen=set()
    for name,address in dict(updater=0xa96f20,idle=0xa75970,plant=0xa75d10,turn=0xa75f90,
        begin_turn=0xa75220,normalize=0x1fcfb0,normalize_floor=0x16b5434,body_tick=0xc9eef0,
        fixed_step=0x305440,post_update=0xa75350,prepare_motion=0xa91cb0,prepare_weapon=0xa6a810).items():
        ins,external=cfg(server,address);functions[name]=dict(entry_rva=hex(address),instructions=[row(server,i)for i in ins],external=external)
        for i in ins:
            rva=i.address-server.base
            if rva not in seen:witnesses.append(dict(rva=hex(rva),bytes=i.bytes.hex()));seen.add(rva)
    constants={}
    for address in (0x1775c2c,0x1794cb8,0x178c8cc,0x178c8dc,0x177142c,0x1775c30,0x17b0658,0x17a33cc,0x179ddd0,0x1775c0c,0x1775c34,0x17ac8b0,0x178c89c):
        raw=server.read(address,4);constants[hex(address)]=dict(raw=raw.hex(),value=struct.unpack('<f',raw)[0]);witnesses.append(dict(rva=hex(address),bytes=raw.hex()))
    io.require([constants[hex(v)]['value']for v in(0x1775c2c,0x1794cb8,0x178c8cc,0x178c8dc,0x1775c30,0x17b0658,0x17a33cc)]==[10.,5.,30.,45.,16.,12.,47.],
        'All stationary thresholds/turn durations required')
    weapon=schema_named(server,'CCSWeaponBase');field=next(v for v in weapon['fields']if v['name']=='m_iWeaponGameplayAnimState')
    io.require(field['offset']==0xefc,'Actual word comparison is weapon gameplay state, not item definition')
    server.pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
    cosine=[dict(module=m.dll.decode(),symbol=e.name.decode(),iat_rva=hex(e.address-server.base))for m in server.pe.DIRECTORY_ENTRY_IMPORT for e in m.imports if e.address-server.base==0x175c118]
    io.require(cosine==[dict(module='tier0.dll',symbol='V_cosf',iat_rva='0x175c118')],'Exact plant-curve cosine import required')
    doc=dict(schema='stationary-body-profile.2000947.v1',producer=io.pin(__file__),base_proof=ref,server=base['server'],functions=functions,
        constants=constants,witnesses=witnesses,weapon_state_field=field,cosine_import=cosine,
        weapon_pointer_state_offset=0x50,body_clock='World tick converted with global fraction; nonzero fraction rounds upward. Native comparison admits owner-world0,fraction0,unpaused only.',
        complete_stationary_source_conversion_qualified=False,native_qualified=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(profile=io.pin(a.out),witnesses=len(witnesses),weapon_state=field['name'])))


if __name__=='__main__':main()
