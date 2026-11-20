import json
import unittest

from .build_r22_airborne_draw_handoff_v1 import decoded_cells
from .continue_landing_into_jump_v1 import LAND, continue_landing, plant_ground_motion
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


class LandingContinuationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping = ResourceIndexMap(json.loads(DEFAULT_PROFILE.read_text(encoding='utf8')))
        cls.context = dict(cls.mapping.context(2),recipe_version=2)

    def test_rejump_uses_live_ground_and_new_jump_tasks(self):
        top = bytes.fromhex('b543382084234608a798700e0a27a9435608a7b9701e3c2c06246708a75a44afc32503')
        payload = bytes.fromhex(
            '0f2e0200cd00184c066080283300836216304a04c528012c0a460931b201005080c209804269000a'
            '88ea03502826a1480080ff01400251c6c4ab0609fe01002638fe0300700e04'
        )
        compiled = continue_landing(top,payload,self.context,self.mapping,phase=4851,first_jump_label=True)
        old,old_fields,old_samples = decoded_cells(top,payload,self.context,self.mapping)
        new,new_fields,new_samples = decoded_cells(*compiled,self.context,self.mapping)
        self.assertTrue(any(name.startswith('inair_') for name,_ in old_samples.values()))
        self.assertEqual(list(new_samples.values()),
                         [(name,4851 if name==LAND else time) for name,time in old_samples.values()
                          if not name.startswith('inair_')])
        self.assertEqual(old['payload']['opaque_tail_raw'],new['payload']['opaque_tail_raw'])
        self.assertEqual([v for k,v in old_fields.items() if '.aim.' in k or '.snap.' in k],
                         [v for k,v in new_fields.items() if '.aim.' in k or '.snap.' in k])
        with self.assertRaises(ValueError):
            continue_landing(top,payload,self.context,self.mapping,phase=3234,first_jump_label=True)
        planted = plant_ground_motion(*compiled,self.context,self.mapping,phase=7680,grounded=False)
        _,_,planted_samples = decoded_cells(*planted,self.context,self.mapping)
        self.assertEqual(list(planted_samples.values()),[('planted_start_n_rifle',7680),*(
            (name,time) for name,time in new_samples.values() if not name.startswith(('run_','walk_','idle_rifle'))
        )])
        with self.assertRaises(ValueError):
            plant_ground_motion(*compiled,self.context,self.mapping,phase=7680,grounded=True)

    def test_following_frames_only_change_the_residual_landing_clock(self):
        top = bytes.fromhex('5543382084234638a484700e0a27a9635640ac85701e442e3a5926')
        payload = bytes.fromhex(
            '102e020016d85c046573012c0a9b0b31b20100a0e00480a234000a44f501501403522400c0ff'
            '002081f263e2aa0610ff0000131cff0100380702'
        )
        new_top,new_payload = continue_landing(top,payload,self.context,self.mapping,phase=6467,first_jump_label=False)
        self.assertEqual(new_top,top)
        _,old,_ = decoded_cells(top,payload,self.context,self.mapping)
        _,new,_ = decoded_cells(new_top,new_payload,self.context,self.mapping)
        self.assertEqual({k:(v,new[k]) for k,v in old.items() if v!=new[k]},
                         {'task15.sample.normalized_time_raw16':(8084,6467)})
