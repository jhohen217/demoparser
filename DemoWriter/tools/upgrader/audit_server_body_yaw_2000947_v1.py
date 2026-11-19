"""Trace the actual current server body-yaw dispatch and paired moving helper.

The server generates SourceTV recipes; an unused client demo-playback state
cannot supply its inputs. This is a static binding, not live server evidence.
"""
import argparse
import collections
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_native_aim_parameter_writer_2000947_v1 import CLIENT_SHA
from .audit_recoil_evaluator_port_2000947_v1 import SERVER_SHA
from .port.port_client_static import Image,cfg,row,norm,schema_named,rip_targets


def inspect(client,server):
    left=Image(client,CLIENT_SHA);right=Image(server,SERVER_SHA)
    updater,external=cfg(right,0xa96f20);io.require(external==['indirect@0xa9722b'],'Expected server updater dispatch required')
    decoded={i.address-right.base:i for i in updater};functions={};dispatch=[];queue=collections.deque()
    targets=struct.unpack('<6I',right.read(0xa972bc,24));io.require(len(set(targets))==6,'Unique six-way server dispatch required')
    for index,address in enumerate(targets,1):
        instructions=[];at=address
        for _ in range(2 if index==6 else 3):
            instruction=right.decode(at);io.require(instruction is not None,'Complete server dispatch required');instructions.append(instruction);at+=instruction.size
        rows=[row(right,i)for i in instructions]
        io.require(rows[0]['operands']=='rcx, rbx'and rows[1]['mnemonic']=='call'and
                   (at==0xa97267 if index==6 else rows[2].get('target_rva')=='0xa97267'),'Actual branch call and server update join required')
        entry=int(rows[1]['target_rva'],16);queue.append((entry,0));dispatch.append(dict(state=index,target_rva=hex(address),branch_rva=hex(entry),instructions=rows))
    while queue:
        address,depth=queue.popleft()
        if address in functions:continue
        io.require(len(functions)<64,'Bounded server movement neighbourhood required')
        instructions,external=cfg(right,address);functions[address]=dict(entry_rva=hex(address),instructions=[row(right,i)for i in instructions],external_jumps=external)
        if depth>=3:continue
        for ins in instructions:
            data=row(right,ins)
            if ins.mnemonic=='call'and 'target_rva'in data:
                target=int(data['target_rva'],16)
                if 0xa74000<=target<0xa77000:queue.append((target,depth+1))
        for target in external:
            if target.startswith('0x')and 0xa74000<=int(target,16)<0xa77000:queue.append((int(target,16),depth+1))
    moving,le=cfg(left,0x887d20);io.require(not le and len(moving)==43,'Exact complete client moving helper required')
    matches=[]
    for entry,function in functions.items():
        instructions,external=cfg(right,entry)
        if not external and len(instructions)==len(moving)and all(norm(left,a)==norm(right,b)for a,b in zip(moving,instructions,strict=True)):
            matches.append((entry,instructions))
    io.require(len(matches)==1,'One fully normalized equivalent server moving-yaw helper required')
    (entry,paired),=matches;mapping=[];constants=[]
    for a,b in zip(moving,paired,strict=True):
        mapping.append(dict(client=row(left,a),server=row(right,b)))
        for source in rip_targets(left,a):
            if source not in (0x1c076bc,0x1b9d2d4,0x1b9d2d0):continue
            destination,=rip_targets(right,b);io.require(left.read(source,4)==right.read(destination,4),'Actual server moving-yaw constant differs')
            constants.append(dict(client_rva=hex(source),server_rva=hex(destination),value=struct.unpack('<f',right.read(destination,4))[0]))
    io.require(sorted(c['value']for c in constants)==[45.,55.,80.],'Every moving helper constant required')
    required={0xa97048:'f30f11bbc4000000',0xa97175:'8bb988030000',0xa971bc:'8983d8000000',
              0xa97273:'f30f1083d8000000',0xa97284:'f30f11442424',0xa97292:'e8d9fa94ff'}
    for address,raw in required.items():io.require(address in decoded and decoded[address].bytes.hex()==raw,'Exact server yaw writer changed')
    schemas={name:schema_named(right,name)for name in ('CBasePlayerPawn','CCSPlayer_MovementServices','CCSPlayerAnimationState')}
    def field(name,key):return next(f['offset']for f in schemas[name]['fields']if f['name']==key)
    io.require(field('CBasePlayerPawn','m_pMovementServices')==0xb50 and field('CCSPlayer_MovementServices','m_AnimationState')==0x310
               and schemas['CCSPlayerAnimationState']['size']==0xe0,'Exact server state layout required')
    setter,se=cfg(right,0x3e6d70);io.require(not se,'Complete direct server entity setter required')
    return dict(server_update=dict(entry_rva='0xa96f20',instructions=[row(right,i)for i in updater],resolved_dispatch=dispatch),
                inspected_movement_neighbourhood=list(functions.values()),moving_helper_server_rva=hex(entry),paired_moving_helper_instructions=mapping,
                constants=constants,server_schemas=schemas,server_state_owner_offsets=dict(movement_services_in_pawn=0xb50,animation_state_in_services=0x310),
                server_entity_setter=dict(entry_rva='0x3e6d70',instructions=[row(right,i)for i in setter]),
                complete_moving_helper_normalized_equal=True,live_server_branch_or_input_observed=False,
                packet_base_punch_is_evaluated_recoil=False,complete_body_orientation_converter_qualified=False,
                native_process_opened=False,candidate_changed=False,conversion_qualified=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('client','server','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);cr,sr=io.pin(args.client),io.pin(args.server);result=inspect(args.client,args.server)
    io.require(io.pin(args.client)==cr and io.pin(args.server)==sr,'Static module changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase server proof required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='server-body-yaw-static.2000947.v1',producer=io.pin(__file__),client=cr,server=sr,**result)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),moving_helper=result['moving_helper_server_rva'],paired_instructions=len(result['paired_moving_helper_instructions']))))


if __name__=='__main__':main()
