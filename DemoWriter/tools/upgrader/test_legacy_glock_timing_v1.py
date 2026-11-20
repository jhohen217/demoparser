import unittest

from .build_viewmodel_draw_timing_v1 import f32
from .legacy_glock_timing_v1 import BurstInputs


def fields(mode, ammo, shot=0):
    return dict(m_bBurstMode=mode, m_iClip1=ammo, m_fLastShotTime=shot, m_bInReload=False)


class BurstInputsTests(unittest.TestCase):
    def setUp(self):
        self.burst = BurstInputs()

    def observe(self, previous, current, tick, *, action=None, phase='idle', packet=True,
                previous_packet=True):
        return self.burst.advance(previous,current,action=action,phase=phase,packet=packet,
                                  previous_packet=previous_packet,server_tick=tick,interval=1/64)

    def test_mode_switch_can_continue_idle_without_an_action(self):
        on = fields(True,20)
        off = fields(False,20)
        self.assertEqual(self.observe(off,on,81), (None,None))
        self.assertEqual(self.observe(on,off,114), (None,None))
        with self.assertRaisesRegex(ValueError,'uninterrupted idle'):
            self.observe(off,on,115,phase='reload')

    def test_only_the_first_of_three_rounds_has_a_source_fire_event(self):
        self.assertEqual(self.observe(fields(True,20),fields(True,19,2),129,action='fire'), ('fire',None))
        self.assertEqual(self.observe(fields(True,19,2),fields(True,19,2),131), (None,None))
        self.assertEqual(self.observe(fields(True,19,2),fields(True,18,2),132), ('fire',f32(2.05)))
        self.assertEqual(self.observe(fields(True,18,2),fields(True,17,2),135), ('fire',f32(2.10)))
        self.assertIsNone(self.burst.pending)

    def test_refuses_unbound_ammo_edges_and_missing_shot_packets(self):
        with self.assertRaisesRegex(ValueError,'accepted primary event'):
            self.observe(fields(True,20),fields(True,19),129)
        self.observe(fields(True,20),fields(True,19,2),129,action='fire')
        with self.assertRaisesRegex(ValueError,'consecutive observed packets'):
            self.observe(fields(True,19,2),fields(True,19,2),130,packet=False)
        with self.assertRaisesRegex(ValueError,'ammo edge or accepted clock'):
            self.observe(fields(True,19,2),fields(True,18,2),131)
