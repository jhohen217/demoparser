import copy
import unittest

from .build_viewmodel_draw_timing_v1 import fraction_time
from .network_anim_timing_v1 import decode
from .source_action_timing_v1 import SingleEventClipClock,LinearClipTransitionClock,base_layers,make_recipe
from .test_viewmodel_draw_builder_v1 import resources


def gun_fixture():
    root,graph,clip=resources()
    graph['m_nodes'].append(dict(_class='CNmStateMachineNode::CDefinition',m_nNodeIdx=52))
    graph['m_nodePaths'].append('actions/Actions/SM')
    graph['m_nRootNodeIdx']=20
    graph['m_nodes'][20]=dict(_class='CNmScaleNode::CDefinition',m_nNodeIdx=20,m_nChildNodeIdx=23)
    graph['m_nodes'][23]['m_nBaseNodeIdx']=24
    for index in (24,26):
        graph['m_nodes'][index]=dict(_class='CNmStateMachineNode::CDefinition',m_nNodeIdx=index)
    for index,child in ((25,26),(50,51)):
        graph['m_nodes'][index]=dict(_class='CNmStateNode::CDefinition',m_nNodeIdx=index,m_nChildNodeIdx=child)
    graph['m_nodes'][51]['m_nBaseNodeIdx']=52
    clip['m_flDuration']=.7666999697685242
    return root,graph,clip


class SourceActionTimingTests(unittest.TestCase):
    def test_looping_transition_target_wraps_and_keeps_the_exact_endpoint(self):
        args=dict(first_tick=0,source_duration=1,target_duration=1/32,
            transition_duration=.2,interval=1/64,action_scale=1,initial_time=0)
        loop=LinearClipTransitionClock(**args,target_loops=True)
        clamped=LinearClipTransitionClock(**args)
        phases=[]
        for tick in range(3):
            loop.advance(tick);clamped.advance(tick);phases.append(loop.target_time)
        self.assertEqual(phases,[.5,1,.5])
        self.assertEqual(clamped.target_time,1)

    def test_shot_reset_preserves_prior_output_time(self):
        _,_,clip=gun_fixture()
        clock=SingleEventClipClock(clip,first_tick=1837,interval=1/64,action_scale=1,initial_time=0)
        for tick in range(1837,1844):
            a,b=clock.advance(tick,reset=tick in (1837,1843))
        self.assertEqual(fraction_time(a)['fraction_u16'],8013)
        self.assertEqual(fraction_time(b)['fraction_u16'],1336)

    def test_resource_duration_and_source_rate_drive_shot_clock(self):
        _,_,clip=gun_fixture()
        double=copy.deepcopy(clip);double['m_flDuration']*=2
        def first(value,rate):
            c=SingleEventClipClock(value,first_tick=0,interval=1/64,action_scale=rate,initial_time=0)
            return c.advance(0,reset=True)[1]
        self.assertEqual(first(double,2),first(clip,1))
        self.assertNotEqual(first(double,1),first(clip,1))

    def test_normal_reload_entry_and_completion_match_native_clock(self):
        c=LinearClipTransitionClock(first_tick=1531,source_duration=0,target_duration=2.433300018310547,
            transition_duration=.20000000298023224,interval=1/64,action_scale=1,
            initial_time=0,advance_target_on_entry=False)
        seen={}
        for tick in range(1531,1688):
            a,b=c.advance(tick)
            if tick in (1531,1532,1543,1602,1687):
                seen[tick]=(fraction_time(a)['fraction_u16'],fraction_time(b)['fraction_u16'])
        self.assertEqual(seen,{1531:(0,0),1532:(0,2693),1543:(11329,5050),
                               1602:(29458,29878),1687:(65227,65535)})

    def test_reload_interrupting_fire_uses_the_evaluated_shoot_duration(self):
        _,_,clip=gun_fixture()
        fire=SingleEventClipClock(clip,first_tick=1837,interval=1/64,action_scale=1,initial_time=0)
        for tick in range(1837,1881):
            _,current=fire.advance(tick,reset=tick in (1837,1843,1849,1856))
        clock=LinearClipTransitionClock(first_tick=1881,source_duration=clip['m_flDuration'],
            target_duration=2.433300018310547,transition_duration=.20000000298023224,
            interval=1/64,action_scale=1,initial_time=current)
        seen={}
        for tick in range(1881,1898):
            a,b=clock.advance(tick)
            if tick in (1881,1882,1893,1897):
                seen[tick]=(fraction_time(a)['fraction_u16'],fraction_time(b)['fraction_u16'])
        self.assertEqual(seen,{1881:(33389,421),1882:(421,997),
                               1893:(7166,5471),1897:(6733,7154)})

    def test_layer_history_includes_actions_on_entry_but_not_later_shots(self):
        root,graph,_=gun_fixture()
        def recipe(states):
            return decode(make_recipe(root,graph,'weapon_fiveseven',previous=0,current=.1,
                evaluated_states=states,empty_overlay_tracks=True))['root']['children'][0]['node']
        self.assertEqual([r['key'] for r in recipe([50,25])['records']],[23,51])
        self.assertEqual([r['key'] for r in recipe([25])['records']],[23])

    def test_cycle_or_unknown_overlay_does_not_emit_silent_empty_tracks(self):
        root,graph,_=gun_fixture()
        graph['m_nodes'][20]['m_nChildNodeIdx']=20
        with self.assertRaises(ValueError):base_layers(graph,20)
        root,graph,_=gun_fixture()
        with self.assertRaises(ValueError):
            make_recipe(root,graph,'weapon_fiveseven',previous=0,current=0,
                        evaluated_states=[25],empty_overlay_tracks=False)

    def test_resource_variation_case_is_metadata_but_other_variations_are_rejected(self):
        root,graph,_=gun_fixture();graph['m_variationID']='Five_Seven'
        make_recipe(root,graph,'weapon_fiveseven',previous=0,current=0,
                    evaluated_states=[25],empty_overlay_tracks=True)
        graph['m_variationID']='ak47'
        with self.assertRaises(ValueError):
            make_recipe(root,graph,'weapon_fiveseven',previous=0,current=0,
                        evaluated_states=[25],empty_overlay_tracks=True)

    def test_unqualified_tracks_and_bad_clock_updates_are_rejected(self):
        _,_,clip=gun_fixture();bad=copy.deepcopy(clip);bad['m_syncTrack']['m_syncEvents']*=2
        with self.assertRaises(ValueError):
            SingleEventClipClock(bad,first_tick=0,interval=1/64,action_scale=1,initial_time=0)
        clock=SingleEventClipClock(clip,first_tick=0,interval=1/64,action_scale=1,initial_time=0)
        for tick in (1,-1,0.0):
            with self.assertRaises(ValueError):clock.advance(tick)
        clock.advance(0)
        with self.assertRaises(ValueError):clock.advance(0)
        for duration in (0,-1,float('nan')):
            with self.assertRaises(ValueError):
                LinearClipTransitionClock(first_tick=0,source_duration=0,target_duration=1,
                    transition_duration=duration,interval=1/64,action_scale=1,initial_time=0)


if __name__=='__main__':unittest.main()
