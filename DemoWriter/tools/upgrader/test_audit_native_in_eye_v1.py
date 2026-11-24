import unittest

from .audit_native_in_eye_v1 import presentation


class NativeInEyeTests(unittest.TestCase):
    def test_matching_hud_scene_requires_a_distinct_visibility_response(self):
        model = 'weapons/models/awp/weapon_snip_awp.vmdl'
        selected = dict(model=model, ready=True, parent_role='hud_arms')
        hud = dict(arms=dict(model='agents/models/tm_phoenix/tm_phoenix.vmdl', ready=True),
                   selected_weapon=selected, weapons=[selected], world_weapon=model)
        identity = dict(hud=hud, values={'m_iItemDefinitionIndex': 9}, two_pass_equal=True)
        pixels = dict(tick=6091, frames_saved=0, measured_in_memory=3, viewmodel_control_restored=True,
                      toggle_changed_gt8=236, repeat_changed_gt8=910, bounds=[86, 0, 584, 118])
        score = presentation(6091, identity, pixels)
        self.assertFalse(score['passed'])
        self.assertTrue(score['checks']['held_model_matches'])
        self.assertFalse(score['checks']['viewmodel_changes_pixels'])
        pixels['toggle_changed_gt8'] = 10000
        self.assertTrue(presentation(6091, identity, pixels)['passed'])
        hud['weapons'].append(dict(model='weapons/models/c4/weapon_c4.vmdl', ready=True))
        self.assertFalse(presentation(6091, identity, pixels)['checks']['one_ready_hud_weapon'])


if __name__ == '__main__':
    unittest.main()
