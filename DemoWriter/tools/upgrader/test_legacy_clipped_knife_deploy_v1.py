from copy import deepcopy
from types import SimpleNamespace
import unittest

from .legacy_clipped_knife_deploy_v1 import deploy_start, warm_clock


class ClippedKnifeDeployTests(unittest.TestCase):
    def fixture(self):
        return dict(handle=5981075, pawn=dict(
            m_lifeState=0, m_iHealth=24, m_hActiveWeapon=5981075, m_bIsScoped=False,
            m_bIsLookingAtWeapon=False, m_bIsHoldingLookAtWeapon=False), weapon=dict(
            m_hOuter=5981075, m_hOwnerEntity=11288902, m_hParent=11288902, m_iItemDefinitionIndex=42,
            m_nSubclassID=294910436, m_hSequence=19, m_iClip1=0, m_weaponMode=0, m_bInReload=False, m_bBurstMode=False,
            m_nNextPrimaryAttackTick=113676, m_nNextSecondaryAttackTick=113676,
            m_flNextPrimaryAttackTickRatio=0., m_flNextSecondaryAttackTickRatio=0.,
            m_flTimeSilencerSwitchComplete=1776.1875, m_flSeqStartTime=1774.5156, m_fLastShotTime=1774.0825))

    def identify(self, state, tick=113628):
        return deploy_start(state, pawn_wire=11288902, server_tick=tick, interval=1/64)

    def test_checkpoint_has_a_paired_deploy_clock(self):
        self.assertEqual(self.identify(self.fixture()), 113612)
        self.assertIsNone(self.identify(self.fixture(), tick=113676))

    def test_attack_cooldown_and_unknown_owner_do_not_seed_a_draw(self):
        for changed in (dict(m_flTimeSilencerSwitchComplete=1776.187), dict(m_nNextSecondaryAttackTick=113677),
                        dict(m_flNextPrimaryAttackTickRatio=.25), dict(m_hParent=11), dict(m_hSequence=24),
                        dict(m_iItemDefinitionIndex=519), dict(m_nSubclassID=1338637359),
                        dict(m_fLastShotTime=1775.5)):
            with self.subTest(changed=changed):
                state = deepcopy(self.fixture())
                state['weapon'].update(changed)
                self.assertIsNone(self.identify(state))

    def test_warmup_rebases_only_clip_ticks(self):
        start, first = 113612, 113628
        clock = SimpleNamespace(next_tick=start, base=SimpleNamespace(
            first=start, next_tick=start, completion=start+50, source_idle_limit=start+600))
        evaluations = []

        def advance(tick, *, server_tick):
            self.assertEqual(clock.next_tick, tick)
            evaluations.append((tick, server_tick))
            clock.last_server_tick = server_tick
            clock.next_tick += 1
            clock.base.next_tick += 1
            return {'phase': 'draw'}

        clock.advance = advance
        self.assertIs(warm_clock(clock, start=start, first_server_tick=first, label=1), clock)
        self.assertEqual(evaluations, [(tick, tick) for tick in range(start, first)])
        self.assertEqual((clock.next_tick, clock.base.next_tick, clock.base.first), (1, 1, -15))
        self.assertEqual((clock.base.completion, clock.base.source_idle_limit), (35, 585))
        self.assertEqual(clock.last_server_tick, first-1)


if __name__ == '__main__':
    unittest.main()
