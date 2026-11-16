import unittest
from unittest.mock import patch

from .gun_timing_clock_v1 import GunTimingClock
from .network_anim_timing_v1 import decode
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

    def test_unsupported_reload_interrupt_poisoning_prevents_silent_recovery(self):
        clock=cursor()
        for tick in range(1386,1435):clock.advance(tick,action='fire' if tick==1391 else None)
        self.assertEqual(clock.snapshot()['phase'],'return')
        with self.assertRaises(ValueError):clock.advance(1435,action='reload')
        with self.assertRaises(ValueError):clock.snapshot()
        with self.assertRaises(ValueError):clock.advance(1435,action='fire')


if __name__=='__main__':unittest.main()
