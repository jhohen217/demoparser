import unittest

from .control_ready_gun_seed_v1 import ready_static_opening


def state():
    return dict(m_nDeployTick=100,m_fLastShotTime=0,m_nNextPrimaryAttackTick=150,
        m_flNextPrimaryAttackTickRatio=0,m_nNextSecondaryAttackTick=150,
        m_flNextSecondaryAttackTickRatio=0,m_iClip1=20,m_bInReload=False)


def seed(value,**options):
    args=dict(tick=300,server_tick=500,interval=1/64,entry_tick=100,draw_duration=1,
        idle_duration=0,settle_duration=.2,shoot_duration=.5,actions=[])
    args.update(options);return ready_static_opening(value,**args)


class ControlReadyGunSeedTests(unittest.TestCase):
    def test_native_animation_state_and_timestamp_cannot_change_source_opening(self):
        clean=seed(state())
        poisoned=dict(state(),m_iWeaponGameplayAnimState=999,m_flWeaponGameplayAnimStateTimestamp=float('nan'))
        self.assertEqual(seed(poisoned),clean)
        self.assertFalse(clean['source_gameplay_animation_state_used'])
        self.assertFalse(clean['source_gameplay_animation_timestamp_used'])

    def test_recent_draw_cooldown_reload_or_unknown_operand_cannot_be_idle(self):
        missing=state();missing.pop('m_fLastShotTime')
        for value in (dict(state(),m_nDeployTick=490),dict(state(),m_nNextPrimaryAttackTick=501),
            dict(state(),m_bInReload=True),missing):
            with self.assertRaises(ValueError):seed(value)
        with self.assertRaises(ValueError):seed(state(),actions=[dict(tick=290)])
        with self.assertRaises(ValueError):seed(state(),idle_duration=1)


if __name__=='__main__':unittest.main()
