import unittest
from .source_body_aim_values_v1 import SourceBodyAimValues,source_action
from .body_aim_event_inputs_v1 import AimEventInputs
from .test_body_draw_event_inputs_v1 import clip


class Contexts:
    def get(self,name,*,previous):
        if name=='weapon_ak47':return dict(category=3,type=15)
        if name=='weapon_knife':return dict(category=1,type=previous['type'])
        raise ValueError('Unknown source weapon')


class SourceBodyAimTests(unittest.TestCase):
    def model(self):
        name='animation/anims/world/test.vnmclip_c'
        events=AimEventInputs({name:clip()},dict(schema='body-deploy-event-rules.v1',clips={}))
        settings=dict(hand_ik_seconds=.3,action_seconds=.4,transition_seconds=.3,
                      recovery_in_seconds=.35,recovery_out_seconds=.1)
        return SourceBodyAimValues(Contexts(),events,pawn_wire=123,interval=1/64,settings=settings,
            initial_context=dict(category=3,type=15),initial_hand_enabled=True,
            initial_action_active=False,initial_recovery_active=True),name

    def test_source_phase_selects_action_family_without_claiming_other_actions(self):
        self.assertEqual(source_action('gun','reload'),'action_reload')
        self.assertEqual(source_action('gun','reload',silent_reload=True),'action_reload_silent')
        self.assertEqual(source_action('knife','draw'),'action_deploy')
        self.assertEqual(source_action('knife','attack'),'')
        with self.assertRaises(ValueError):source_action('gun','unqualified')
        with self.assertRaises(ValueError):source_action('knife','attack',silent_reload=True)

    def test_checkpoint_and_return_value_do_not_restart_or_mutate_the_pass(self):
        b,name=self.model()
        row=b.advance(10,pawn_wire=123,weapon='weapon_knife',kind='knife',phase='draw',samples=[(name,1000)])
        self.assertEqual(row['context'],dict(category=1,type=15))
        before=b.snapshot();row['fields']['member80.raw8']=-1
        self.assertEqual(b.snapshot(),before)
        b.advance(14,pawn_wire=123,weapon='weapon_knife',kind='knife',phase='draw',samples=[(name,2000)])
        self.assertEqual(b.snapshot()['overlay']['grip']['elapsed'],2/64)

    def test_invalid_selection_leaves_both_states_unchanged(self):
        b,name=self.model();before=b.snapshot()
        for kwargs in (dict(pawn_wire=124,weapon='weapon_ak47',kind='gun',phase='draw'),
                       dict(pawn_wire=123,weapon='missing',kind='gun',phase='draw'),
                       dict(pawn_wire=123,weapon='weapon_ak47',kind='gun',phase='bad')):
            with self.assertRaises(ValueError):b.advance(10,samples=[(name,1000)],**kwargs)
            self.assertEqual(b.snapshot(),before)

    def test_completed_body_draw_cannot_restart_a_longer_viewmodel_draw(self):
        b,name=self.model();b.events.deploy[name]=dict(disable_until_seconds=.3)
        b.advance(10,pawn_wire=123,weapon='weapon_ak47',kind='gun',phase='draw',samples=[(name,40000)])
        row=b.advance(11,pawn_wire=123,weapon='weapon_ak47',kind='gun',phase='draw',samples=[(name,65535)])
        self.assertTrue(row['body_deploy_completed']);self.assertEqual(row['fields']['member84.raw8'],0)
        row=b.advance(12,pawn_wire=123,weapon='weapon_ak47',kind='gun',phase='draw',samples=[(name,65535),(name,1000)])
        self.assertFalse(row['body_deploy_completed']);self.assertGreater(row['fields']['member84.raw8'],0)


if __name__=='__main__':unittest.main()
