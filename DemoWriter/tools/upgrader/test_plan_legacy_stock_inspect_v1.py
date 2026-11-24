import unittest

from .build_viewmodel_draw_timing_v1 import fraction_time, pack_tree
from .knife_inspect_clock_v1 import timing_node
from .plan_legacy_stock_inspect_v1 import decide


class LegacyStockInspectSelectionTests(unittest.TestCase):
    def setUp(self):
        time = fraction_time(0)
        branches = [dict(key=key, node=timing_node(time,time)) for key in (89,199)]
        self.episode = dict(item=59, press=17, stop=400, equip=8, handle=1000, mode='switch',
            observed_equip=True, checkpoint=False, dense_packets=True, incoming_class='CAK47',
            edges=[dict(tick=17,held=True),dict(tick=25,held=False)])
        self.before = dict(status='built_pending_native', state=11, handle=1000)
        self.exit = dict(status='built_pending_native', state=11, handle=1200,
            outgoing_handle=1000, outgoing_state=10, hex=pack_tree(timing_node(time,time,branches)).hex())
        self.rejoin = dict(status='built_pending_native', state=11, handle=1200)

    def choose(self):
        return decide(self.episode,self.before,self.exit,self.rejoin)

    def test_measured_stock_t_ak_exit_accepts_released_inspect(self):
        self.assertIsNone(self.choose())
        self.exit['outgoing_handle'] = 1111
        self.assertEqual(self.choose(), 'other_switch_lifetime')

    def test_checkpoint_and_late_repeat_remain_accounted_for(self):
        self.episode['checkpoint'] = True
        self.assertEqual(self.choose(), 'checkpoint_inside')
        self.episode['checkpoint'] = False
        self.episode['edges'].extend([dict(tick=150,held=True),dict(tick=157,held=False)])
        self.assertEqual(self.choose(), 'unmeasured_repress_sequence')

    def test_early_ct_attack_uses_the_additional_controls(self):
        self.episode.update(item=42, equip=14, stop=170, mode='secondary_miss')
        self.exit.update(handle=1000, state=503)
        self.rejoin.update(handle=1000, state=503)
        self.assertEqual(self.choose(), 'draw_age')
        self.assertIsNone(decide(self.episode,self.before,self.exit,self.rejoin,early_ct=True))
