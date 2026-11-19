"""Static current-build observer/controller and demo-player candidates only."""
import json
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static
CLIENT_SHA='9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE'
ENGINE_SHA='604E3D5420023826991C7C0AC575229B39E505912F7AE0D5EA5B82900970F79E'


def main():
    out=io.SCRATCH/'readonly-runtime-candidates-2000947-v1.json'
    io.require(not out.exists(),'Fresh runtime candidate report required')
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll');engine=io.pin(io.GAME/'bin/win64/engine2.dll')
    io.require(client['sha256']==CLIENT_SHA and engine['sha256']==ENGINE_SHA,'Exact current modules required')
    c=static.Image(client['path'],CLIENT_SHA);e=static.Image(engine['path'],ENGINE_SHA)
    cp,ep=static.Porter(c,c),static.Porter(e,e)
    controller=cp.rtti_find(c,'vtable','.?AVCCSPlayerController@@',0,0)
    demo=ep.rtti_find(e,'vtable','.?AVCDemoPlayer@@',0,0)
    io.require(len(controller)==len(demo)==1,'Unique named primary vtables required')
    constructors=[]
    for ref in ep.old_rip_refs(demo[0]):
        fragment=e.fragment(ref)
        if not fragment:continue
        instructions=list(e.linear(ref,min(ref+32,fragment[1])))
        # The static constructor stores the just-loaded vtable into the singleton.
        stores=[i for i in instructions[1:4] if i.mnemonic=='mov' and i.op_str.endswith(', rax') and static.rip_targets(e,i)]
        for store in stores:
            target=static.rip_targets(e,store)
            if len(target)==1:
                constructors.append(dict(site=ref,store_site=store.address-e.base,object_rva=target[0],
                                         code_hex=e.read(ref,32).hex()))
    io.require(len(constructors)==1,'Unique static demo-player initialization required')
    obj=constructors[0]['object_rva'];globals_=ep.old_abs_refs(obj)
    io.require(len(globals_)==1,'Unique initialized demo-player singleton pointer required')
    guards=[];field_refs=[]
    for slot in (0x18,0x90,0x98):
        target=e.u64(demo[0]+slot)-e.base
        guards.append(dict(slot=slot,target_rva=target,code_hex=e.read(target,32).hex()))
        fragment=e.fragment(target)
        if fragment:
            for ins in e.linear(fragment[0],fragment[1]):
                if any(o.type==3 and o.mem.disp in (0x204,0x208,0x22c) for o in ins.operands):
                    field_refs.append(dict(site=ins.address-e.base,mnemonic=ins.mnemonic,operands=ins.op_str,hex=bytes(ins.bytes).hex()))
    report=dict(schema='readonly-runtime-candidates.2000947.v1',producer=io.pin(__file__),inputs=[client,engine],
                controller_vtable_rva=controller[0],demo_player=dict(vtable_rva=demo[0],global_rva=globals_[0],
                object_rva=obj,constructor=constructors[0],guards=guards,early_field_references=field_refs),
                schemas={name:static.schema_named(c,name) for name in ('CBasePlayerController','CPlayer_ObserverServices')},
                native_execution=False,process_memory_writes=0,engine_calls=0,playhead_semantics_qualified=False)
    io.require(io.pin(client['path'])==client and io.pin(engine['path'])==engine,'Static inputs changed')
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(report=io.pin(out),controller_vtable_rva=hex(controller[0]),demo_player_global=hex(globals_[0]),demo_player_object=hex(obj),field_refs=len(field_refs))))


if __name__=='__main__':main()
