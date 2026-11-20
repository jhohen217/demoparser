"""Observe the schema-bound native task vector header, without dereferencing it.

Raw header words are candidates only. The purpose is to distinguish recorded
resident state from the client's currently exposed state during demo seeks.
This does not identify the rendered interpolation sample or an invalid pose.
"""
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,number,pointer

CLIENT_SHA='99A6720B29D8B477D55F0A2D7FD4333B5DF13F354BA723804E996BEAD1231AA8'


def task_wire_state(observer,actor,*,read_data=False):
    return read_paired_wire_state(observer,actor,client_sha=CLIENT_SHA,controller_offset=0x510,
                                  read_data=read_data)


def read_paired_wire_state(observer,actor,*,client_sha,controller_offset,read_data=False):
    io.require(observer.modules['client.dll']['sha256']==client_sha,'Task wire-state client differs')
    owner=observer.field('C_BaseEntity','m_CBodyComponent')
    dynamic=observer.field('CBaseAnimGraphController','m_SerializePoseRecipeAG2Dynamic')
    version=observer.field('CBaseAnimGraphController','m_nSerializePoseRecipeVersionAG2')
    keys=('index','source_wire_handle','pawn_full_handle','pawn_entity','weapon_entity',
          'active_weapon_full_handle','active_weapon_wire_handle')
    def identity():
        current=observer.bound_actor(actor['index'],actor['source_wire_handle'])
        io.require(all(current[k]==actor[k]for k in keys),'Task wire-state actor generation changed')
    def take():
        body=pointer(observer,actor['pawn_entity']+owner);controller=body+controller_offset
        raw=read(observer,controller+dynamic,24)
        result=dict(body_component=body,controller=controller,dynamic_field_offset=dynamic,
                    version=number(observer,controller+version,'i'),dynamic_header_hex=raw.hex(),
                    dynamic_header_u32=list(struct.unpack('<6I',raw)))
        if read_data:
            count,pad,data,capacity=struct.unpack('<IIQQ',raw)
            io.require(pad==0 and count<=512 and count<=capacity<=4096,'Bounded candidate task byte vector required')
            result['candidate_dynamic_data_hex']=read(observer,data,count).hex()if count else ''
        return result
    before=observer.clock();identity();first=take();second=take();identity();after=observer.clock()
    io.require(first==second and all(before[k]==after[k]for k in('pointer','tick_candidate','time_candidate')),
               'Task wire-state changed across paired reads')
    return dict(**first,before_clock=before,after_clock=after,two_pass_equal=True,
                dynamic_container_layout_qualified=False,vector_data_read=read_data,rendered_phase_qualified=False)
