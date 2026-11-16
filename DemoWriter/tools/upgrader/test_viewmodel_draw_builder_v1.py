import copy
import unittest

from .build_viewmodel_draw_timing_v1 import build_standalone_draw,build_draw_idle_timing
from .network_anim_timing_v1 import decode
from .viewmodel_sync_catalog_v1 import weapon_branches


def resources():
    # A compact definition excerpt retaining the witnessed current graph IDs.
    nodes = [dict(_class='unused',m_nNodeIdx=i) for i in range(52)]
    nodes[1] = dict(nodes[1],_class='CNmIDComparisonNode::CDefinition',m_nInputValueNodeIdx=0,
                    m_comparison='Matches',m_comparisionIDs=['weapon_fiveseven'])
    nodes[2] = dict(nodes[2],_class='CNmStateNode::CDefinition',m_nChildNodeIdx=49)
    nodes[3] = dict(nodes[3],_class='CNmStateMachineNode::CDefinition',
                    m_stateDefinitions=[dict(m_nEntryConditionNodeIdx=1,m_nStateNodeIdx=2)])
    nodes[49] = dict(nodes[49],_class='CNmReferencedGraphNode::CDefinition')
    root=dict(m_nodes=nodes,m_nodePaths=['']*52,m_controlParameterIDs=['weapon_type'],
              m_resources=['animation/graphs/viewmodel/viewmodel_gun.vnmgraph+five_seven.vnmgraph'],
              m_referencedGraphSlots=[dict(m_nNodeIdx=49,m_dataSlotIdx=0)],m_skeleton='arms')
    child=copy.deepcopy(root);child['m_variationID']='five_seven'
    child['m_nodes']=[dict(_class='unused',m_nNodeIdx=i) for i in range(52)]
    for key in (23,51):
        child['m_nodes'][key]=dict(_class='CNmLayerBlendNode::CDefinition',m_nNodeIdx=key,
             m_layerDefinition=[dict(m_bIsSynchronized=False,m_nInputNodeIdx=0,m_bIsStateMachineLayer=True)])
    clip=dict(m_skeleton='arms',m_flDuration=1,m_syncTrack=dict(m_nStartEventOffset=0,
              m_syncEvents=[dict(m_startTime=dict(m_flValue=0),m_duration=dict(m_flValue=1))]))
    return root,child,clip


