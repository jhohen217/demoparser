import copy
import unittest

from .build_viewmodel_draw_timing_v1 import build_draw_idle_timing
from .network_anim_timing_v1 import decode
from .test_viewmodel_draw_builder_v1 import resources
from .viewmodel_timing_sequence_v1 import DrawIdleClock, PawnTimingSequence, compose_switch


def clock_inputs(looping=False):
    root, child, draw = resources()
    idle = dict(draw, m_nNumFrames=61 if looping else 1, m_flDuration=2 if looping else 0)
    state = dict(m_timedRemainingEvents=[dict(m_ID='WPN_ACTION_COMPLETE',
        m_flTimeValueSeconds=.10000000149011612, m_comparisionOperator='LessThanEqual')],
        m_bUseActualElapsedTimeInStateForTimedEvents=False)
    transition = dict(m_blendWeightEasing='Linear', m_transitionOptions=dict(m_flags=0),
        m_nDurationOverrideNodeIdx=-1, m_timeOffsetOverrideNodeIdx=-1,
        m_flTimeOffset=0, m_flDuration=.20000000298023224)
    return root, child, draw, idle, state, transition, 'weapon_fiveseven'


def knife_inputs():
    args = list(copy.deepcopy(clock_inputs(True)))
    root, child = args[:2]
    root['m_nodes'].extend(dict(_class='unused', m_nNodeIdx=i) for i in range(52, 87))
    root['m_nodePaths'].extend([''] * 35)
    root['m_nodes'][2]['m_nChildNodeIdx'] = 86
    root['m_nodes'][86] = dict(_class='CNmReferencedGraphNode::CDefinition', m_nNodeIdx=86)
    root['m_referencedGraphSlots'][0]['m_nNodeIdx'] = 86
    root['m_resources'][0] = 'animation/graphs/viewmodel/viewmodel_knife.vnmgraph+default_ct.vnmgraph'
    root['m_nodes'][1]['m_comparisionIDs'] = ['weapon_knife']
    child['m_variationID'] = 'default_ct'
    for key in (23, 51):
        child['m_nodes'][key] = dict(_class='unused', m_nNodeIdx=key)
    args[4]['m_timedRemainingEvents'][0]['m_flTimeValueSeconds'] = .20000000298023224
    args[-1] = 'weapon_knife'
    return args


