import json
import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_r22_airborne_draw_handoff_v1 import source_air_trees
from .compile_airborne_draw_handoff_v1 import AirborneBlend, LandingBlend, compile_handoff, draw_exit_label
from .compile_crouched_jump_body_v1 import compile_body_blend
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


class AirborneDrawHandoffTests(unittest.TestCase):
    def test_handoff_starts_at_weapon_state_edge(self):
        self.assertEqual(draw_exit_label({42:11,43:50,44:50},43),43)
        for states in ({42:10,43:50}, {42:11,43:11,44:50}, {42:11,43:50,44:11,45:50}):
            with self.subTest(states=states), self.assertRaises(ValueError):
                draw_exit_label(states,43)

    def test_target_aim_and_mask_survive_a_new_draw_graph(self):
        topology = bytes.fromhex('3543382084700639a284700e422605a55608a739c49e832502')
        payload = bytes.fromhex(
            'f02d0200cb1286d00100806247000ac601280e41291200003500000aff03a072'
            '6bf6ff01f04b55c3d2ab061450000076f9fd03fcef0c04'
        )
        mapping = ResourceIndexMap(json.loads(DEFAULT_PROFILE.read_text(encoding='utf8')))
        context = dict(mapping.context(2),recipe_version=2)
        top,new_payload = compile_handoff(topology,payload,context,mapping,direction=138,
            motion=AirborneBlend(47530,40213,2879,230),crouch_weight=20,draw_weight=235,draw_clock=60630,age=1)
        before,after = (decode(t,p,context) for t,p in ((topology,payload),(top,new_payload)))
        self.assertEqual(before['payload']['opaque_tail_raw'],after['payload']['opaque_tail_raw'])
        values = {f['name']:f['raw'] for f in after['payload']['fields']}
        self.assertEqual(values['task20.blend.weight_raw8'],235)
        self.assertEqual(values['task20.mask.op0.named_index'],0)
        self.assertEqual(values['task19.sample.normalized_time_raw16'],60630)
        self.assertEqual(mapping.resource_name(values['task0.sample.resource_index'],2).rsplit('/',1)[-1],
                         'inair_n_rifle.vnmclip_c')
        pre = [f['raw'] for f in before['payload']['fields'] if '.aim.' in f['name'] or '.snap.' in f['name']]
        self.assertEqual(pre,[v for k,v in values.items() if '.aim.' in k or '.snap.' in k])

        source = compile_body_blend(topology,payload,context,standing_root=5,
            crouch_samples=[(252,5120),(947,5120)],direction_weight=135,crouch_weight=20)
        trees = source_air_trees(*source,context,mapping)
        self.assertEqual(trees,(('n','e',135),('n','e',135)))
        directed = compile_handoff(topology,payload,context,mapping,direction=138,
            motion=AirborneBlend(47530,40213,2879,230),crouch_weight=20,
            draw_weight=235,draw_clock=60630,age=1,direction_trees=trees)
        fields = {f['name']:f['raw'] for f in decode(*directed,context)['payload']['fields']}
        self.assertEqual({k:(values[k],v) for k,v in fields.items() if v!=values[k]},
                         {f'task{i}.blend.weight_raw8':(138,135) for i in (2,5,9,12)})

    def test_landing_keeps_the_target_ground_motion(self):
        topology = bytes.fromhex('3543382084234608a798700e3a2485701643aa05e49e832502')
        payload = bytes.fromhex(
            '0c2e0200a5fdff73f8ff2fa2beffff65518c1204354a1068c6510205148a0400400d'
            '0000c7ff002021cae01f00e0aae33f0000e740'
        )
        mapping = ResourceIndexMap(json.loads(DEFAULT_PROFILE.read_text(encoding='utf8')))
        context = dict(mapping.context(2),recipe_version=2)
        top,new_payload = compile_handoff(topology,payload,context,mapping,direction=138,
            motion=AirborneBlend(65535,65535,51288,86),crouch_weight=56,draw_weight=0,draw_clock=None,
            age=29,landing=LandingBlend(80,0))
        before,after = (decode(t,p,context) for t,p in ((topology,payload),(top,new_payload)))

        def motions(graph):
            cells = {f['name']:f['raw'] for f in graph['payload']['fields']}
            return {mapping.resource_name(cells[f'task{i}.sample.resource_index'],2).rsplit('/',1)[-1]:
                    cells[f'task{i}.sample.normalized_time_raw16']
                    for i,t in enumerate(graph['tasks']) if t['type_id']==1}

        old,new = motions(before),motions(after)
        ground = {clip:time for clip,time in old.items() if clip.startswith(('walk_','run_'))}
        self.assertEqual(len(ground),3)
        self.assertEqual({clip:new[clip] for clip in ground},ground)
        self.assertEqual(new['jump_additive_land_rifle.vnmclip_c'],0)
        self.assertNotIn('jump_additive_start_rifle.vnmclip_c',new)
