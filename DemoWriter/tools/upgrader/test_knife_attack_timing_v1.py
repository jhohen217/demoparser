import copy
import unittest
from unittest.mock import patch

from .knife_attack_timing_v1 import attack_profile,certified_economy_attack,KnifeAttackClock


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

    def test_compiled_attack_types_select_independent_timing_groups(self):
        graph, clips = fixture()
        nodes, paths = graph['m_nodes'], graph['m_nodePaths']
        for index, value in enumerate(nodes):
            value['m_nNodeIdx'] = index

        def add(path, kind, **fields):
            index = len(nodes)
            paths.append(path)
            nodes.append(dict(fields, _class=kind, m_nNodeIdx=index))
            return index

        parameter = add('attack_type', 'CNmControlParameterIDNode::CDefinition')
        entries = []
        for token, clip_index in (('light', 0), ('heavy', 2)):
            check = add(token+'/condition', 'CNmIDComparisonNode::CDefinition',
                        m_nInputValueNodeIdx=parameter, m_comparison='Matches', m_comparisionIDs=[token])
            state = add(token+'/state', 'CNmStateNode::CDefinition', m_nChildNodeIdx=clip_index)
            entries.append(dict(m_nStateNodeIdx=state, m_nEntryConditionNodeIdx=check))
        for slot in (1, 3):
            nodes[slot]['m_nChildNodeIdx'] = add(str(slot)+'/machine', 'CNmStateMachineNode::CDefinition',
                                                m_stateDefinitions=entries)
        clips['b']['m_flDuration'] = .8
        self.assertEqual(attack_profile(graph, clips, attack_id='light')['timing_equivalent_resources'], ['a'])
        self.assertEqual(attack_profile(graph, clips, attack_id='heavy')['attack']['m_flDuration'], .8)
        paths[parameter] = 'other_parameter'
        with self.assertRaisesRegex(ValueError, 'One compiled knife branch'):
            attack_profile(graph, clips, attack_id='light')

    def test_offset_speed_and_reset_parameters_cannot_be_ignored(self):
        for key,value in (('m_nStartSyncEventOffset',1),('m_flSpeedMultiplier',2),
                          ('m_nResetTimeValueNodeIdx',7),('m_bAllowLooping',True)):
            graph,clips=fixture();graph['m_nodes'][0][key]=value
            with self.assertRaises(ValueError):attack_profile(graph,clips)

    def test_identical_clip_times_do_not_override_distinct_completion_events(self):
        graph,clips=fixture();graph['m_nodes'][3]['m_timedRemainingEvents'][0]['m_flTimeValueSeconds']=.1
        with self.assertRaisesRegex(ValueError,'completion choices differ'):attack_profile(graph,clips)

    def test_paid_designs_and_unknown_hit_intents_are_not_mapped_to_default_misses(self):
        with self.assertRaisesRegex(ValueError,'needs a native control'):
            KnifeAttackClock(None,'weapon_knife_ursus',tick=0,interval=1/64,action_scale=1,intent='primary_miss')
        for intent in ('hit','primary'):
            with self.assertRaisesRegex(ValueError,'explicit knife attack intent'):
                KnifeAttackClock(None,'weapon_knife',tick=0,interval=1/64,action_scale=1,intent=intent)

    def test_economy_evidence_binds_intent_and_runtime(self):
        weapon = 'weapon_knife_survival_bowie'
        proof = {'weapons': {weapon: {'intents': ['primary_miss']}}, 'vpk_sha256': 'installed', 'client_sha256': 'reviewed'}
        bank = type('Bank', (), {'vpk_ref': {'sha256': 'installed'}})()
        with (patch('tools.upgrader.knife_attack_timing_v1.economy_attack_proof',return_value=(None,proof)),
              patch('tools.upgrader.knife_attack_timing_v1.driver_profile',return_value={'client':{'sha256':'reviewed'}})):
            self.assertEqual(certified_economy_attack(bank,weapon,'primary_miss'),proof['weapons'][weapon])
            with self.assertRaisesRegex(ValueError,'needs a native control'):
                certified_economy_attack(bank,weapon,'primary_hit')
            bank.vpk_ref['sha256']='other'
            with self.assertRaisesRegex(ValueError,'reviewed client and assets'):
                certified_economy_attack(bank,weapon,'primary_miss')
            bank.legacy_timing_binding = {
                'original': {'sha256': 'installed'}, 'installed': {'sha256': 'other'},
                'original_client': {'sha256': 'reviewed'}}
            self.assertEqual(certified_economy_attack(bank,weapon,'primary_miss'),proof['weapons'][weapon])
            bank.legacy_timing_binding['installed']['sha256'] = 'unverified'
            with self.assertRaisesRegex(ValueError,'reviewed client and assets'):
                certified_economy_attack(bank,weapon,'primary_miss')


if __name__=='__main__':unittest.main()
