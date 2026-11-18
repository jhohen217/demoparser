"""Bind observed type indices to exact-module constructors and primary RTTI.

Only the reflection creator's statically identified operation2 allocation path
is inspected. No native callback is invoked and unknown dispatch patterns fail.
"""
import argparse
import json
from pathlib import Path
import struct
import capstone
import pefile
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document


def instructions(pe,rva,size=256):
    decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
    return list(decoder.disasm(pe.get_data(rva,size),pe.OPTIONAL_HEADER.ImageBase+rva))


def primary_type(pe,table):
    base=pe.OPTIONAL_HEADER.ImageBase
    try:
        locator=struct.unpack('<Q',pe.get_data(table-8,8))[0]-base
        if not 0<locator<pe.OPTIONAL_HEADER.SizeOfImage:return None
        signature,offset,construction,descriptor,hierarchy,self_rva=struct.unpack('<6I',pe.get_data(locator,24))
        if (signature,offset,construction,self_rva)!=(1,0,0,locator):return None
        name=pe.get_string_at_rva(descriptor+16).decode('ascii')
        if not name.startswith('.?AVCNm')or not name.endswith('@@'):return None
        return dict(name=name[4:-2],vtable_rva=hex(table),locator_rva=hex(locator),type_descriptor_rva=hex(descriptor))
    except (ValueError,struct.error,UnicodeError,pefile.PEFormatError):return None


