"""Observe task resource indices/names through exact current read-only bindings.

Resource metadata can span display frames while paused. Native tick/time,
actor generation, context header, pointer table and all selected binding/name
records must remain equal. No resource data or compressed poses are read.
"""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_graph_resource_bank_v1 import compiled_name
from ..readonly_scene_metadata_v1 import number,pointer,read,string

PROFILE=Path(__file__).parents[1]/'profiles/task_resource_bindings_2000947.json'
PROFILE_SHA='7914246EA855D14D04FDA926C82E403DC150714AB3AFF67C96E7B4F2030A72CD'


def loaded_resource_module(observer,profile):
    from .readonly_pose_2000947_v1 import ModuleInfo
    modules=(W.HMODULE*2048)();needed=W.DWORD();k=observer.kernel
    io.require(k.K32EnumProcessModulesEx(observer.handle,modules,C.sizeof(modules),C.byref(needed),3)
        and needed.value<=C.sizeof(modules),'Bounded resource module list unavailable')
    found=[]
    for module in modules[:needed.value//C.sizeof(W.HMODULE)]:
        name=C.create_unicode_buffer(32768)
        io.require(k.K32GetModuleFileNameExW(observer.handle,module,name,len(name)),'Loaded resource module path unavailable')
        if Path(name.value).name.lower()!='resourcesystem.dll':continue
        path=Path(name.value);ref=io.pin(path)
        io.require(path.resolve()==Path(profile['module']['path']).resolve()and ref==profile['module'],
                   'Exact installed resource module required')
        info=ModuleInfo()
        io.require(k.K32GetModuleInformation(observer.handle,module,C.byref(info),C.sizeof(info)),
                   'Resource module extent unavailable')
        found.append(dict(base=info.base,image_size=info.size,**ref))
    io.require(len(found)==1,'One current resource module required')
    return found[0]


def task_resources(observer,actor,context,allowed_resources,indices=None, *, profile_path=PROFILE,
                   profile_sha=PROFILE_SHA, schema='readonly-task-resource-bindings-profile.2000947.v1'):
    ref,p=io.document(profile_path)
    io.require(ref['sha256']==profile_sha and p['schema']==schema,
               'Exact task-resource profile required')
    io.require(observer.modules['client.dll']['sha256']==p['client_sha256'],
               'Task-resource client build differs')
    module=loaded_resource_module(observer,p)
    for base,witnesses in((observer.client,p['client_witnesses']),(module['base'],p['witnesses'])):
        for w in witnesses:
            code=bytes.fromhex(w['bytes'])
            io.require(read(observer,base+int(w['rva'],16),len(code))==code,
                       'Loaded task-resource code differs: '+w['name'])
    system=pointer(observer,observer.client+p['system_global_rva'])
    utils=pointer(observer,observer.client+p['utils_global_rva'])
    io.require(utils==system+p['utils_in_system']and
        pointer(observer,system)==module['base']+p['system_vtable_rva']and
        pointer(observer,utils)==module['base']+p['utils_vtable_rva'],
        'Bound current resource system/utils required')
    for slot,rva in((33,0x13270),(34,0x13350),(36,0x13380)):
        io.require(pointer(observer,pointer(observer,system)+slot*8)==module['base']+rva,
                   'Current resource metadata vtable slot differs')
    io.require(type(allowed_resources)is set and 0<len(allowed_resources)<=4096,'Bounded expected resource names required')
    allowed={compiled_name(name)for name in allowed_resources}
    count=context['resource_vector_candidate']['count'];table=context['resource_table'];ctx=context['context']
    io.require(context['two_pass_equal']and type(count)is int and 0<count<=4096 and
        context['resource_index_bits']==count.bit_length(),'Paired bounded resource context required')
    chosen=list(range(count))if indices is None else list(indices)
    io.require(chosen and len(chosen)==len(set(chosen))and all(type(i)is int and 0<=i<count for i in chosen),
               'Unique in-range task resource indices required')
    parent_clock=actor['raw_clock'];before=observer.clock()
    def same_tick(clock):
        return all(clock[k]==parent_clock[k]for k in('pointer','tick_candidate','time_candidate'))
    io.require(same_tick(before),'Task resources belong to another pose tick/time')
    names=('index','source_wire_handle','pawn_full_handle','pawn_entity','weapon_entity',
           'active_weapon_full_handle','active_weapon_wire_handle')
    def identity():
        current=observer.bound_actor(actor['index'],actor['source_wire_handle'])
        io.require(all(current[k]==actor[k]for k in names),'Task-resource actor lifetime changed')
    def header():
        raw=read(observer,ctx+0x1f0,24)
        io.require(raw.hex()==context['resource_header_hex']and pointer(observer,ctx+0x1f8)==table,
                   'Task resource context header changed')
        return raw
    def take():
        header();raw_table=read(observer,table,count*8);rows=[]
        for index in chosen:
            binding=struct.unpack_from('<Q',raw_table,index*8)[0]
            if binding==0:
                rows.append(dict(index=index,binding=0,is_null=True));continue
            io.require(0x10000<=binding<=0x7fffffffffff-32 and binding%8==0,'Invalid task resource binding')
            raw=read(observer,binding,32);data,name_info,resource_id=struct.unpack_from('<QQQ',raw)
            flags=struct.unpack_from('<H',raw,24)[0];type_index=struct.unpack_from('<b',raw,28)[0]
            row=dict(index=index,binding=binding,header_hex=raw.hex(),data_pointer=data,
                name_info=name_info,resource_id=resource_id,flags=flags,type_index=type_index,is_null=False)
            if flags&0x140 or not name_info:
                row['identity_qualified']=False;row['unresolved_reason']='Anonymous/error binding or no name handle'
            else:
                io.require(0<=type_index<127,'Bounded resource type index required')
                name_pointer=pointer(observer,name_info,1);name=string(observer,name_pointer,511)
                compiled=compiled_name(name);tag=number(observer,system+p['type_table_offset']+type_index*p['type_record_size'],'Q')
                extension='vnmclip'if compiled.endswith('.vnmclip_c')else'vnmgraph'
                expected=int.from_bytes(extension.encode().ljust(8,b'\0'),'little')
                io.require(tag==expected,'Resource binding type differs from its name')
                io.require(compiled in allowed,'Task resource name absent from installed animation inventory: '+name)
                row.update(name_pointer=name_pointer,name=name,compiled_name=compiled,type_tag_raw=tag,identity_qualified=True)
            rows.append(row)
        return raw_table,rows
    identity();first_table,first=take();second_table,second=take();identity();header();after=observer.clock()
    io.require(first_table==second_table and first==second and same_tick(after),
               'Task resource table/bindings changed across paired reads')
    return dict(profile=ref,module=module,system=system,utils=utils,resource_count=count,indices=chosen,
        before_clock=before,after_clock=after,same_tick_time=True,same_display_frame=before['frame_candidate']==after['frame_candidate'],
        two_pass_equal=True,entries=first,complete_table=indices is None,
        unresolved_indices=[r['index']for r in first if not r.get('is_null')and not r.get('identity_qualified')],
        compressed_resource_data_read=False,resource_order_portability_qualified=False)
