"""Observe the typed movement-state owner inside an existing paired pose read.

An uninitialized state is evidence too. No getter, updater or setter is called;
the observation is not a simulation of the server's graph generation.
"""
import math
from pathlib import Path
import struct

from .readonly_combined_pose_phase_2000947_v6 import CombinedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer


class CombinedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.orientation_ref,self.orientation_profile=io.document(io.SCRATCH/'body-yaw-updater-static-2000947-v1.json')
            p=self.orientation_profile
            io.require(p['producer']==io.pin(p['producer']['path'])and p['client']['sha256']==self.modules['client.dll']['sha256']
                       and p['state_schema']['size']==0xe0 and p['owner_fields']==dict(movement_services_in_pawn=0x1330,animation_state_in_services=0x310),
                       'Exact named current movement/animation-state layout required')
            for witness in p['witnesses']:
                raw=bytes.fromhex(witness['bytes'])
                io.require(read(self,self.client+int(witness['rva'],16),len(raw))==raw,'Loaded body-orientation dataflow differs')
        except BaseException:
            self.close();raise

    def _orientation_inputs(self,actor):
        pawn=actor['pawn_entity'];movement=pointer(self,pawn+0x1330);io.require(movement!=0,'Named movement component required')
        state=movement+0x310;raw=read(self,state,0xe0)
        io.require(pointer(self,pawn+0x1330)==movement,'Movement owner changed across paired reads')
        values={name:struct.unpack_from('<f',raw,offset)[0]for name,offset in(
            ('previous_aim_yaw',0x30),('previous_horizontal_speed',0x34),('maxspeed_candidate',0xa0),
            ('horizontal_speed_candidate',0xa4),('aim_yaw',0xc4),('aim_pitch',0xc8),('selected_body_yaw',0xd8))}
        io.require(all(math.isfinite(v)for v in values.values()),'Finite current movement-state inputs required')
        linked_pawn=struct.unpack_from('<Q',raw,0x48)[0]
        io.require(linked_pawn in(0,pawn),'Animation state refers to another pawn')
        return dict(profile=self.orientation_ref,movement_component=movement,state_address=state,state_hex=raw.hex(),
                    state_pawn_pointer=linked_pawn,state_pawn_initialized=linked_pawn==pawn,
                    ground_state=raw[0x19],current_move_type=raw[0x18],flag58=raw[0x58],
                    was_on_ground=raw[0x1c],values=values,server_state_generation_observed=False,
                    update_call_observed=False,source_recoil_mapping_qualified=False)

    def _body_history(self,actor):
        before=self._orientation_inputs(actor);result=super()._body_history(actor);after=self._orientation_inputs(actor)
        io.require(before==after,'Body orientation inputs changed across paired reads')
        result['movement_orientation_inputs']=before
        return result
