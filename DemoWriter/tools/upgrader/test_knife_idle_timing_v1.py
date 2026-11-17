from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .build_viewmodel_draw_timing_v1 import fraction_time
from .knife_idle_timing_v1 import PureClipTransition,KnifeIdleClock


class KnifeIdleTimingTests(unittest.TestCase):
    def test_plain_state_transition_keeps_its_own_previous_clock(self):
        clock=PureClipTransition(2,1,.20000000298023224,1/64)
        first=clock.advance();second=clock.advance()
        self.assertEqual([fraction_time(v)['fraction_u16'] for v in first], [0,1024])
        self.assertEqual([fraction_time(v)['fraction_u16'] for v in second], [0,555])

    def test_completion_exposes_the_running_target_instead_of_the_transition_history(self):
        clock=PureClipTransition(2,1,.20000000298023224,1/64)
        for _ in range(13):before,after=clock.advance()
        self.assertTrue(clock.done)
        self.assertEqual([fraction_time(v)['fraction_u16'] for v in (before,after)], [12288,13312])

    def clock(self,completion=10,limit=20):
        base=SimpleNamespace(next_tick=0,completion=completion,source_idle_limit=limit,
            root={},idle_duration=2,phase='draw',output_time=0,idle_time=0)
        base.advance=lambda tick:b'not-used-as-native-evidence'
        profile=dict(options=[dict(resource='idle2',clip=dict(m_flDuration=1),option_index=2)],
            enter_duration=.2,return_duration=.2,idle_complete_remaining=.1)
        driver=dict(minimum_idle_seconds=3,variation_increment=1,timestamp_rate=64,timestamp_rounding=.5)
        with patch('tools.upgrader.knife_idle_timing_v1.idle_profile',return_value=profile),\
             patch('tools.upgrader.knife_idle_timing_v1.driver_profile',return_value=driver):
            return KnifeIdleClock(base,{},None,weapon_index=476,interval=1/64,action_scale=1,
                                  active_state=11,attack=False)

    def test_missing_or_skipped_server_clock_is_not_an_invented_idle_seed(self):
        clock=self.clock();clock.advance(0,server_tick=100)
        with self.assertRaisesRegex(ValueError,'exact source server tick'):clock.advance(1,server_tick=102)
        self.assertEqual(clock.next_tick,1)
        clock=self.clock(completion=0,limit=0);clock.advance(0)
        with self.assertRaisesRegex(ValueError,'missing source server clock'):clock.advance(1)

    def test_compacted_valid_options_keep_the_authored_option_index(self):
        clock=self.clock();clock.variation=11;clock._start_breaker(5)
        self.assertEqual(clock.events,[dict(tick=5,variation=11,option=2,resource='idle2')])


if __name__=='__main__':unittest.main()
