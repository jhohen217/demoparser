import unittest

from .source_gameplay_timestamp_v1 import state_timestamp


class SourceGameplayTimestampTests(unittest.TestCase):
    def test_gun_fire_uses_shot_clock_while_other_transitions_use_server_clock(self):
        fields=dict(m_fLastShotTime=9.984375,m_flWeaponGameplayAnimStateTimestamp=999)
        args=dict(server_tick=640,interval=1/64,fields=fields)
        self.assertEqual(state_timestamp('gun','fire',**args),9.984375)
        self.assertEqual(state_timestamp('gun',None,**args),10)
        self.assertEqual(state_timestamp('knife','primary_miss',**args),10)

    def test_f32_text_roundtrip_does_not_make_a_valid_shot_future_or_use_output_state(self):
        value=state_timestamp('gun','fire',server_tick=142750,interval=1/64,fields=dict(m_fLastShotTime=2230.4688))
        self.assertEqual(value,2230.46875)
        for fields in ({},dict(m_fLastShotTime=0),dict(m_fLastShotTime=20)):
            with self.assertRaises(ValueError):state_timestamp('gun','fire',server_tick=640,interval=1/64,fields=fields)

    def test_reload_cooldown_inverse_preserves_subtick_precision_and_refuses_other_build_duration(self):
        args=dict(server_tick=2516,interval=1/64,
            fields=dict(m_nNextPrimaryAttackTick=2679,m_flNextPrimaryAttackTickRatio=.94669294))
        value=state_timestamp('gun','reload',**args,action_data=dict(m_flDisallowAttackAfterReloadStartDuration=2.566667))
        self.assertEqual(value,39.307498931884766)
        with self.assertRaises(ValueError):state_timestamp('gun','reload',**args)
        with self.assertRaises(ValueError):state_timestamp('gun','reload',**args,action_data=dict(m_flDisallowAttackAfterReloadStartDuration=3))

    def test_deploy_uses_modern_tick_or_explicit_legacy_handle_edge_without_inverting_stale_cooldown(self):
        args=dict(server_tick=640,interval=1/64,deploy=True)
        self.assertEqual(state_timestamp('gun',None,**args,fields=dict(m_nDeployTick=639)),9.984375)
        self.assertEqual(state_timestamp('knife',None,**args,fields=dict(m_nNextPrimaryAttackTick=100)),10)

    def test_scope_uses_calibrated_secondary_cooldown(self):
        value=state_timestamp('gun','scope',server_tick=1873,interval=1/64,
            fields=dict(m_nNextSecondaryAttackTick=1891,m_flNextSecondaryAttackTickRatio=.20000076),
            action_data=dict(scope_cooldown_seconds=.30000001192092896))
        self.assertEqual(value,29.25)


if __name__=='__main__':unittest.main()
