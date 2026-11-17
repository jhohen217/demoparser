import copy
import unittest

from .knife_attack_timing_v1 import attack_profile,KnifeAttackClock


def fixture():
    clip=dict(m_skeleton='arms',m_flDuration=1.166700005531311,m_nNumFrames=36,
        m_syncTrack=dict(m_nStartEventOffset=0,m_syncEvents=[dict(
            m_startTime=dict(m_flValue=0),m_duration=dict(m_flValue=1))]))
    paths=[];nodes=[]
    def add(path,**node):paths.append(path);nodes.append(node)
    for index in (0,1):
        add('actions/Attack/option'+str(index),_class='CNmClipNode::CDefinition',
            m_nDataSlotIdx=index,m_flSpeedMultiplier=1,m_nStartSyncEventOffset=0,
            m_nResetTimeValueNodeIdx=-1,m_nPlayInReverseValueNodeIdx=-1,m_bAllowLooping=False)
        add('actions/Attack/SM/KnifeSlashOptions'+str(index),_class='CNmStateNode::CDefinition',
            m_bUseActualElapsedTimeInStateForTimedEvents=False,
            m_timedRemainingEvents=[dict(m_ID='WPN_ACTION_COMPLETE',m_flTimeValueSeconds=.2,
                                        m_comparisionOperator='LessThanEqual')])
    add('actions/Idle/SM/Idle/clip',**dict(nodes[0],m_nDataSlotIdx=2,m_bAllowLooping=True))
    add('actions/Global Transitions/Idle',_class='CNmTransitionNode::CDefinition')
    graph=dict(m_nodePaths=paths,m_nodes=nodes,m_resources=['a','b','idle'],m_skeleton='arms')
    return graph,dict(a=copy.deepcopy(clip),b=copy.deepcopy(clip),idle=dict(clip,m_flDuration=2))


class KnifeAttackTimingTests(unittest.TestCase):
    def test_distinct_clips_may_share_time_but_not_a_resolved_pose_choice(self):
        graph,clips=fixture();profile=attack_profile(graph,clips)
        self.assertEqual(profile['timing_equivalent_resources'],['a','b'])
        self.assertFalse(profile['clip_choice_resolved'])
        clips['b']['m_flDuration']=.8
        with self.assertRaisesRegex(ValueError,'different timing signatures'):attack_profile(graph,clips)

    def test_offset_speed_and_reset_parameters_cannot_be_ignored(self):
        for key,value in (('m_nStartSyncEventOffset',1),('m_flSpeedMultiplier',2),
                          ('m_nResetTimeValueNodeIdx',7),('m_bAllowLooping',True)):
            graph,clips=fixture();graph['m_nodes'][0][key]=value
            with self.assertRaises(ValueError):attack_profile(graph,clips)

    def test_identical_clip_times_do_not_override_distinct_completion_events(self):
        graph,clips=fixture();graph['m_nodes'][3]['m_timedRemainingEvents'][0]['m_flTimeValueSeconds']=.1
        with self.assertRaisesRegex(ValueError,'completion choices differ'):attack_profile(graph,clips)

    def test_paid_designs_and_unknown_hit_intents_are_not_mapped_to_default_misses(self):
        for weapon,intent in (('weapon_knife_ursus','primary_miss'),('weapon_knife','hit'),
                              ('weapon_knife','primary')):
            with self.assertRaisesRegex(ValueError,'default-knife attack intent'):
                KnifeAttackClock(None,weapon,tick=0,interval=1/64,action_scale=1,intent=intent)


if __name__=='__main__':unittest.main()
