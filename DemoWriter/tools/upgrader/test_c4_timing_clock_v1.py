import unittest
from unittest.mock import patch

from .c4_timing_clock_v1 import C4TimingClock


class C4TimingClockTests(unittest.TestCase):
    def test_an_aborted_opening_plant_does_not_resurrect_an_unrelated_deploy_timer(self):
        def clip(duration):
            return dict(m_flDuration=duration,m_syncTrack=dict(m_nStartEventOffset=0,
                m_syncEvents=[dict(m_startTime=dict(m_flValue=0),m_duration=dict(m_flValue=1))]))
        profile=dict(draw=clip(1.233299970626831),idle=clip(1),plant=clip(4),
            completion_remaining=.1,transition_seconds=.20000000298023224)
        class Bank:
            def get(self,name):return dict(m_nodePaths=[],m_nodes=[])
        with patch('tools.upgrader.c4_timing_clock_v1.c4_profile',return_value=profile):
            c=C4TimingClock(Bank(),first_tick=100,interval=1/64,action_scale=1,seed='plant_idle')
        self.assertEqual(c.advance(100,action='c4_plant')['gameplay_state'],300)
        for tick in range(101,120):self.assertEqual(c.advance(tick)['gameplay_state'],300)
        self.assertGreater(c.completion,120)
        row=c.advance(120,action='c4_abort')
        self.assertEqual(row['gameplay_state'],50)
        self.assertEqual(row['phase'],'abort_return')
        with self.assertRaises(ValueError):c.advance(122)
        self.assertEqual(c.last,row)


if __name__=='__main__':unittest.main()
