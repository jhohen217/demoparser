"""Bind current demo-prediction registration and AG2 branch code, file reads only."""
import json
from pathlib import Path

from .port_client_static import Image,Porter,cfg,row,rip_targets,schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io

CLIENT_SHA='9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE'


def build():
    im=Image(io.GAME/'csgo/bin/win64/client.dll',CLIENT_SHA);porter=Porter(im,im)
    io.require(im.cstr(0x1c68d60)=='cl_demo_predict','Exact registered cvar name required')
    helptext=im.cstr(0x1c68cc0)
    io.require('0=disable, 1=only if demo version match, 2=always'in helptext,'Current shipped control semantics required')
    fields=schema_named(im,'C_BaseEntity')['fields'];field=next(f for f in fields if f['name']=='m_bPredictable')
    io.require(field['offset']==0x569,'Current predictable schema offset differs')
    table=porter.rtti_find(im,'vtable','.?AVC_CSPlayerPawn@@',0,0)
    io.require(table==[0x1c839d8]and im.u64(table[0]+0x410)-im.base==0xc8c170,'Current primary pawn setter binding required')
    regions=[('registration',0xd97b0,0xd985c),('version_compare',0xbeba06,0xbebb0b),
        ('pawn_setter',0xc8c170,0xc8c1a1),('base_pawn_setter',0x960de0,0x960e38),
        ('named_setter',0xb11150,0xb11190),('network_recipe_predictable_skip',0x929306,0x929319),
        ('simulation_time_callback',0xafcae0,0xafcb0e),('simulation_time_setter',0x22c1c0,0x22c1f6),
        ('simulation_tick_early_write',0xba3b27,0xba3b43)]
    spans=[]
    for name,start,end in regions:
        instructions=list(im.linear(start,end))
        io.require(instructions and instructions[-1].address-im.base+instructions[-1].size==end,
                   'Exact complete instruction span required: '+name)
        spans.append(dict(name=name,rva=hex(start),bytes=im.read(start,end-start).hex(),instructions=[row(im,i)for i in instructions]))
    by_rva={int(r['rva'],16):r for span in spans for r in span['instructions']}
    io.require(by_rva[0xd982e]['operands']=='dword ptr [rsp + 0x37], 1'and
        by_rva[0xd97d7]['operands']=='r8d, 3'and by_rva[0xd983d]['rip_rvas']==['0x2557668'],
        'Registered int32/default1 object binding differs')
    io.require(by_rva[0xbeba21]['rip_rvas']==['0x2557670']and
        by_rva[0xbeba55]['operands']=='r15d, eax'and by_rva[0xbeba6d]['operands']=='r14d, 1'and
        by_rva[0x92930c]['operands']=='byte ptr [rdi + 0x569], 0'and by_rva[0x929313]['mnemonic']=='jne',
        'Exact current version/predictable branch required')
    return dict(schema='demo-prediction-code-profile.2000947.v1',producer=io.pin(__file__),client=io.pin(im.path),
        name='cl_demo_predict',name_rva=0x1c68d60,object_rva=0x2557668,type_index=3,type_word_offset=0x28,
        value_i32_offset=0x58,default_i32=1,allowed_values=[0,1,2],shipped_help=helptext,
        predictable_field=field,pawn_vtable=table[0],pawn_setter_slot=0x410,pawn_setter=0xc8c170,
        spans=spans,network_recipe_consumption_proved=False,bone_completion_timestamp_qualified=False,
        scope='Exact current registration,version-comparison and named predictable-flag skip. No engine execution or universal phase claim.')


if __name__=='__main__':
    result=build();out=Path(__file__).parents[1]/'profiles/demo_prediction_2000947_v1.json'
    with out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(io.pin(out)))
