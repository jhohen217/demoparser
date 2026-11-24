import unittest
from .body_aim_event_inputs_v1 import AimEventInputs,ACTION_BLEND_IDS
from .test_body_draw_event_inputs_v1 import clip


class AimEventsTests(unittest.TestCase):
    def model(self,event='WPN_IK_ACTION_ENDING',marker=True):
        name='animation/anims/world/arbitrary.vnmclip_c';meta=clip(.5 if marker else None)
        if marker:meta['m_events'][0]['m_ID']=event
        return AimEventInputs({name:meta},dict(schema='body-deploy-event-rules.v1',clips={})),name

    def test_all_five_source_actions_obey_ending_window_and_unrelated_actions_do_not_blend(self):
        model,name=self.model()
        for action in ACTION_BLEND_IDS:
            with self.subTest(action=action):
                self.assertTrue(model.derive(action,[(name,1000)])['action_active'])
                row=model.derive(action,[(name,40000)])
                self.assertTrue(row['action_ending']);self.assertFalse(row['action_active'])
        for action in ('','action_fire','action_throw','action_inspect','action_c4_plant'):
            self.assertFalse(model.derive(action,[(name,1000)])['action_active'])

    def test_grenade_clip_hand_event_is_independent_of_action_blend(self):
        model,name=self.model('WPN_DISABLE_HAND_IK')
        self.assertTrue(model.derive('action_throw',[(name,1000)])['hand_enabled'])
        row=model.derive('action_throw',[(name,40000)])
        self.assertFalse(row['hand_enabled']);self.assertFalse(row['action_active'])
        self.assertTrue(model.derive('action_throw',[(name,65535)])['hand_enabled'])

    def test_marker_free_actions_use_explicit_source_id_and_invalid_phase_refuses(self):
        model,name=self.model(marker=False)
        self.assertTrue(model.derive('action_deploy',[(name,50000)])['action_active'])
        self.assertFalse(model.derive('',[(name,50000)])['action_active'])
        for value in (None,True,1):
            with self.assertRaises(ValueError):model.derive(value,[(name,50000)])
        for value in (-1,65536,1000.,True):
            with self.assertRaises(ValueError):model.derive('action_reload',[(name,value)])

    def test_outgoing_draw_does_not_end_the_new_weapon_deploy(self):
        outgoing = 'animation/anims/world/outgoing.vnmclip_c'
        held = 'animation/anims/world/held.vnmclip_c'
        metadata = {name:clip(.5) for name in (held, outgoing)}
        for value in metadata.values():
            value['m_events'][0]['m_ID'] = 'WPN_IK_ACTION_ENDING'
        rules = dict(schema='body-deploy-event-rules.v1',
                     clips={name:dict(disable_until_seconds=.3) for name in metadata})
        model = AimEventInputs(metadata, rules)

        samples = [(outgoing, 40000), (held, 1000), (held, 1000)]
        resolved = model.derive('action_deploy', samples, active_deploy_clip=held)
        self.assertTrue(resolved['action_active'])
        self.assertFalse(resolved['action_ending'])
        self.assertFalse(resolved['hand_enabled'])
        self.assertEqual([event['clip'] for event in resolved['active_events']], [outgoing])
        self.assertFalse(model.derive('action_deploy', samples)['action_active'])

        ending = model.derive('action_deploy', [(held, 40000)], active_deploy_clip=held)
        self.assertTrue(ending['action_ending'])
        self.assertFalse(ending['action_active'])
        completed = model.derive('action_deploy', [(held, 65535)], active_deploy_clip=held)
        self.assertFalse(completed['action_active'])
        for action, samples in (
            ('action_reload', [(held, 1000)]),
            ('action_deploy', [(outgoing, 1000)]),
            ('action_deploy', [(held, 1000), (held, 2000)]),
        ):
            with self.subTest(action=action, samples=samples), self.assertRaises(ValueError):
                model.derive(action, samples, active_deploy_clip=held)


if __name__=='__main__':unittest.main()
