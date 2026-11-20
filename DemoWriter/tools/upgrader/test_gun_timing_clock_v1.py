import unittest
from unittest.mock import patch

from .gun_timing_clock_v1 import GunTimingClock,ReloadDuringReturnClock
from .source_action_timing_v1 import LinearClipTransitionClock
from .build_viewmodel_draw_timing_v1 import fraction_time
from .network_anim_timing_v1 import decode
from .ssg08_timing_clock_v1 import StockSSG08TimingClock
from .test_source_action_timing_v1 import gun_fixture


def cursor():
    root,graph,shoot=gun_fixture()
    profile=dict(shoot=shoot,reload=dict(shoot,m_flDuration=2.433300018310547),
        idle=dict(shoot,m_flDuration=0,m_nNumFrames=1),attack_state=25,actions_state=50,
        attack_complete_remaining=.10000000149011612,return_duration=.20000000298023224,
        attack_to_reload_duration=.20000000298023224,reload_transition_duration=.20000000298023224,
        reload_return_duration=.20000000298023224,reload_add_ammo_time=.452054798603)
    with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
        return GunTimingClock(root,graph,{},'weapon_fiveseven',first_tick=1386,
            interval=1/64,action_scale=1,seed='static_idle',empty_overlay_tracks=True)


class GunTimingClockTests(unittest.TestCase):
    def test_a_looping_idle_is_not_seeded_without_its_source_phase(self):
        root,graph,_=gun_fixture()
        with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',
                   return_value=dict(idle=dict(m_flDuration=.033299997448921204))):
            with self.assertRaisesRegex(ValueError,'Looping idle requires'):
                GunTimingClock(root,graph,{},'weapon_fiveseven',first_tick=0,interval=1/64,
                    action_scale=1,seed='static_idle',empty_overlay_tracks=True)

    def test_repeated_action_sequences_keep_one_clock_and_gameplay_stage(self):
        clock=cursor();seen={}
        actions={t:'fire' for t in (1391,1397,1403,1410,1720)}
        actions.update({1531:'reload',1800:'reload'})
        for tick in range(1386,1980):
            row=clock.advance(tick,action=actions.get(tick))
            if tick in (1391,1410,1452,1531,1602,1687,1720,1800):seen[tick]=row['gameplay_state']
        self.assertEqual(seen,{1391:100,1410:100,1452:50,1531:800,1602:801,1687:50,1720:100,1800:800})
        self.assertEqual(clock.snapshot()['phase'],'idle')

    def test_reshoot_during_return_keeps_last_unquantized_output(self):
        clock=cursor();previous=None
        for tick in range(1386,1439):
            row=clock.advance(tick,action='fire' if tick in (1391,1438) else None)
            if tick==1437:previous=row['current_time']
        child=decode(row['payload'])['root']['children'][0]['node']
        self.assertGreater(previous,0)
        self.assertGreater(child['a']['fraction_u16'],0)
        self.assertEqual(row['gameplay_state'],100)

    def test_bad_update_does_not_advance_and_snapshot_cannot_change_the_cursor(self):
        clock=cursor()
        with self.assertRaises(ValueError):clock.snapshot()
        first=clock.advance(1386)
        for tick in (1386,1388,1387.0):
            with self.assertRaises(ValueError):clock.advance(tick)
        snapshot=clock.snapshot();snapshot['phase']='forged'
        self.assertEqual(clock.snapshot(),first)
        clock.advance(1387)

    def test_native_interrupted_return_fixture_keeps_both_clocks(self):
        # Fixed current-build AK outputs from an accepted reload while the
        # fire-return clock is 3 updates into its 0.2-second transition.
        args=dict(interval=1/64,action_scale=1,transition_duration=.20000000298023224)
        outer=LinearClipTransitionClock(first_tick=1179,source_duration=.7666999697685242,
            target_duration=0,initial_time=0,**args)
        for tick in (1179,1180,1181):outer.advance(tick)
        inner=LinearClipTransitionClock(first_tick=1182,source_duration=0,
            target_duration=2.433300018310547,initial_time=outer.current,
            advance_target_on_entry=False,**args)
        clock=ReloadDuringReturnClock(outer,inner)
        expected=[4123,4845,5506,6117,6683,7211,7706,8172,8611,10390,10880,11329,5050]
        actual=[fraction_time(clock.advance(t)[1])['fraction_u16'] for t in range(1182,1195)]
        self.assertEqual(actual,expected)
        self.assertTrue(clock.complete)

    def test_unqualified_reload_return_interrupt_poisoning_prevents_silent_recovery(self):
        clock=cursor()
        for tick in range(1386,1549):clock.advance(tick,action='reload' if tick==1391 else None)
        self.assertEqual(clock.snapshot()['phase'],'return')
        with self.assertRaises(ValueError):clock.advance(1549,action='reload')
        with self.assertRaises(ValueError):clock.snapshot()
        with self.assertRaises(ValueError):clock.advance(1549,action='fire')

    def test_ssg08_clock_refuses_an_unqualified_weapon(self):
        root,graph,_=gun_fixture()
        with self.assertRaisesRegex(ValueError,'Stock SSG 08 weapon required'):
            StockSSG08TimingClock(root,graph,{},'weapon_fiveseven')


if __name__=='__main__':unittest.main()
