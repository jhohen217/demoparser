import unittest
from .body_draw_event_inputs_v1 import DrawEventInputs,harvest_deploy_rules


def clip(start=.5):
    events=[]if start is None else[dict(_class='CNmIDEvent',m_ID='WPN_IK_ACTION_ENDING',
        m_flStartTime=dict(m_flValue=start),m_flDuration=dict(m_flValue=1-start))]
    return dict(m_skeleton='animation/skeletons/characters/worldmodel.vnmskel',m_nNumFrames=31,
                m_flDuration=1,m_syncTrack={},m_events=events,m_bIsAdditive=False)


class DrawInputTests(unittest.TestCase):
    def model(self,marker_free=False):
        names=['animation/anims/world/old.vnmclip_c','animation/anims/world/new.vnmclip_c']
        clips={n:clip(None if marker_free else .5)for n in names}
        rules=dict(schema='body-deploy-event-rules.v1',clips={n:dict(disable_until_seconds=.3)for n in names})
        return DrawEventInputs(clips,rules),names

    def test_finished_old_draw_does_not_end_new_draw_action(self):
        b,n=self.model();r=b.derive([(n[0],65535),(n[1],1024)])
        self.assertEqual((r['hand_enabled'],r['action_active'],r['action_ending']),(False,True,False))
        r=b.derive([(n[1],40000)])
        self.assertEqual((r['hand_enabled'],r['action_active'],r['action_ending']),(True,False,True))
        r=b.derive([(n[1],65535)])
        self.assertEqual((r['action_active'],r['action_ending']),(False,False))

    def test_marker_free_variant_needs_source_completion_instead_of_fake_end(self):
        b,n=self.model(True)
        with self.assertRaisesRegex(ValueError,'Marker-free'):b.derive([(n[0],30000)])
        r=b.derive([(n[0],30000)],source_action_active=True)
        self.assertTrue(r['action_active']);self.assertFalse(r['action_ending'])
        self.assertEqual(r['source_completion_clips'],[n[0]])

    def test_ending_window_can_finish_before_the_clip(self):
        old,n=self.model()
        for meta in old.clips.values():meta['m_events'][0]['m_flDuration']['m_flValue']=.25
        b=DrawEventInputs(old.clips,dict(schema='body-deploy-event-rules.v1',clips=old.rules))
        r=b.derive([(n[0],60000)])
        self.assertFalse(r['action_active']);self.assertFalse(r['action_ending'])

    def test_harvest_exact_clip_template_and_reject_dynamic_reverse(self):
        state=dict(_class='CNmStateNode::CDefinition',m_nNodeIdx=0,m_bUseActualElapsedTimeInStateForTimedEvents=False,
                   m_timedElapsedEvents=[dict(m_ID='WPN_DISABLE_HAND_IK',m_comparisionOperator='LessThanEqual',m_flTimeValueSeconds=.3)])
        draw=dict(_class='CNmClipNode::CDefinition',m_nNodeIdx=1,m_nDataSlotIdx=0,m_flSpeedMultiplier=1,
                  m_bAllowLooping=False,m_nPlayInReverseValueNodeIdx=-1)
        graph=dict(m_nodes=[state,draw],m_nodePaths=['SM/Deploy','SM/Deploy/draw'],m_resources=['animation/anims/world/draw.vnmclip'])
        data={'animation/graphs/worldmodel/a.vnmgraph_c':graph}
        r=harvest_deploy_rules(data);self.assertEqual(list(r['clips']),['animation/anims/world/draw.vnmclip_c'])
        draw['m_nPlayInReverseValueNodeIdx']=1
        with self.assertRaisesRegex(ValueError,'timing'):harvest_deploy_rules(data)


if __name__=='__main__':unittest.main()
