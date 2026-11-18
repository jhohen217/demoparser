"""Pair the actual registered prediction mode and named pawn/weapon flags."""
from pathlib import Path
import struct

from .readonly_typed_component_epochs_2000946_v1 import TypedComponentReader
from .readonly_recipe_epoch_2000946_v1 import CLOCK_KEYS
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,number

PROFILE=Path(__file__).parents[1]/'profiles/demo_prediction_2000946_v1.json'
PROFILE_SHA='6FC009C16FA1C939A73C415EC8115795F0CFD458B4BA9AD6C6E7F7279AE2AC26'


class PredictionStateReader(TypedComponentReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.prediction_ref,self.prediction=io.document(PROFILE)
            p=self.prediction
            io.require(self.prediction_ref['sha256']==PROFILE_SHA and self.modules['client.dll']['sha256']==p['client']['sha256'],
                       'Exact loaded prediction code profile required')
            for span in p['spans']:
                code=bytes.fromhex(span['bytes'])
                io.require(read(self,self.client+int(span['rva'],16),len(code))==code,'Loaded prediction instruction witness differs')
            io.require(self.field('C_BaseEntity','m_bPredictable')==p['predictable_field']['offset'],
                       'Named predictable flag offset differs')
            self.predictable_offset=p['predictable_field']['offset']
        except BaseException:
            self.close();raise

    def _prediction_state(self,actor):
        p=self.prediction;raw=read(self,self.client+p['object_rva'],16);handle,data=struct.unpack('<QQ',raw)
        io.require(handle!=0xffffffffffffffff and 0x10000<=data<=0x7fffffffffff-0x60 and data%8==0,
                   'Registered current demo-prediction object required')
        typ=number(self,data+p['type_word_offset'],'h');value=number(self,data+p['value_i32_offset'],'i')
        io.require(typ==p['type_index']and value in p['allowed_values'],'Registered prediction type/value differs')
        flags={role:number(self,actor[role+'_entity']+self.predictable_offset,'B')for role in ('pawn','weapon')}
        io.require(all(v in(0,1)for v in flags.values()),'Actual named predictable booleans required')
        io.require(read(self,self.client+p['object_rva'],16)==raw,'Prediction control pointer changed across paired reads')
        return dict(profile=self.prediction_ref,registered_object_raw16=raw.hex(),type_i16=typ,value_i32=value,
                    named_predictable_flags=flags)

    def _recipe_bracket(self,first):
        before=self._prediction_state(first);actor=super()._recipe_bracket(first);after=self._prediction_state(actor)
        clock=self.clock()
        io.require(before==after and all(clock[k]==actor['raw_clock'][k]for k in CLOCK_KEYS),
                   'Prediction state/pose changed across paired reads')
        io.require('_demo_prediction_state'not in actor['graph_fields'],'Prediction annotation collision')
        return dict(actor,graph_fields=dict(actor['graph_fields'],_demo_prediction_state=dict(
            schema='paired-demo-prediction-state.2000946.v1',native_graph_member=False,**before,
            two_pass_equal=True,bone_completion_timestamp_qualified=False)))
