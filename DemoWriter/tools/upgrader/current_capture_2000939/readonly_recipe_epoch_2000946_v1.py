"""Retain the coherent resident recipe bytes beside a paired cached pose.

Uses the existing qualified current reader and task-vector access only.
Resident network state is not asserted to be the cached bone evaluation epoch.
"""
import hashlib
from .readonly_clocked_pose_2000946_v1 import ClockedReader
from .readonly_task_wire_state_2000946_v1 import task_wire_state
from ..current_capture_2000938 import destination_dockcase_v1 as io

CLOCK_KEYS=('pointer','frame_candidate','tick_candidate','time_candidate')
IDENTITY_KEYS=('index','source_wire_handle','pawn_full_handle','pawn_entity','weapon_entity',
               'active_weapon_full_handle','active_weapon_wire_handle','pawn','weapon','graph_fields')


def annotate(first,second,wire_before,wire_after,after_clock):
    before=first['raw_clock']
    clocks=[first['after_clock'],second['raw_clock'],second['after_clock'],after_clock]
    for wire in (wire_before,wire_after):
        io.require(wire['two_pass_equal']and wire['vector_data_read'],'Paired full resident vector required')
        clocks.extend((wire['before_clock'],wire['after_clock']))
    io.require(all(all(c[k]==before[k]for k in CLOCK_KEYS)for c in clocks),
               'Recipe/pose frame/clock changed across paired reads')
    io.require(all(first[k]==second[k]for k in IDENTITY_KEYS)and wire_before==wire_after,
               'Recipe or cached pose changed across paired reads')
    graph=first['graph_fields'];wire=wire_before
    io.require('_observed_recipe_wire'not in graph,'Resident recipe annotation collision')
    io.require(graph['m_nAnimationAlgorithm']==2 and graph['m_nSerializePoseRecipeVersionAG2']==wire['version'],
               'Resident recipe graph/version differs')
    data=bytes.fromhex(wire['candidate_dynamic_data_hex']);count=wire['dynamic_header_u32'][0]
    io.require(4<=len(data)==count<=512 and data.hex()==wire['candidate_dynamic_data_hex'],
               'Exact bounded nonempty native recipe bytes required')
    annotation=dict(schema='paired-resident-recipe-observation.2000946.v1',native_graph_member=False,
        version=wire['version'],active_slot=graph['m_nSerializePoseRecipeAG2ActiveSlot'],
        bytes=len(data),data_hex=data.hex(),sha256=hashlib.sha256(data).hexdigest().upper(),
        full_recipe_and_pose_bracket_equal=True,bone_evaluation_epoch_qualified=False,
        dynamic_container_layout_qualified=wire['dynamic_container_layout_qualified'])
    return dict(first,graph_fields=dict(graph,_observed_recipe_wire=annotation))


class RecipeEpochReader(ClockedReader):
    def _recipe_bracket(self,first):
        before=task_wire_state(self,first,read_data=True)
        second=super().fast_actor(first)
        after=task_wire_state(self,second,read_data=True)
        return annotate(first,second,before,after,self.clock())

    def actor(self,*args,**kwargs):
        return self._recipe_bracket(super().actor(*args,**kwargs))

    def fast_actor(self,*args,**kwargs):
        return self._recipe_bracket(super().fast_actor(*args,**kwargs))
