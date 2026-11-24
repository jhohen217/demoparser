from copy import deepcopy
from types import SimpleNamespace
import unittest

from .legacy_stock_ssg08_round_carry_v1 import qualified_carry


class StockSSG08RoundCarryTests(unittest.TestCase):
    def setUp(self):
        self.handle, self.pawn, self.tick = 8323869, 13877391, 1267
        self.sequence = SimpleNamespace(handle=self.handle, weapon='weapon_ssg08', last=dict(
            tick=1266, gameplay_state=50, phase='idle', payload=b'previous idle'),
            clock=SimpleNamespace(profile={'idle': {'m_flDuration': 0}}))
        self.before = dict(handle=self.handle, pawn=dict(m_hActiveWeapon=self.handle, m_hController=6668297,
            m_iHealth=56, m_lifeState=0, m_bIsScoped=True), weapon=dict(m_iItemDefinitionIndex=40,
            m_nSubclassID=3902792221, m_iClip1=8, m_zoomLevel=1, m_weaponMode=1, m_hSequence=5,
            m_flTimeSilencerSwitchComplete=1792.0156, m_flSeqStartTime=1790.9531, m_fLastShotTime=1787.2344,
            m_hOuter=self.handle, m_hOwnerEntity=self.pawn, m_hParent=self.pawn,
            m_bInReload=False, m_bBurstMode=False))
        self.after = deepcopy(self.before)
        self.after['pawn'].update(m_iHealth=100, m_bIsScoped=False)
        self.after['weapon'].update(m_iClip1=10, m_zoomLevel=0, m_weaponMode=0,
            m_flTimeSilencerSwitchComplete=1796.2188, m_nNextPrimaryAttackTick=114958,
            m_nNextSecondaryAttackTick=114958, m_flNextPrimaryAttackTickRatio=0., m_flNextSecondaryAttackTickRatio=0.)

    def detect(self, pickups):
        return qualified_carry(self.sequence, self.before, self.after, tick=self.tick, server_tick=114894,
                               wire=self.pawn, interval=1/64, pickups=pickups)

    def test_preserves_idle_vector_at_spawn_and_draws_on_next_tick(self):
        carry = self.detect(set())
        self.assertEqual(carry.timestamp, 114894/64)
        self.assertEqual(carry.spawn_row()['payload'], b'previous idle')
        self.assertEqual(carry.spawn_row()['gameplay_state'], 11)
        first = dict(phase='draw', gameplay_state=11, payload=b'first draw')
        self.assertIs(carry.finish(first, tick=1268, handle=self.handle, kind='gun'), first)
        with self.assertRaisesRegex(ValueError, 'next tick'):
            carry.finish(first, tick=1271, handle=self.handle, kind='gun')

    def test_requires_a_known_spawn_and_unchanged_generation(self):
        self.assertIsNone(self.detect(None))
        self.assertIsNone(self.detect({40}))
        self.after['weapon']['m_hOwnerEntity'] += 1
        self.assertIsNone(self.detect(set()))

    def test_refuses_unsettled_input_or_an_unproven_deploy(self):
        self.sequence.last['phase'] = 'fire'
        self.assertIsNone(self.detect(set()))
        self.sequence.last['phase'] = 'idle'
        self.after['weapon']['m_nNextSecondaryAttackTick'] = 114959
        self.assertIsNone(self.detect(set()))


if __name__ == '__main__':
    unittest.main()
