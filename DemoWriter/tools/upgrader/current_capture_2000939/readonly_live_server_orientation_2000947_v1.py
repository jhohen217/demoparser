"""Read live server state through generation-checked server entity records.

Only the caller-owned Popen handle is used. Client pointers never become
server pointers. Each side is joined by its actual network lifetime handle.
"""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import math
import struct

from .readonly_pose_2000947_v1 import OwnedReader as ClientReader,ModuleInfo,projected_handle
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number,string,resolve


class OwnedReader(ClientReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.server_profile_ref,self.server_profile=io.document(io.SCRATCH/'live-server-orientation-profile-2000947-v1.json')
            p=self.server_profile;io.require(p['producer']==io.pin(p['producer']['path']),'Live server profile producer changed')
            modules=(W.HMODULE*1024)();needed=W.DWORD()
            io.require(self.kernel.K32EnumProcessModulesEx(self.handle,modules,C.sizeof(modules),C.byref(needed),3)and needed.value<=C.sizeof(modules),'Bounded owned module list required')
            found=[]
            for module in modules[:needed.value//C.sizeof(W.HMODULE)]:
                path=C.create_unicode_buffer(32768)
                io.require(self.kernel.K32GetModuleFileNameExW(self.handle,module,path,len(path)),'Owned module path required')
                if Path(path.value).name.lower()!='server.dll':continue
                info=ModuleInfo();io.require(self.kernel.K32GetModuleInformation(self.handle,module,C.byref(info),C.sizeof(info)),'Server image extent required')
                ref=io.pin(Path(path.value));io.require(ref==p['server'],'Exact loaded server image required')
                found.append(dict(base=info.base,image_size=info.size,**ref))
            io.require(len(found)==1,'One exact current server module required');self.server_module=found[0];self.server=self.server_module['base']
            for witness in p['witnesses']:
                raw=bytes.fromhex(witness['bytes']);io.require(read(self,self.server+int(witness['rva'],16),len(raw))==raw,'Loaded server resolver/clock/body code differs')
            io.require(number(self,self.server+p['fixed_step_rva'],'f')==p['fixed_step_seconds']==1/64,'Loaded fixed server update interval differs')
            for name,field in p['fields'].items():
                slot=self.server+int(field['field_record_rva'],16)
                io.require(string(self,pointer(self,slot,1))==field['name']and number(self,slot+16,'I')==field['offset'],'Loaded server field differs: '+name)
            schema=p['schemas']['CCSPlayerAnimationState'];slot=self.server+int(schema['class_record_rva'],16)
            io.require(string(self,pointer(self,slot+8,1))=='CCSPlayerAnimationState'and number(self,slot+32,'I')==0xe0,'Loaded complete state type differs')
        except BaseException:
            self.close();raise

    def _server_kind(self,entity,expected):
        base,size=self.server,self.server_module['image_size'];vtable=pointer(self,entity)
        io.require(base<=vtable<base+size,'Server primary vtable outside actual module')
        locator=pointer(self,vtable-8);raw=read(self,locator,24);signature,offset,_,type_rva,_,self_rva=struct.unpack('<6I',raw)
        io.require(signature==1 and offset==0 and locator-self_rva==base and type_rva<size,'Actual primary server RTTI locator required')
        io.require(string(self,base+type_rva+16)=='.?AV'+expected+'@@','Actual server entity class differs')
        return vtable

    def _server_entity(self,chunks,client_full_handle,kind):
        index=client_full_handle&0x7fff;record=pointer(self,chunks+8*(index//512))+112*(index%512)
        entity=pointer(self,record);handle=number(self,record+16,'I')
        io.require(projected_handle(handle)==projected_handle(client_full_handle)and resolve(self,chunks,handle)==(entity,record),
                   'Client/server network lifetime and server identity backlink differ')
        self._server_kind(entity,kind);return entity,record,handle

    def server_orientation(self,local):
        p=self.server_profile;chunks=pointer(self,self.server+p['chunks_global_rva']);globals_=pointer(self,self.server+p['globals_slot_rva'])
        tick=number(self,globals_+p['globals_tick_offset'],'i');io.require(0<=tick<10000000,'Bounded live global tick required')
        controller,controller_record,controller_handle=self._server_entity(chunks,local['controller_full_handle'],'CCSPlayerController')
        pawn,record,handle=self._server_entity(chunks,local['pawn_full_handle'],'CCSPlayerPawn')
        offsets={k:v['offset']for k,v in p['fields'].items()}
        pawn_handle=number(self,controller+offsets['controller_pawn'],'I');controller_back=number(self,pawn+offsets['controller'],'I')
        io.require(pawn_handle==handle and controller_back==controller_handle,'Actual server controller/pawn links differ')
        movement=pointer(self,pawn+offsets['movement']);state=movement+offsets['animation'];raw=read(self,state,0xe0)
        owner=struct.unpack_from('<Q',raw,0x48)[0]
        io.require(owner==pawn,'Live server animation state does not bind this pawn')
        scene=pointer(self,pawn+p['scene_in_entity']);io.require(pointer(self,scene+p['scene_owner_offset'])==pawn,'Server scene owner differs')
        scene_raw=read(self,scene+p['scene_absolute_angles'],12);eye_raw=read(self,pawn+offsets['eye'],12)
        health=number(self,pawn+offsets['health'],'i');flags=number(self,pawn+offsets['flags'],'I');simulation=number(self,pawn+offsets['simulation_tick'],'i')
        values={name:struct.unpack_from('<f',raw,offset)[0]for name,offset in(
            ('previous_aim_yaw',0x30),('previous_horizontal_speed',0x34),('maxspeed',0xa0),('horizontal_speed',0xa4),('aim_yaw',0xc4),('aim_pitch',0xc8),('body_yaw',0xd8))}
        angles=list(struct.unpack('<3f',scene_raw));eye=list(struct.unpack('<3f',eye_raw))
        io.require(health>0 and all(math.isfinite(v)for v in(*values.values(),*angles,*eye)),'Living finite server inputs required')
        io.require(read(self,state,0xe0)==raw and read(self,scene+p['scene_absolute_angles'],12)==scene_raw and read(self,pawn+offsets['eye'],12)==eye_raw
                   and pointer(self,pawn+offsets['movement'])==movement and pointer(self,pawn+p['scene_in_entity'])==scene
                   and number(self,controller+offsets['controller_pawn'],'I')==pawn_handle
                   and number(self,pawn+offsets['controller'],'I')==controller_back
                   and number(self,globals_+p['globals_tick_offset'],'i')==tick
                   and pointer(self,self.server+p['globals_slot_rva'])==globals_
                   and pointer(self,self.server+p['chunks_global_rva'])==chunks
                   and resolve(self,chunks,handle)==(pawn,record)and resolve(self,chunks,controller_handle)==(controller,controller_record),
                   'Live server state or generation changed across paired reads')
        return dict(global_tick_candidate=tick,simulation_tick=simulation,controller=controller,controller_full_handle=controller_handle,
                    pawn=pawn,pawn_full_handle=handle,client_full_handle=local['pawn_full_handle'],movement=movement,state_address=state,state_hex=raw.hex(),
                    values=values,scene_absolute_angles=angles,eye_angles=eye,health=health,flags=flags,ground_state=raw[0x19],current_move_type=raw[0x18],
                    flag58=raw[0x58],was_on_ground=raw[0x1c],fixed_step_seconds=p['fixed_step_seconds'],paired_state_equal=True,
                    source_generation_clock_equivalence_qualified=False,body_updater_call_observed=False)
