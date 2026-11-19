"""Read actual/network types and every setter input on an owned pawn."""
from .readonly_live_server_selector_2000947_v1 import OwnedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,number,pointer,string


class OwnedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.actual_type_ref,self.actual_type_profile=io.document(io.SCRATCH/'actual-move-type-profile-2000947-v1.json')
            p=self.actual_type_profile
            io.require(p['server']=={k:v for k,v in self.server_module.items()if k not in('base','image_size')},'Exact actual-type server required')
            for function in p['functions'].values():
                for w in function['instructions']:
                    raw=bytes.fromhex(w['bytes']);io.require(read(self,self.server+int(w['rva'],16),len(raw))==raw,'Loaded actual-type setter/helper differs')
            for f in p['fields'].values():
                slot=self.server+int(f['field_record_rva'],16)
                io.require(number(self,slot+16,'I')==f['offset']and string(self,pointer(self,slot,1))==f['name'],'Loaded named actual-type field differs')
            vt=self.server+int(p['primary_pawn_vtable'],16)
            io.require(pointer(self,vt+0x558)==self.server+0xb56a90,'Loaded relocated pawn predicate differs')
        except BaseException:self.close();raise

    def server_orientation(self,local):
        row=super().server_orientation(local);p=self.actual_type_profile;f=p['fields'];pawn=row['pawn'];controller=row['controller']
        scene=pointer(self,pawn+int(p['scene_pointer_offset'],16))
        parent=number(self,scene+f['scene_parent']['offset'],'Q')
        owner=number(self,parent+f['scene_owner']['offset'],'Q')if parent else 0
        actual=number(self,pawn+f['actual']['offset'],'B');network=number(self,pawn+f['network']['offset'],'B')
        noclip=number(self,controller+f['noclip']['offset'],'B');done=read(self,pawn+f['move_done']['offset'],4)
        io.require(noclip in(0,1)and network==row['network_move_type'],'Exact named setter inputs required')
        vt=pointer(self,pawn);io.require(vt==self.server+int(p['primary_pawn_vtable'],16),'Exact pawn predicate binding required')
        io.require(read(self,row['state_address'],0xe0).hex()==row['state_hex']
            and number(self,pawn+f['actual']['offset'],'B')==actual and number(self,pawn+f['network']['offset'],'B')==network
            and number(self,controller+f['noclip']['offset'],'B')==noclip and read(self,pawn+f['move_done']['offset'],4)==done
            and pointer(self,pawn+int(p['scene_pointer_offset'],16))==scene and number(self,scene+f['scene_parent']['offset'],'Q')==parent
            and(not parent or number(self,parent+f['scene_owner']['offset'],'Q')==owner)
            and number(self,pawn+f['controller']['offset'],'I')==row['controller_full_handle']
            and number(self,pointer(self,self.server+self.server_profile['globals_slot_rva'])+self.server_profile['globals_tick_offset'],'i')==row['global_tick_candidate'],
            'Actual-type decision inputs changed across paired read')
        row['actual_type_inputs']=dict(network_move_type=network,parent_has_owner=bool(owner),is_player_pawn=True,
            controller_resolved=True,controller_noclip=bool(noclip),move_done_time=None)
        row['actual_move_type']=actual
        row['actual_type_raw']=dict(scene=scene,parent=parent,parent_owner=owner,controller_noclip=noclip,move_done_time_hex=done.hex())
        # Keep a finite JSON value only when needed by the parented type6 branch.
        if owner and network==6:
            import struct
            row['actual_type_inputs']['move_done_time']=struct.unpack('<f',done)[0]
        return row
