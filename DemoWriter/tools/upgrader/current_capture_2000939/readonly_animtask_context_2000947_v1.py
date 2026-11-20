"""Observe the exact bound task-reader context, using read-only owned access.

Current-client instruction witnesses prove controller->context->reader flow.
Resource vector container fields are retained as candidates; the resource
table is never dereferenced here. No task payload width is guessed.
"""
import struct
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, read

PROFILE=Path(__file__).parents[1]/'profiles/animtask_context_2000947_v2.json'
PROFILE_SHA='3822CC5602C579802C0C805FA9FF3A782BC751A75970C8629C82DC0D08259AF3'


def task_context(observer, actor, *, profile_path=PROFILE, profile_sha=PROFILE_SHA,
                 schema='readonly-animtask-context-profile.2000947.v2'):
    ref,p=io.document(profile_path)
    io.require(ref['sha256']==profile_sha and p['schema']==schema,
               'Exact current task-context profile required')
    io.require(observer.modules['client.dll']['sha256']==p['client']['sha256'],
               'Task-context client build differs')
    for witness in p['witnesses']:
        code=bytes.fromhex(witness['bytes'])
        io.require(read(observer,observer.client+int(witness['rva'],16),len(code))==code,
                   'Loaded task-context code differs: '+witness['name'])
    owner_offset=observer.field('C_BaseEntity','m_CBodyComponent')
    version_offset=observer.field('CBaseAnimGraphController','m_nSerializePoseRecipeVersionAG2')
    identity_names=('index','source_wire_handle','pawn_full_handle','pawn_entity','weapon_entity',
                    'active_weapon_full_handle','active_weapon_wire_handle')
    def identity():
        current=observer.bound_actor(actor['index'],actor['source_wire_handle'])
        io.require(all(current[k]==actor[k]for k in identity_names),'Task-context actor lifetime changed')
    def take():
        body=pointer(observer,actor['pawn_entity']+owner_offset)
        controller=body+p['controller_in_body_component']
        version=number(observer,controller+version_offset,'i')
        io.require(version==actor['animation']['pawn']['m_nSerializePoseRecipeVersionAG2']and version>=0,
                   'Task-context recipe version differs')
        instance=pointer(observer,controller+p['graph_instance_value_in_controller'])
        context=controller+p['context_in_controller']
        root=number(observer,context,'Q')
        validity=number(observer,context+p['validity_count_in_context'],'i')
        io.require(root!=0 and 0<validity<=4096,'Bound current serialization context required')
        width=number(observer,context+p['resource_width_in_context'],'I')
        io.require(1<=width<=16,'Bounded actual task resource-index width required')
        table=pointer(observer,context+p['resource_table_in_context'])
        header=read(observer,context+p['resource_header_in_context'],24)
        count,pad,header_pointer,capacity=struct.unpack('<iIQQ',header)
        io.require(header_pointer==table,'Task resource table pointer differs across reads')
        mask_width=number(observer,context+p['mask_width_in_context'],'I')
        io.require(1<=mask_width<=16,'Bounded actual task mask-index width required')
        mask_table=pointer(observer,context+p['mask_table_in_context'])
        mask_header=read(observer,context+p['mask_header_in_context'],24)
        mask_count,mask_pad,mask_pointer,mask_capacity=struct.unpack('<iIQQ',mask_header)
        io.require(mask_pointer==mask_table,'Task mask table pointer differs across reads')
        return dict(body_component=body,controller=controller,graph_instance=instance,context=context,
            recipe_version=version,recipe_version_low16=version&0xffff,recipe_version_high16=(version>>16)&0xffff,
            validity_root_raw=root,validity_count_at_a0=validity,resource_index_bits=width,resource_table=table,
            resource_header_hex=header.hex(),resource_vector_candidate=dict(count=count,pad=pad,capacity=capacity),
            mask_index_bits=mask_width,mask_table=mask_table,mask_header_hex=mask_header.hex(),
            mask_vector_candidate=dict(count=mask_count,pad=mask_pad,capacity=mask_capacity),
            resource_vector_layout_qualified=False,task_field_layout_qualified=False)
    before=observer.clock()
    io.require(all(before[k]==actor['raw_clock'][k]for k in('pointer','tick_candidate','time_candidate')),
               'Task context belongs to another pose tick/time')
    identity();first=take();second=take();identity();after=observer.clock()
    io.require(first==second and before==after,'Task serialization context/frame changed across paired reads')
    return dict(profile=ref,two_pass_equal=True,before_clock=before,after_clock=after,**first)
