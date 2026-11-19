"""Paired server recoil/clock inputs surrounding a generation-bound movement state."""
import math
import struct
from .readonly_live_server_orientation_2000947_v2 import OwnedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number,string

class OwnedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.server_recoil_ref,self.server_recoil=io.document(io.SCRATCH/'live-server-recoil-profile-2000947-v1.json')
            p=self.server_recoil;io.require(p['server']=={k:v for k,v in self.server_module.items()if k not in('base','image_size')}
                and p['orientation_profile']==self.server_profile_ref and p['producer']==io.pin(p['producer']['path']),'Exact loaded recoil declaration required')
            for witness in p['witnesses']:
                raw=bytes.fromhex(witness['bytes']);io.require(read(self,self.server+int(witness['rva'],16),len(raw))==raw,'Loaded recoil clock/caller differs')
            for field in [*p['service_schema']['fields'],*p['pawn_service_fields'].values()]:
                slot=self.server+int(field['field_record_rva'],16)
                io.require(number(self,slot+16,'I')==field['offset']and string(self,pointer(self,slot,1))==field['name'],
                    'Loaded recoil field name/offset differs')
        except BaseException:
            self.close();raise

    def server_orientation(self,local):
        result=super().server_orientation(local);p=self.server_recoil;pawn=result['pawn'];saved=[]
        def hold(address,size):
            data=read(self,address,size);saved.append((address,data));return data
        punch=pointer(self,pawn+p['pawn_service_fields']['m_pAimPunchServices']['offset'])
        raw=hold(punch,0xe8);io.require(pointer(self,punch)==self.server+p['primary_vtables']['punch']and struct.unpack_from('<Q',raw,p['service_owner'])[0]==pawn,'Actual owned punch service required')
        damage=number(self,pawn+p['pawn_service_fields']['m_pDamageReactServices']['offset'],'Q');damage_raw=None
        if damage:
            io.require(pointer(self,damage)==self.server+p['primary_vtables']['damage'],'Actual primary damage service required')
            damage_raw=hold(damage+0x38,0x1c)
            io.require(struct.unpack_from('<Q',damage_raw)[0]==pawn,'Damage service owner differs')
        bypass=struct.unpack_from('<I',damage_raw,0x18)[0]if damage_raw else 0
        identity=pointer(self,pawn+0x10);world=struct.unpack('<i',hold(identity+p['identity_world'],4))[0]
        globals_=pointer(self,self.server+p['globals_slot']);clock_raw=hold(globals_+p['global_tick'],16)
        tick=struct.unpack_from('<i',clock_raw)[0];fraction=struct.unpack_from('<f',clock_raw,12)[0]
        io.require(tick==result['global_tick_candidate']and math.isfinite(fraction)and 0<=fraction<1,'Coherent normalized server clock required')
        rules=number(self,self.server+p['rules_global'],'Q');rules_data=None;rules_raw=None
        if rules:
            io.require(pointer(self,rules)==self.server+p['primary_vtables']['rules']and
                pointer(self,pointer(self,rules)+p['rules_clock_slot'])==self.server+p['rules_clock_method'],'RTTI-bound actual server pause method required')
            rules_raw=hold(rules+0xc0,12);total,start,paused=struct.unpack_from('<iiB',rules_raw)
            io.require(paused in(0,1),'Actual pause bool required')
            rules_data=dict(pointer=rules,total_paused_ticks=total,pause_start_tick=start,game_paused=bool(paused),raw12_hex=rules_raw.hex())
        values=dict(predictable=dict(angle=list(struct.unpack_from('<3f',raw,0x50)),velocity=list(struct.unpack_from('<3f',raw,0x5c)),time=dict(tick=struct.unpack_from('<i',raw,0x48)[0],fraction=struct.unpack_from('<f',raw,0x4c)[0])),
            unpredictable=dict(angle=list(struct.unpack_from('<3f',raw,0xa4)),time=dict(tick=struct.unpack_from('<i',raw,0xa0)[0],fraction=0.)))
        io.require(all(math.isfinite(v)for branch in values.values()for v in [*branch['angle'],branch['time']['fraction'],*branch.get('velocity',[])]),'Finite server recoil bases required')
        chunks=pointer(self,self.server+self.server_profile['chunks_global_rva'])
        io.require(self._server_entity(chunks,local['pawn_full_handle'],'CCSPlayerPawn')[0]==pawn and
            read(self,result['state_address'],0xe0).hex()==result['state_hex']and
            read(self,pawn+self.server_profile['fields']['eye']['offset'],12)==struct.pack('<3f',*result['eye_angles'])and
            pointer(self,pawn+p['pawn_service_fields']['m_pAimPunchServices']['offset'])==punch and
            number(self,pawn+p['pawn_service_fields']['m_pDamageReactServices']['offset'],'Q')==damage and
            pointer(self,pawn+0x10)==identity and pointer(self,self.server+p['globals_slot'])==globals_ and
            number(self,self.server+p['rules_global'],'Q')==rules and all(read(self,address,len(data))==data for address,data in saved),
            'Server recoil/clock/eye/state changed across the outer bracket')
        result['server_recoil']=dict(service=punch,service_hex=raw.hex(),damage_service=damage,damage_hex=damage_raw.hex()if damage_raw else None,
            damage_bypass_raw=bypass,identity=identity,owner_world=world,global_clock_hex=clock_raw.hex(),global_tick=tick,
            global_fraction=fraction,rules=rules_data,**values,outer_paired_equal=True)
        return result
