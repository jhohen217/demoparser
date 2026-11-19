"""Add paired named scene origins to diagnose the reversal runway."""
import math
import struct
from .readonly_live_server_ground_2000947_v1 import OwnedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number,string


class OwnedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.origin_field=next(v for v in self.server_profile['schemas']['CGameSceneNode']['fields']if v['name']=='m_vecAbsOrigin')
            field=self.origin_field;slot=self.server+int(field['field_record_rva'],16)
            io.require(number(self,slot+16,'I')==field['offset']and string(self,pointer(self,slot,1))==field['name'],'Actual named scene origin differs')
        except BaseException:self.close();raise

    def server_orientation(self,local):
        row=super().server_orientation(local);scene=pointer(self,row['pawn']+self.server_profile['scene_in_entity'])
        raw=read(self,scene+self.origin_field['offset'],12);value=list(struct.unpack('<3f',raw))
        io.require(all(math.isfinite(v)and abs(v)<100000 for v in value),'Finite scene origin required')
        io.require(read(self,row['state_address'],0xe0).hex()==row['state_hex']
            and pointer(self,row['pawn']+self.server_profile['scene_in_entity'])==scene
            and read(self,scene+self.origin_field['offset'],12)==raw,'Scene origin/body state changed across paired observation')
        row['server_scene_origin']=value;return row
