"""Bind the one-shot animation byte to jump writers, preserving the old label failure."""
import argparse
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .port.port_client_static import Image,cfg,row,schema_named


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    br,base=document(io.SCRATCH/'server-body-yaw-static-2000947-v1.json');image=Image(Path(base['server']['path']),base['server']['sha256'])
    movement=schema_named(image,'CCSPlayer_MovementServices');field=next(v for v in movement['fields']if v['name']=='m_AnimationState')
    io.require(field['offset']==0x310 and 0x310+0x58==0x368,'Typed movement-state alias required')
    functions=[]
    for entry,writer in((0xab6164,0xab6304),(0xae05b3,0xae05f2)):
        ins,external=cfg(image,entry);decoded={i.address-image.base:i for i in ins}
        io.require(writer in decoded and decoded[writer].bytes.hex()=='c6806803000001','Actual movement-state pulse writer required')
        functions.append(dict(entry_rva=hex(entry),writer_rva=hex(writer),instructions=[row(image,i)for i in ins],external=external))
    io.require(image.read(0x1780528,12)==b'player_jump\x00','First writer belongs to the player_jump event path')
    io.require(image.read(0xa971ce,5).hex()=='e994000000'and image.read(0xa9728e,4).hex()=='c6435800',
        'Pulse consumer joins the common updater and clears the byte')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase pulse proof required')
    doc=dict(schema='air-action-pulse-profile.2000947.v1',producer=io.pin(__file__),base_proof=br,server=base['server'],movement_state_field=field,
        functions=functions,event_name=dict(rva='0x1780528',value='player_jump'),state_byte_offset=0x58,movement_byte_offset=0x368,
        conclusion='The byte is written by accepted-jump paths and cleared by the body updater. Treating the previous post-update zero as current initialization input misses jump action1; no constructor/initialization-only meaning is proved.',
        source_event_timing_qualified=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(profile=io.pin(a.out),jump_writers=2)))


if __name__=='__main__':main()
