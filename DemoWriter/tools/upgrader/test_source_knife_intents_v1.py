import unittest

from .source_knife_intents_v1 import knife_intent
from .build_viewmodel_draw_timing_v1 import f32
from .knife_attack_timing_v1 import idle_limit


def fields(shot,end):
    whole=int(end)
    return dict(m_fLastShotTime=shot,m_nNextPrimaryAttackTick=whole,
        m_flNextPrimaryAttackTickRatio=end-whole,m_nNextSecondaryAttackTick=whole,
        m_flNextSecondaryAttackTickRatio=end-whole)


class SourceKnifeIntentTests(unittest.TestCase):
    def test_world_contacts_are_not_misses_just_because_no_player_was_hurt(self):
        before=fields(0,1)
        for duration,expected in ((.4,'primary_miss'),(.5,'primary_hit')):
            self.assertEqual(knife_intent(before,fields(10,640+duration*64),primary_fire=True,
                server_tick=641,interval=1/64),expected)
        for duration,expected in ((1,'secondary_miss'),(1.1,'secondary_hit')):
            self.assertEqual(knife_intent(before,fields(0,640+duration*64),primary_fire=False,
                server_tick=641,interval=1/64),expected)

    def test_float32_old_match_clocks_preserve_distinct_cooldown_bands(self):
        accepted=137036.50625
        self.assertEqual(knife_intent(fields(0,1),fields(f32(accepted/64),accepted+32),
            primary_fire=True,server_tick=137037,interval=1/64),'primary_hit')

    def test_damage_and_cooldowns_must_agree_and_unknown_scales_are_gaps(self):
        before=fields(0,1)
        self.assertEqual(knife_intent(before,fields(10,672),primary_fire=True,
            server_tick=641,interval=1/64,damage=90),'primary_backstab')
        for current,damage in ((fields(10,665.6),40),(fields(10,672),76),(fields(10,678),None)):
            with self.assertRaises(ValueError):knife_intent(before,current,primary_fire=True,
                server_tick=641,interval=1/64,damage=damage)

    def test_idle_clock_stops_at_resource_boundary_instead_of_looping_through_unknown_breakers(self):
        graph=dict(m_nodePaths=['actions/Idle/SM/Idle'],m_nodes=[dict(
            m_bUseActualElapsedTimeInStateForTimedEvents=False,
            m_timedRemainingEvents=[dict(m_ID='WPN_IDLE_COMPLETE',m_comparisionOperator='LessThanEqual',
                                        m_flTimeValueSeconds=.10000000149011612)])])
        self.assertEqual(idle_limit(graph,dict(m_flDuration=2),61,1/64,1),183)
        graph['m_nodes'][0]['m_timedRemainingEvents'][0]['m_comparisionOperator']='GreaterThan'
        with self.assertRaises(ValueError):idle_limit(graph,dict(m_flDuration=2),61,1/64,1)


if __name__=='__main__':unittest.main()
