"""Observe mask-name resolution against the bound native skeleton, read-only.

Lookup reproduces the inspected integer scan; it does not call the engine.
Asset identity, context slots and definition ordinals are metadata. No bone
weights, reference-pose arrays or compressed clip data are accessed.
"""
from pathlib import Path
import re
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,number,pointer,string
from .readonly_task_resources_2000946_v1 import loaded_resource_module

PROFILE=Path(__file__).parents[1]/'profiles/task_mask_bindings_2000946.json'
PROFILE_SHA='6D73505968B52A91A5FD64E496D18080CB01E6DCD6A9EB9DCA6A04FDA5CE9F97'


def task_masks(observer,actor,context):
    ref,p=io.document(PROFILE)
    io.require(ref['sha256']==PROFILE_SHA and p['schema']=='readonly-task-mask-bindings-profile.2000946.v1',
               'Exact current task-mask profile required')
    io.require(observer.modules['client.dll']['sha256']==p['client']['sha256'],'Task-mask client differs')
    rr,rp=io.document(p['resource_profile']['path']);io.require(rr==p['resource_profile'],'Current resource metadata profile differs')
    module=loaded_resource_module(observer,rp)
    for base,witnesses in((observer.client,p['witnesses']+rp['client_witnesses']),(module['base'],rp['witnesses'])):
        for w in witnesses:
            code=bytes.fromhex(w['bytes'])
            io.require(read(observer,base+int(w['rva'],16),len(code))==code,'Loaded task-mask code differs: '+w['name'])
    system=pointer(observer,observer.client+rp['system_global_rva'])
    io.require(pointer(observer,system)==module['base']+rp['system_vtable_rva'],'Bound current resource system required')
    def binding_info(binding,kind):
        raw=read(observer,binding,32);data,name_info,identity=struct.unpack_from('<QQQ',raw)
        flags=struct.unpack_from('<H',raw,24)[0];type_index=struct.unpack_from('<b',raw,28)[0]
        io.require(data>=0x10000 and data%8==0 and name_info>=0x10000 and name_info%8==0 and not flags&0x140,
                   'Named resident mask-context binding required')
        io.require(0<=type_index<127,'Bounded mask-context resource type required')
        name=string(observer,pointer(observer,name_info,1,field='mask binding name string'),511)
        io.require(re.fullmatch(r'animation/[a-z0-9_+./-]+\.'+kind+r'(?:_c)?',name)is not None,
                   'Typed mask-context resource name required')
        tag=number(observer,system+rp['type_table_offset']+type_index*rp['type_record_size'],'Q')
        io.require(tag==int.from_bytes(kind.encode().ljust(8,b'\0'),'little'),'Mask-context resource type differs')
        return dict(binding=binding,header_hex=raw.hex(),data=data,name=name,
            resource_id_hex=f'{identity:016X}',flags=flags,type_index=type_index)
    identity_keys=('index','source_wire_handle','pawn_full_handle','pawn_entity','weapon_entity',
                   'active_weapon_full_handle','active_weapon_wire_handle')
    def actor_identity():
        current=observer.bound_actor(actor['index'],actor['source_wire_handle'])
        io.require(all(current[k]==actor[k]for k in identity_keys),'Task-mask actor generation changed')
    ctx=context['context'];mask_count=context['mask_vector_candidate']['count'];mask_table=context['mask_table']
    io.require(context['two_pass_equal']and type(mask_count)is int and 0<mask_count<=256,
               'Paired bounded mask-name context required')
    def take():
        io.require(read(observer,ctx+0x1b0,24).hex()==context['mask_header_hex']and pointer(observer,ctx+0x1b8)==mask_table,
                   'Task mask-name header changed')
        skeleton=binding_info(pointer(observer,ctx+p['skeleton_binding_in_context'],field='mask context skeleton binding'),'vnmskel')
        primary_pointer=number(observer,ctx+p['primary_graph_binding_in_context'],'Q')
        primary=binding_info(primary_pointer,'vnmgraph')if primary_pointer else None
        data=skeleton['data'];count=number(observer,data+p['skeleton_mask_count'],'i')
        capacity=number(observer,data+p['skeleton_mask_capacity'],'I')&0x7fffffff
        io.require(0<count<=capacity<=256,'Bounded native skeleton mask definitions required')
        definitions=pointer(observer,data+p['skeleton_mask_data'],field='skeleton mask definitions vector')
        tokens=list(struct.unpack('<'+'Q'*mask_count,read(observer,mask_table,mask_count*8)))
        definition_tokens=[number(observer,definitions+i*p['skeleton_mask_stride'],'Q')for i in range(count)]
        io.require(len(set(definition_tokens))==count,'Unique skeleton mask identities required')
        indices={value:i for i,value in enumerate(definition_tokens)}
        return dict(skeleton=skeleton,primary_graph=primary,mask_definition_count=count,
            mask_definition_capacity=capacity,mask_definitions=definitions,
            context_name_tokens_hex=[f'{v:016X}'for v in tokens],
            definition_name_tokens_hex=[f'{v:016X}'for v in definition_tokens],
            context_to_definition_index=[indices.get(v)for v in tokens],
            expected_skeleton_name_matches=skeleton['name'].removesuffix('_c')==p['expected_skeleton'])
    before=observer.clock();clock_keys=('pointer','tick_candidate','time_candidate')
    io.require(all(before[k]==actor['raw_clock'][k]for k in clock_keys),'Task masks belong to another pose tick/time')
    actor_identity();first=take();second=take();actor_identity();after=observer.clock()
    io.require(first==second and all(before[k]==after[k]for k in clock_keys),'Task mask bindings changed across paired reads')
    return dict(profile=ref,resource_profile=rr,module=module,**first,two_pass_equal=True,
        before_clock=before,after_clock=after,same_tick_time=True,
        same_display_frame=before['frame_candidate']==after['frame_candidate'],
        mask_weight_data_read=False,compressed_resource_data_read=False,conversion_qualified=False)
