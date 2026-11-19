"""Bind current body-yaw branches, movement approach and scene setter statically.

This closes the six-way dispatch omitted by the earlier direct CFG. It does
not establish runtime branch selection, a legacy recoil mapping, or permission
to substitute eye yaw for body yaw in a converted demo.
"""
import argparse
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_native_aim_parameter_writer_2000947_v1 import CLIENT_SHA
from .port.port_client_static import Image,cfg,row,schema_named


ENTRIES=dict(update=0x8a2080,movement_inputs=0x89e3f0,ground1=0x888420,
             ground2=0x888710,ground3=0x888600,ground4=0x8887c0,
             ground5=0x888a40,ground6=0x888690,enter_move=0x887c20,
             moving_yaw=0x887d20,foot_ik=0x887e00,entity_setter=0x22aa40,
             scene_setter=0xa0a680,angle_difference=0x1738890)


def inspect(client):
    image=Image(client,CLIENT_SHA);functions={};decoded={}
    for name,address in ENTRIES.items():
        instructions,external=cfg(image,address)
        expected=['indirect@0x8a2368']if name=='update'else['0x887c20']if name=='ground1'else[]
        io.require(external==expected,'Body-yaw direct CFG changed: '+name)
        functions[name]=dict(entry_rva=hex(address),external_jumps=external,instructions=[row(image,i)for i in instructions])
        decoded.update({i.address-image.base:i for i in instructions})
    dispatch=[];targets=struct.unpack('<6I',image.read(0x8a2408,24))
    io.require(targets==(0x8a236a,0x8a2374,0x8a237e,0x8a2388,0x8a2392,0x8a239c),'Exact six-way dispatch table required')
    for index,address in enumerate(targets,1):
        instructions=[];at=address
        for _ in range(2 if index==6 else 3):
            instruction=image.decode(at);io.require(instruction is not None,'Complete dispatch instructions required')
            instructions.append(instruction);decoded[at]=instruction;at+=instruction.size
        rows=[row(image,i)for i in instructions]
        join=at==0x8a23a4 if index==6 else rows[2].get('target_rva')=='0x8a23a4'
        io.require(rows[0]['operands']=='rcx, rbx'and rows[1].get('target_rva')==hex(ENTRIES['ground'+str(index)])
                   and join,'Dispatch must call the actual corresponding branch and join')
        dispatch.append(dict(ground_state=index,table_rva=hex(0x8a2408+(index-1)*4),target_rva=hex(address),instructions=rows,fallthrough_to_join=index==6))
    expected={0x8a217d:'f30f11bbc4000000',0x8a21db:'f30f1183c8000000',
              0x8a22c8:'4080e701',0x8a22f9:'8b83c4000000',0x8a22ff:'8983d8000000',
              0x8a23b0:'f30f1083d8000000',0x8a23c1:'f30f11442424',0x8a23cf:'e86c8698ff',
              0x887d26:'f30f1089c4000000',0x887d31:'f30f1081d8000000',
              0x887d9d:'f3440f59052e553101',0x887da6:'f3440f580521553101',
              0x887de3:'f30f11b3d8000000',0xa0a6cf:'f20f1183d4000000',
              0xa0a6e2:'8983dc000000',0xa0a6f9:'488b7338',0xa0aa17:'488dbbb8000000',0xa0aa5d:'f20f1137'}
    witnesses=[]
    for address,raw in expected.items():
        io.require(address in decoded and decoded[address].bytes.hex()==raw,'Exact body-yaw instruction changed: '+hex(address))
        witnesses.append(row(image,decoded[address]))
    constants={hex(address):dict(bytes=image.read(address,4).hex(),value=struct.unpack('<f',image.read(address,4))[0])
               for address in (0x1c076bc,0x1b9d2d4,0x1b9d2d0)}
    io.require([v['value']for v in constants.values()]==[45.,80.,55.],'Moving body-yaw clamp and speed constants changed')
    state=schema_named(image,'CCSPlayerAnimationState');pawn=schema_named(image,'C_BasePlayerPawn');services=schema_named(image,'CCSPlayer_MovementServices')
    fields=lambda schema:{f['name']:f['offset']for f in schema['fields']}
    io.require(state['size']==0xe0 and fields(state)['m_groundMoveState']==0x19 and fields(state)['m_flPreviousAimYaw']==0x30
               and fields(pawn)['m_pMovementServices']==0x1330 and fields(services)['m_AnimationState']==0x310,'Named state/owner layout changed')
    return dict(functions=functions,dispatch=dispatch,witnesses=witnesses,constants=constants,
        state_schema=state,owner_fields=dict(movement_services_in_pawn=0x1330,animation_state_in_services=0x310),
        meanings=dict(aim_yaw='state+0xc4, derived from eye-getter yaw plus evaluated punch yaw',
                      aim_pitch='state+0xc8, clamped eye-getter pitch plus evaluated punch pitch',
                      selected_body_yaw='state+0xd8, initialized from scene absolute yaw and then selected by movement branches',
                      moving_approach='AngleDiff(previous body,aim) is clamped to +/-45, approached toward zero by dt*(55+80*speed/maxspeed), then added to aim.',
                      scene_write='The update places selected yaw into the existing absolute angles, then entity_setter calls scene_setter. The no-parent branch also updates local rotation.',
                      airborne_selection='The observed airborne branch copies aim yaw to selected body yaw unless state+0x58 is set. That byte is cleared after the update; its full initialization semantics remain open.'),
        moving_approach_conditional_rate_bound=dict(conditions=['initial body-to-aim difference already within45degrees','0<=horizontal speed<=positive maxspeed','positive finite elapsed seconds','moving_approach branch actually selected'],maximum_degrees_per_second=135.,maximum_degrees_per_1_64_second=135/64,not_a_bound_on_all_body_branches=True),
        complete_direct_update_dispatch_resolved=True,all_indirect_callees_resolved=False,runtime_branch_selection_qualified=False,
        source_recoil_semantics_qualified=False,body_orientation_conversion_qualified=False,native_process_opened=False,
        candidate_changed=False,thresholds_changed=False,conversion_qualified=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('client','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);ref=io.pin(args.client);result=inspect(args.client)
    io.require(io.pin(args.client)==ref,'Static input changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase static report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,));result=dict(schema='body-yaw-updater-static.2000947.v1',producer=io.pin(__file__),client=ref,**result)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),dispatch_branches=len(result['dispatch']),conditional_maximum_rate=135.)))


if __name__=='__main__':main()
