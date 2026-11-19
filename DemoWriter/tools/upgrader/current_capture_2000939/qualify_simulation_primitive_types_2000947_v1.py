"""Inspect loaded schema primitive types without calling any engine method."""
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import struct
import pefile

from .readonly_pose_2000947_v1 import ModuleInfo
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number,string

EXPECTED={'m_iHealth':('int32',0x34c),'m_flAnimTime':('float32',0x3b4),'m_flSimulationTime':('float32',0x3b8)}


def validate_types(rows):
    io.require({r['field']for r in rows}==set(EXPECTED)and len(rows)==3,'Complete primitive controls required')
    for row in rows:
        name,offset=EXPECTED[row['field']]
        io.require(row['schema_class']=='C_BaseEntity'and row['offset']==offset and row['type_name']==name,
                   'Loaded schema primitive name/offset differs')
        io.require(row['type_rtti']['name']in('.?AVCSchemaType_Builtin@@','.?AUCSchemaType_Builtin@@')and
            row['type_rtti']['file_matches_loaded']and row['owner_module']['name']=='schemasystem.dll',
            'Current loaded builtin type RTTI required')
    by_name={r['field']:r for r in rows}
    io.require(by_name['m_flAnimTime']['type_object']==by_name['m_flSimulationTime']['type_object']and
        by_name['m_iHealth']['type_object']!=by_name['m_flSimulationTime']['type_object']and
        len({r['vtable']for r in rows})==1,'Shared float primitive and distinct integer positive control required')
    return True


def inspect_types(observer,out):
    io.require(out.is_absolute()and out.is_relative_to(io.SCRATCH)and not out.exists(),'Fresh Dockcase type proof required')
    io.ordinary_path(out.parent,(io.SCRATCH,))
    report=dict(schema='loaded-simulation-primitive-types.2000947.v1',producer=io.pin(__file__),
        client=observer.modules['client.dll'],owned_process_birth_filetime=observer.birth,fields=[],qualified=False,
        engine_calls=0,process_memory_writes=0,bone_evaluation_timestamp_qualified=False)
    modules=None
    def owning_module(address):
        nonlocal modules
        if modules is None:
            handles=(W.HMODULE*2048)();needed=W.DWORD()
            io.require(observer.kernel.K32EnumProcessModulesEx(observer.handle,handles,C.sizeof(handles),C.byref(needed),3)and
                needed.value<=C.sizeof(handles),'Bounded owned module list required')
            modules=[]
            for handle in handles[:needed.value//C.sizeof(W.HMODULE)]:
                info=ModuleInfo()
                io.require(observer.kernel.K32GetModuleInformation(observer.handle,handle,C.byref(info),C.sizeof(info)),
                           'Loaded module extent unavailable')
                if not info.base<=address<info.base+info.size:continue
                name=C.create_unicode_buffer(32768)
                io.require(observer.kernel.K32GetModuleFileNameExW(observer.handle,handle,name,len(name)),
                           'Loaded schema module path unavailable')
                path=Path(name.value)
                io.require(path.name.lower()=='schemasystem.dll'and path.resolve().is_relative_to(io.GAME.resolve()),
                           'Builtin type vtable must belong to the installed schema system')
                modules.append(dict(name=path.name.lower(),base=info.base,image_size=info.size,**io.pin(path)))
        matches=[m for m in modules if m['base']<=address<m['base']+m['image_size']]
        io.require(len(matches)==1,'One installed schema owner required');return matches[0]
    try:
        for field,(_,expected_offset)in EXPECTED.items():
            offset=observer.field('C_BaseEntity',field);io.require(offset==expected_offset,'Current primitive offset differs')
            decl=next(r for r in observer.schemas['C_BaseEntity']['fields']if r['name']==field)
            slot=observer.client+int(decl['field_record_rva'],16)+8;obj=pointer(observer,slot)
            raw=read(observer,obj,32);table=pointer(observer,obj);name=string(observer,pointer(observer,obj+8,1),64)
            owner=owning_module(table);base=owner['base'];locator=pointer(observer,table-8)
            io.require(base<=locator and locator+24<=base+owner['image_size'],'Schema RTTI locator outside its module')
            locator_raw=read(observer,locator,24);signature,offset_,cd,type_rva,hierarchy,self_rva=struct.unpack('<6I',locator_raw)
            io.require(signature==1 and offset_==0 and cd==0 and base+self_rva==locator and
                type_rva+16+127<owner['image_size']and hierarchy<owner['image_size'],'Primary schema type RTTI required')
            rtti_name=string(observer,base+type_rva+16,126)
            pe=pefile.PE(owner['path'],fast_load=True)
            try:
                matches=pe.get_data(locator-base,24)==locator_raw and pe.get_string_at_rva(type_rva+16).decode('ascii')==rtti_name
            finally:pe.close()
            io.require(matches,'Loaded schema RTTI differs from the installed file')
            io.require(read(observer,obj,32)==raw and pointer(observer,slot)==obj and pointer(observer,obj)==table,
                       'Loaded primitive type changed across reads')
            report['fields'].append(dict(schema_class='C_BaseEntity',field=field,offset=offset,
                field_record_rva=decl['field_record_rva'],type_object=obj,type_name=name,type_object_raw32_hex=raw.hex(),vtable=table,
                owner_module=owner,type_rtti=dict(name=rtti_name,locator_rva=locator-base,locator_hex=locator_raw.hex(),
                    type_descriptor_rva=type_rva,file_matches_loaded=matches)))
        report['qualified']=validate_types(report['fields'])
        io.require(all(io.pin(m['path'])=={k:m[k]for k in('path','bytes','sha256')}for m in modules),
                   'Installed schema type module changed')
    except Exception as error:
        report['error']=str(error)
        raise
    finally:
        report['producer_unchanged']=io.pin(__file__)==report['producer']
        with out.open('x',encoding='utf8',newline='')as f:json.dump(report,f,indent=2);f.write('\n')
    return io.pin(out),report