class ViewmodelTimingSequenceTests(unittest.TestCase):
    def test_plain_static_pose_zero_and_clip_endpoint_one_have_distinct_boundary_samples(self):
        for sample in (0,1):
            args=knife_inputs();args[3]=dict(args[3],m_flDuration=0,m_nNumFrames=1)
            cursor=DrawIdleClock(*args,first_held_tick=0,interval=1/64,action_scale=1,static_target_sample=sample)
            seen={}
            for tick in range(65):
                payload=cursor.advance(tick)
                if tick in (52,64):
                    node=decode(payload)['root']['children'][0]['node']
                    seen[tick]=(node['a']['fraction_u16'],node['b']['fraction_u16'])
            self.assertEqual(seen,{52:(0,65535*sample),64:(65535*sample,65535*sample)})
        with self.assertRaisesRegex(ValueError,'plain zero-duration'):
            DrawIdleClock(*clock_inputs(),first_held_tick=0,interval=1/64,action_scale=1,static_target_sample=1)

    def test_gun_layer_loop_transition_keeps_native_previous_output_at_all_boundaries(self):
        args=list(clock_inputs(True));args[3]=dict(args[3],m_flDuration=.033299997448921204,m_nNumFrames=2)
        clock=DrawIdleClock(*args,first_held_tick=597,interval=1/64,action_scale=1)
        for tick in range(597,669):
            payload=clock.advance(tick)
            if tick in (655,656,667):
                child=decode(payload)['root']['children'][0]['node']
                self.assertEqual(child['a']['fraction_u16'],{655:59391,656:30750,667:36632}[tick])

    def test_single_pass_matches_point_builder_across_draw_transition_and_loops(self):
        for looping in (False, True):
            args = clock_inputs(looping)
            cursor = DrawIdleClock(*args, first_held_tick=100, interval=1/64, action_scale=1)
            for tick in range(100, 650):
                point, _ = build_draw_idle_timing(*args, tick=tick,
                    first_held_tick=100, interval=1/64, action_scale=1)
                self.assertEqual(cursor.advance(tick), point, (looping, tick))

    def test_checkpoints_do_not_advance_and_gap_or_duplicate_is_rejected(self):
        cursor = DrawIdleClock(*clock_inputs(), first_held_tick=100, interval=1/64, action_scale=1)
        with self.assertRaises(ValueError): cursor.snapshot()
        first = cursor.advance(100)
        for _ in range(3): self.assertEqual(cursor.snapshot(), first)
        for tick in (100, 102, 101.0):
            with self.assertRaises(ValueError): cursor.advance(tick)
        cursor.advance(101)

    def test_static_target_keeps_previous_time_on_both_native_boundaries(self):
        cursor = DrawIdleClock(*clock_inputs(), first_held_tick=851, interval=1/64, action_scale=1)
        for tick in range(851, 923):
            data = cursor.advance(tick)
            if tick in (909, 921, 922):
                child = decode(data)['root']['children'][0]['node']
                self.assertEqual(child['a']['fraction_u16'], {909:59391, 921:44435, 922:0}[tick])
                self.assertEqual(child['b']['fraction_u16'], 0)

    def test_source_generated_idle_to_knife_switch_matches_native_tick_817(self):
        old, _ = build_draw_idle_timing(*clock_inputs(), tick=817,
            first_held_tick=585, interval=1/64, action_scale=1)
        incoming = DrawIdleClock(*knife_inputs(), first_held_tick=817, interval=1/64, action_scale=1).advance(817)
        self.assertEqual(compose_switch(incoming, old).hex(),
            '00000400000400023100000000000000021700801900008015000000000000010000')
        # Evaluation order matters; graph IDs must not be sorted numerically.
        reversed_tree = decode(compose_switch(old, incoming))['root']
        self.assertEqual([c['key'] for c in reversed_tree['children']], [86, 49])
        self.assertEqual(decode(old)['root']['children'][0]['key'], 49)

    def test_sequence_requires_current_outgoing_state_and_exact_generations(self):
        old, _ = build_draw_idle_timing(*clock_inputs(), tick=816,
            first_held_tick=585, interval=1/64, action_scale=1)
        new = DrawIdleClock(*knife_inputs(), first_held_tick=817, interval=1/64, action_scale=1).advance(817)
        identity = (421, 45, 671)
        sequence = PawnTimingSequence(pawn_index=421, class_id=45, serial=671)
        sequence.emit(tick=816, identity=identity, weapon_handle=15335902, incoming=old)
        for handle, tick in ((15335902, 816), (15335903, 817)):
            with self.assertRaises(ValueError):
                sequence.emit(tick=817, identity=identity, weapon_handle=11583964,
                    incoming=new, outgoing=(handle, tick, old))
        with self.assertRaises(ValueError):
            sequence.emit(tick=817, identity=identity, weapon_handle=11583964, incoming=new)
        result = sequence.emit(tick=817, identity=identity, weapon_handle=11583964,
            incoming=new, outgoing=(15335902, 817, old))
        self.assertEqual(sequence.snapshot(tick=817, identity=identity), result)
        with self.assertRaises(ValueError): sequence.snapshot(tick=817, identity=(421, 45, 672))
        with self.assertRaises(ValueError):
            sequence.emit(tick=818, identity=(421, 45, 672), weapon_handle=11583964, incoming=new)
        with self.assertRaises(ValueError):
            sequence.emit(tick=818, identity=identity, weapon_handle=11583964, incoming=new,
                outgoing=(15335902, 818, old))

    def test_same_graph_item_switch_does_not_silently_duplicate_graph(self):
        cursor = DrawIdleClock(*clock_inputs(), first_held_tick=0, interval=1/64, action_scale=1)
        data = cursor.advance(0)
        with self.assertRaises(ValueError): compose_switch(data, data)

    def test_qualified_same_graph_switch_carries_one_previous_sample(self):
        cursor = DrawIdleClock(*clock_inputs(), first_held_tick=0, interval=1/64, action_scale=1)
        first = cursor.advance(0)
        cursor.advance(1)
        retiring = cursor.advance(2)
        identity = (421, 45, 671)
        sequence = PawnTimingSequence(pawn_index=421, class_id=45, serial=671)
        sequence.emit(tick=1,identity=identity,weapon_handle=9,incoming=first)
        with self.assertRaisesRegex(ValueError,'exact generation change'):
            sequence.emit(tick=2,identity=identity,weapon_handle=9,incoming=first,same_graph_previous=True)
        result = sequence.emit(tick=2,identity=identity,weapon_handle=10,incoming=first,
                               outgoing=(9,2,retiring),same_graph_previous=True)
        root = decode(result)['root']
        expected = decode(first)['root']
        expected['children'][0]['node']['a'] = decode(retiring)['root']['children'][0]['node']['a']
        self.assertEqual(root,expected)
        knife = DrawIdleClock(*knife_inputs(), first_held_tick=2, interval=1/64,action_scale=1).advance(2)
        with self.assertRaisesRegex(ValueError,'same referenced graph'):
            compose_switch(knife,retiring,same_graph_previous=True)

    def test_embedded_c4_root_keeps_its_own_clock_and_only_retains_referenced_outgoing_child(self):
        from .build_viewmodel_draw_timing_v1 import pack_tree,fraction_time
        cursor=DrawIdleClock(*clock_inputs(),first_held_tick=0,interval=1/64,action_scale=1)
        referenced=cursor.advance(0)
        embedded=pack_tree(dict(a=fraction_time(.25),b=fraction_time(.5),records=[],children=[]))
        with self.assertRaises(ValueError):compose_switch(embedded,referenced)
        result=decode(compose_switch(embedded,referenced,incoming_embedded=True))['root']
        self.assertEqual(result['a'],decode(embedded)['root']['a'])
        self.assertEqual(result['b'],decode(embedded)['root']['b'])
        self.assertEqual(result['children'],decode(referenced)['root']['children'])
        self.assertEqual(compose_switch(referenced,embedded,outgoing_embedded=True),referenced)
        with self.assertRaises(ValueError):compose_switch(embedded,embedded,incoming_embedded=True,outgoing_embedded=True)

    def test_embedded_layout_must_be_explicit_and_cannot_change_within_one_weapon_generation(self):
        from .build_viewmodel_draw_timing_v1 import pack_tree,fraction_time
        embedded=pack_tree(dict(a=fraction_time(0),b=fraction_time(.5),records=[],children=[]))
        life=(421,45,671);seq=PawnTimingSequence(pawn_index=421,class_id=45,serial=671)
        with self.assertRaises(ValueError):seq.emit(tick=1,identity=life,weapon_handle=1,incoming=embedded)
        self.assertEqual(seq.emit(tick=1,identity=life,weapon_handle=1,incoming=embedded,embedded_root=True),embedded)
        with self.assertRaises(ValueError):seq.emit(tick=2,identity=life,weapon_handle=1,incoming=embedded)
        self.assertEqual(seq.snapshot(tick=1,identity=life),embedded)


if __name__ == '__main__': unittest.main()