def bind(pe,entry):
    base=pe.OPTIONAL_HEADER.ImageBase;rva=int(entry['creator_rva'],16);code=instructions(pe,rva)
    io.require(pe.get_data(rva,32).hex()==entry['creator_prefix_hex'],'Observed creator code changed')
    start=None;dispatch=[]
    for i,x in enumerate(code[:16]):
        if x.mnemonic=='sub'and x.op_str=='ecx, 2'and code[i+1].mnemonic=='je':
            start=code[i+1].operands[0].imm-base;dispatch=code[:i+2];break
    if start is None:
        # Exact reflection dispatch table for operation indices0..6.
        io.require(any(x.mnemonic=='cmp'and x.op_str=='ecx, 6'for x in code[:8])and
            any(x.mnemonic=='movsxd'and x.op_str=='rax, ecx'for x in code[:10])and
            any(x.mnemonic=='lea'and x.op_str.startswith('rdx, [rip')and x.address+x.size+x.operands[1].mem.disp==base for x in code[:12]),
            'Unknown reflection operation dispatch')
        table=[x for x in code[:16]if x.mnemonic=='mov'and x.op_str.startswith('ecx, dword ptr [rdx + rax*4 +')]
        io.require(len(table)==1,'Unique operation dispatch table required')
        start=struct.unpack('<I',pe.get_data(table[0].operands[1].mem.disp+2*4,4))[0];dispatch=code[:code.index(table[0])+3]
    allocation=instructions(pe,start,128);jump=None;used=[]
    for x in allocation:
        used.append(x)
        if x.mnemonic=='jmp'and x.operands[0].type==capstone.x86.X86_OP_IMM:
            jump=x.operands[0].imm-base;break
        if x.mnemonic=='ret':break
    io.require(any(x.mnemonic=='call'for x in used)and (jump is None or
        any(x.mnemonic=='mov'and x.op_str=='rcx, rax'for x in used)),
        'Operation2 must allocate and construct a task')
    constructor=instructions(pe,jump,1024)if jump is not None else used;types={};ctor_used=[]
    for x in constructor:
        ctor_used.append(x)
        if x.mnemonic=='lea'and len(x.operands)==2 and x.operands[1].type==capstone.x86.X86_OP_MEM and x.operands[1].mem.base==capstone.x86.X86_REG_RIP:
            found=primary_type(pe,x.address+x.size+x.operands[1].mem.disp-base)
            if found:types[found['name']]=found
        if x.mnemonic=='ret':break
    types.pop('CNmTask',None);io.require(len(types)==1,'Unique constructed CNm task primary vtable required')
    value=next(iter(types.values()));table=int(value['vtable_rva'],16);installs=[]
    for index,x in enumerate(ctor_used):
        if x.mnemonic!='lea'or len(x.operands)!=2 or x.operands[1].type!=capstone.x86.X86_OP_MEM or x.operands[1].mem.base!=capstone.x86.X86_REG_RIP:
            continue
        if x.address+x.size+x.operands[1].mem.disp-base!=table:continue
        for y in ctor_used[index+1:index+9]:
            if (y.mnemonic=='mov'and y.operands[0].type==capstone.x86.X86_OP_MEM and
                y.operands[0].mem.disp==0 and y.operands[0].mem.base not in (0,capstone.x86.X86_REG_RIP)and
                y.operands[1].type==capstone.x86.X86_OP_REG and y.operands[1].reg==x.operands[0].reg):
                installs.append(dict(load_rva=hex(x.address-base),store_rva=hex(y.address-base)))
    io.require(len(installs)==1,'Unique primary object vtable installation required')
    dependency=struct.unpack('<Q',pe.get_data(table+4*8,8))[0]-base;deps=instructions(pe,dependency,8)
    if deps[0].mnemonic=='xor'and deps[0].op_str=='eax, eax':count=0
    else:
        io.require(deps[0].mnemonic=='mov'and deps[0].operands[0].reg==capstone.x86.X86_REG_EAX and
            deps[0].operands[1].type==capstone.x86.X86_OP_IMM,'Exact constant dependency getter required')
        count=deps[0].operands[1].imm
    io.require(deps[1].mnemonic=='ret'and 0<=count<=2,'Bounded constant task dependency count required')
    reader=struct.unpack('<Q',pe.get_data(table+6*8,8))[0]-base
    def rows(items):return [dict(rva=hex(x.address-base),bytes=x.bytes.hex(),mnemonic=x.mnemonic,operands=x.op_str)for x in items]
    return dict(type_id=entry['type_id'],creator_rva=entry['creator_rva'],operation2_rva=hex(start),constructor_rva=hex(jump)if jump is not None else None,
        **value,dependencies=count,reader_rva=hex(reader),dispatch=rows(dispatch),allocation=rows(used),
        primary_vtable_installation=installs[0],
        constructor=rows(ctor_used),reader_prefix=rows(instructions(pe,reader,512)))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--native',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    ref,native=document(a.native)
    io.require(native['state']=='observations_collected'and not native['failures']and native['process_exit_code']==0 and
        all(native.get(k)is True for k in ('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed',
            'body_lifecycle_source_unchanged','body_lifecycle_dependencies_unchanged','fps_limit_controls_restored')),
        'Closed unchanged factory observation required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase binding report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));factories=native['samples'][0]['body_lifecycle'][0]['task_factory']
    io.require(factories['count']==len(factories['entries'])and factories['native_calls']is False,'Complete observed task registry required')
    modules={};rows=[]
    try:
        for entry in factories['entries']:
            module=entry['creator_module'];path=module['path']
            if path not in modules:
                actual=io.pin(path);io.require(all(actual[k]==module[k]for k in actual),'Task creator module changed')
                modules[path]=(actual,pefile.PE(path,fast_load=True))
            rows.append(dict(module=modules[path][0],**bind(modules[path][1],entry)))
        result=dict(schema='native-task-factory-type-bindings.v1',producer=io.pin(__file__),native=ref,registry_profile=factories['profile'],
            types=rows,method='Observed index->type descriptor; exact creator+operation2static allocation tail-call->constructor primary RTTI/vtable; dependency getter and deserialize slot. No native callback invoked.',
            task_type_indices_qualified=True,payload_layout_qualified=False,conversion_qualified=False,promoted=False)
        a.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
        print(json.dumps([dict(type_id=r['type_id'],name=r['name'],dependencies=r['dependencies'],reader=r['reader_rva'],module=Path(r['module']['path']).name)for r in rows]))
    finally:
        for ref,pe in modules.values():pe.close()
    return 0


if __name__=='__main__':raise SystemExit(main())
