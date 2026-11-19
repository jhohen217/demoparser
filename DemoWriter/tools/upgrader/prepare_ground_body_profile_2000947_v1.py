"""Bind all ground branches and independent movement-service intent inputs."""
import argparse
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .port.port_client_static import Image,cfg,row,schema_named


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    sr,stationary=document(io.SCRATCH/'stationary-body-profile-2000947-v1.json')
    image=Image(Path(stationary['server']['path']),stationary['server']['sha256']);functions={};witnesses=[];seen=set()
    for name,entry in dict(start=0xa75130,start_hold=0xa75c60,moving=0xa75b50,plant_hold=0xa75be0,
        begin_plant=0xa75070,select_plant=0xa75790,duck_guard=0xa819b0,zero_vector=0x2d10c0,length2=0x2d1ee0,moving_yaw=0xa75270).items():
        ins,external=cfg(image,entry);functions[name]=dict(entry_rva=hex(entry),instructions=[row(image,i)for i in ins],external=external)
        for i in ins:
            address=i.address-image.base
            if address not in seen:witnesses.append(dict(rva=hex(address),bytes=i.bytes.hex()));seen.add(address)
    data={hex(address):image.read(address,size).hex()for address,size in((0x190fab8,48),(0x190fae8,4),(0x190faa8,9),(0x178c8a4,4),(0x19111bc,4),(0x18d98b0,4))}
    io.require(data['0x190fae8']=='05010703'and data['0x190faa8']=='050403020108070605','Exact cardinal/compass tables required')
    witnesses.extend(dict(rva=address,bytes=raw)for address,raw in data.items())
    fields={}
    for cls,name,key in [('CPlayer_MovementServices','m_flForwardMove','forward'),('CPlayer_MovementServices','m_flLeftMove','left'),('CCSPlayer_MovementServices','m_flDuckAmount','duck')]:
        schema=schema_named(image,cls);field=next(v for v in schema['fields']if v['name']==name);fields[key]=dict(class_name=cls,**field)
    io.require([fields[k]['offset']for k in('forward','left','duck')]==[0x1c0,0x1c4,0x40c],'Exact named intent/duck fields required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase ground profile required')
    doc=dict(schema='ground-body-profile.2000947.v1',producer=io.pin(__file__),stationary_profile=sr,server=stationary['server'],functions=functions,
        fields=fields,constants=data,witnesses=witnesses,intent_state_offset=0x5c,input_compass_offset=0x59,local_velocity_direction_offset=0x90,duck_copy_offset=0xb0,
        source_usercmd_reconstruction_qualified=False,native_qualified=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(profile=io.pin(a.out),witnesses=len(witnesses))))


if __name__=='__main__':main()