class ViewmodelDrawBuilderTests(unittest.TestCase):
    def test_nonbinary_draw_duration_uses_native_f32_accumulation(self):
        root,child,clip=resources();clip['m_flDuration']=1.1999999284744263
        for updates,expected in ((39,33280),(64,54612)):
            payload,_=build_standalone_draw(root,child,clip,'weapon_fiveseven',
                tick=updates-1,first_held_tick=0,interval=1/64,action_scale=1,source_gameplay_state=11)
            self.assertEqual(decode(payload)['root']['b']['fraction_u16'],expected)

    def build(self, *graphs, **overrides):
        args=dict(tick=27218,first_held_tick=27209,interval=1/64,action_scale=1,source_gameplay_state=11)
        args.update(overrides)
        return build_standalone_draw(*graphs,'weapon_fiveseven',**args)

    def test_source_transition_recreates_the_real_vector_without_donor_bytes(self):
        payload,proof=self.build(*resources())
        self.assertEqual(payload.hex(),'000028000028000131000000240000280217008019000000')
        self.assertTrue(proof['source_derived'])
        self.assertFalse(proof['donor_bytes_copied'])
        self.assertFalse(proof['full_action_timeline_qualified'])

    def test_resource_keys_and_clip_duration_drive_the_payload(self):
        root,child,clip=resources()
        root['m_nodes'][2]['m_nChildNodeIdx']=50
        root['m_nodes'][50]=dict(_class='CNmReferencedGraphNode::CDefinition',m_nNodeIdx=50)
        root['m_referencedGraphSlots']=[dict(m_nNodeIdx=50,m_dataSlotIdx=0)]
        clip['m_flDuration']=2
        payload,_=self.build(root,child,clip)
        tree=decode(payload)['root']
        self.assertEqual(tree['children'][0]['key'],50)
        self.assertEqual(tree['b']['fraction_u16'],5120)

    def test_compound_weapon_selection_is_not_replaced_with_a_nearby_graph(self):
        root,child,clip=resources();root['m_nodes'][49]['_class']='CNmPoseSelectorNode::CDefinition'
        # Add another resolvable weapon so the catalog can report this gap.
        root['m_nodes'][4]=dict(root['m_nodes'][1],m_nNodeIdx=4,m_comparisionIDs=['weapon_other'])
        root['m_nodes'][5]=dict(root['m_nodes'][2],m_nNodeIdx=5,m_nChildNodeIdx=50)
        root['m_nodes'][50]=dict(_class='CNmReferencedGraphNode::CDefinition',m_nNodeIdx=50)
        root['m_nodes'][3]['m_stateDefinitions'].append(dict(m_nEntryConditionNodeIdx=4,m_nStateNodeIdx=5))
        root['m_referencedGraphSlots'].append(dict(m_nNodeIdx=50,m_dataSlotIdx=0))
        catalog=weapon_branches(root)
        self.assertEqual(catalog['unresolved'][0]['weapons'],['weapon_fiveseven'])
        with self.assertRaises(ValueError):self.build(root,child,clip)

    def test_mismatched_resources_actions_and_clocks_do_not_emit_a_draw(self):
        for overrides in (dict(tick=27208),dict(interval=0),dict(action_scale=0),
                          dict(source_gameplay_state=50),dict(tick=27300)):
            with self.assertRaises(ValueError):self.build(*resources(),**overrides)
        root,child,clip=resources();child['m_variationID']='ak47'
        with self.assertRaises(ValueError):self.build(root,child,clip)

    def test_an_unqualified_sync_track_is_not_treated_as_a_one_event_clip(self):
        root,child,clip=resources();clip['m_syncTrack']['m_syncEvents']*=2
        with self.assertRaises(ValueError):self.build(root,child,clip)

    def test_resource_timed_return_to_idle_matches_a_genuine_transition(self):
        root,child,draw=resources()
        idle=dict(draw,m_nNumFrames=1,m_flDuration=0)
        state=dict(m_timedRemainingEvents=[dict(m_ID='WPN_ACTION_COMPLETE',
            m_flTimeValueSeconds=.10000000149011612,m_comparisionOperator='LessThanEqual')],
            m_bUseActualElapsedTimeInStateForTimedEvents=False)
        transition=dict(m_blendWeightEasing='Linear',m_transitionOptions=dict(m_flags=0),
            m_nDurationOverrideNodeIdx=-1,m_timeOffsetOverrideNodeIdx=-1,
            m_flTimeOffset=0,m_flDuration=.20000000298023224)
        data,proof=build_draw_idle_timing(root,child,draw,idle,state,transition,'weapon_fiveseven',
            tick=1300,first_held_tick=1238,interval=1/64,action_scale=1)
        actual=decode(data)['root']
        self.assertEqual(proof['completion_tick'],1295)
        self.assertEqual(proof['phase'],'transition')
        self.assertEqual(actual['b']['fraction_u16'],5721)
        self.assertEqual(actual['children'][0]['node']['a']['fraction_u16'],4040)
        data,proof=build_draw_idle_timing(root,child,draw,idle,state,transition,'weapon_fiveseven',
            tick=1320,first_held_tick=1238,interval=1/64,action_scale=1)
        self.assertEqual(proof['phase'],'idle')
        self.assertEqual(decode(data)['root']['b']['fraction_u16'],0)

    def test_looping_idle_entry_and_exact_loop_endpoint_are_preserved(self):
        root,child,draw=resources();idle=dict(draw,m_nNumFrames=61,m_flDuration=2)
        state=dict(m_timedRemainingEvents=[dict(m_ID='WPN_ACTION_COMPLETE',
            m_flTimeValueSeconds=.10000000149011612,m_comparisionOperator='LessThanEqual')],
            m_bUseActualElapsedTimeInStateForTimedEvents=False)
        transition=dict(m_blendWeightEasing='Linear',m_transitionOptions=dict(m_flags=0),
            m_nDurationOverrideNodeIdx=-1,m_timeOffsetOverrideNodeIdx=-1,
            m_flTimeOffset=0,m_flDuration=.20000000298023224)
        def at(tick):
            data,_=build_draw_idle_timing(root,child,draw,idle,state,transition,'weapon_fiveseven',
                tick=tick,first_held_tick=0,interval=1/64,action_scale=1)
            return decode(data)['root']['children'][0]['node']
        self.assertEqual(at(58)['b']['fraction_u16'],512)
        self.assertEqual(at(185)['b']['fraction_u16'],65535)
        self.assertEqual(at(186)['a']['fraction_u16'],65535)
        self.assertEqual(at(186)['b']['fraction_u16'],512)


if __name__=='__main__':unittest.main()
