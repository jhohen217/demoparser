"""Paired named weapon-state input alongside the existing exact recoil/clock reader."""
import struct
from .readonly_live_server_recoil_2000947_v1 import OwnedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number,string


class OwnedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.stationary_ref,self.stationary=io.document(io.SCRATCH/'stationary-body-profile-2000947-v1.json')
            p=self.stationary;io.require(p['server']=={k:v for k,v in self.server_module.items()if k not in('base','image_size')},'Exact stationary server required')
            for witness in p['witnesses']:
                raw=bytes.fromhex(witness['bytes']);io.require(read(self,self.server+int(witness['rva'],16),len(raw))==raw,'Loaded stationary body code/constant changed')
            field=p['weapon_state_field'];slot=self.server+int(field['field_record_rva'],16)
            io.require(number(self,slot+16,'I')==field['offset']and string(self,pointer(self,slot,1))==field['name'],'Loaded named gameplay state differs')
        except BaseException:self.close();raise

    def server_orientation(self,local):
        row=super().server_orientation(local);raw=bytes.fromhex(row['state_hex']);weapon=struct.unpack_from('<Q',raw,self.stationary['weapon_pointer_state_offset'])[0]
        gameplay=None;value=None
        if weapon:
            self._server_kind(weapon,'CAK47')
            value=read(self,weapon+self.stationary['weapon_state_field']['offset'],4)
            gameplay=struct.unpack('<i',value)[0];io.require(0<=gameplay<65536,'Bounded named current AK gameplay state required')
        io.require(read(self,row['state_address'],0xe0)==raw and (weapon==0 or read(self,weapon+self.stationary['weapon_state_field']['offset'],4)==value),
            'Stationary body/weapon state changed across paired observation')
        row['stationary_weapon_input']=dict(weapon=weapon,gameplay_state=gameplay,raw_hex=None if value is None else value.hex(),
            class_name='CAK47'if weapon else None,field=self.stationary['weapon_state_field']['name'],outer_paired_equal=True)
        return row
