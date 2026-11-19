"""Pair actual movement-service intent with the complete raw animation state."""
import struct
from .readonly_live_server_stationary_2000947_v2 import OwnedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number,string


class OwnedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.ground_ref,self.ground=io.document(io.SCRATCH/'ground-body-profile-2000947-v1.json');p=self.ground
            io.require(p['server']=={k:v for k,v in self.server_module.items()if k not in('base','image_size')},'Exact ground controller image required')
            for witness in p['witnesses']:
                raw=bytes.fromhex(witness['bytes']);io.require(read(self,self.server+int(witness['rva'],16),len(raw))==raw,'Actual ground code/table differs')
            for field in p['fields'].values():
                slot=self.server+int(field['field_record_rva'],16)
                io.require(number(self,slot+16,'I')==field['offset']and string(self,pointer(self,slot,1))==field['name'],'Actual intent field name/offset differs')
        except BaseException:self.close();raise

    def server_orientation(self,local):
        row=super().server_orientation(local);p=self.ground;movement=row['movement']
        intent=read(self,movement+p['fields']['forward']['offset'],8)
        duck=read(self,movement+p['fields']['duck']['offset'],4)
        io.require(read(self,row['state_address'],0xe0).hex()==row['state_hex']
            and read(self,movement+p['fields']['forward']['offset'],8)==intent
            and read(self,movement+p['fields']['duck']['offset'],4)==duck,'Ground state/intent/duck changed across paired read')
        row['ground_motion_inputs']=dict(forward=struct.unpack_from('<f',intent)[0],left=struct.unpack_from('<f',intent,4)[0],
            duck=struct.unpack('<f',duck)[0],intent_raw_hex=intent.hex(),duck_raw_hex=duck.hex(),outer_paired_equal=True)
        return row
