"""Bind jump-pulse writers and actual network movement type on the owned server."""
from .readonly_live_server_ground_2000947_v2 import OwnedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number,string


class OwnedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.pulse_ref,self.pulse=io.document(io.SCRATCH/'air-action-pulse-profile-2000947-v1.json')
            io.require(self.pulse['server']=={k:v for k,v in self.server_module.items()if k not in('base','image_size')},'Exact pulse-writer server required')
            for function in self.pulse['functions']:
                for witness in function['instructions']:
                    raw=bytes.fromhex(witness['bytes']);io.require(read(self,self.server+int(witness['rva'],16),len(raw))==raw,'Actual jump pulse-writer code differs')
            self.move_type_field=next(v for v in self.server_profile['schemas']['CBaseEntity']['fields']if v['name']=='m_MoveType')
            f=self.move_type_field;slot=self.server+int(f['field_record_rva'],16)
            io.require(number(self,slot+16,'I')==f['offset']and string(self,pointer(self,slot,1))==f['name'],'Actual network move-type field differs')
        except BaseException:self.close();raise

    def server_orientation(self,local):
        row=super().server_orientation(local);address=row['pawn']+self.move_type_field['offset'];value=number(self,address,'B')
        io.require(read(self,row['state_address'],0xe0).hex()==row['state_hex']and number(self,address,'B')==value,
            'Network move type changed across paired selector read')
        row['network_move_type']=value;return row
