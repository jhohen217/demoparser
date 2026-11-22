import unittest

from .legacy_deagle_reload_v1 import settled_reload_start
from .legacy_rapid_smoke_v1 import release_timestamp
from .source_gameplay_timestamp_v1 import legacy_reload_start, state_timestamp


class SourceGameplayTimestampTests(unittest.TestCase):
    def test_legacy_quick_smoke_release_uses_the_corroborated_last_shot_tick(self):
        before = dict(m_iItemDefinitionIndex=45, m_bPinPulled=True, m_fThrowTime=0,
                      m_fLastShotTime=2149.8594, m_flThrowStrength=1)
        after = dict(before, m_bPinPulled=False, m_fThrowTime=2149.9438, m_nNextPrimaryAttackTick=137623,
                     m_nNextSecondaryAttackTick=137623, m_flNextPrimaryAttackTickRatio=0,
                     m_flNextSecondaryAttackTickRatio=0)
        options = dict(server_tick=137592, interval=1/64, charge_ticks=2, fire_event=True)
        self.assertEqual(release_timestamp(before, after, **options), 2149.859375)
        for changes in ({'m_fThrowTime': 2149.9594}, {'m_fLastShotTime': 2149.8438},
                        {'m_nNextSecondaryAttackTick': 137624}, {'m_flThrowStrength': .5}):
            self.assertIsNone(release_timestamp(before, dict(after, **changes), **options))
        for changes in ({'charge_ticks': 3}, {'fire_event': False}, {'interval': 1/128}):
            self.assertIsNone(release_timestamp(before, after, **dict(options, **changes)))

    def test_native_grenade_input_clocks_include_soft_throws_without_shot_times(self):
        self.assertEqual(state_timestamp('grenade','grenade_charge',server_tick=1863,previous_server_tick=1862,
            interval=1/64,fields=dict(m_bPinPulled=True,m_fThrowTime=0,m_fLastShotTime=0)),29.09375)
        for tick,deadline,expected in((1974,30.928125,30.828125),(2411,37.75625,37.65625),(2849,44.6,44.5)):
            self.assertEqual(state_timestamp('grenade','grenade_throw',server_tick=tick,interval=1/64,
                fields=dict(m_bPinPulled=False,m_fThrowTime=deadline,m_fLastShotTime=0)),expected)

    def test_grenade_input_clocks_refuse_gaps_and_unrelated_deadlines(self):
        args=dict(server_tick=1863,interval=1/64,fields=dict(m_bPinPulled=True,m_fThrowTime=0))
        for clock in(None,1861,1863):
            with self.assertRaises(ValueError):state_timestamp('grenade','grenade_charge',previous_server_tick=clock,**args)
        for fields in(dict(m_bPinPulled=True,m_fThrowTime=30.928125),
                      dict(m_bPinPulled=False,m_fThrowTime=0),dict(m_bPinPulled=False,m_fThrowTime=float('nan')),
                      dict(m_bPinPulled=False,m_fThrowTime=20)):
            with self.assertRaises(ValueError):state_timestamp('grenade','grenade_throw',server_tick=1974,interval=1/64,fields=fields)

    def test_c4_placement_requires_the_actual_source_phase_flag(self):
        args=dict(server_tick=2599,interval=1/64)
        self.assertEqual(state_timestamp('c4','c4_place',**args,
            fields=dict(m_bBombPlacedAnimation=True,m_bStartedArming=True)),40.609375)
        for fields in({},dict(m_bBombPlacedAnimation=False,m_bStartedArming=True),
                       dict(m_bBombPlacedAnimation=True,m_bStartedArming=False)):
            with self.assertRaises(ValueError):state_timestamp('c4','c4_place',**args,fields=fields)

    def test_primary_attacks_use_shot_clock_while_other_transitions_use_server_clock(self):
        fields=dict(m_fLastShotTime=9.984375,m_flWeaponGameplayAnimStateTimestamp=999)
        args=dict(server_tick=640,interval=1/64,fields=fields)
        self.assertEqual(state_timestamp('gun','fire',**args),9.984375)
        self.assertEqual(state_timestamp('gun',None,**args),10)
        self.assertEqual(state_timestamp('knife','primary_miss',**args),9.984375)

    def test_native_knife_input_fixtures_keep_the_accepted_time_not_the_published_tick(self):
        # Fixed values from native miss/contact recordings. In each fixture
        # the gameplay timestamp precedes the published tick by one update.
        cases=(('primary_miss',1704,26.609375,26.609375,1728,.6000004),
               ('secondary_miss',2055,32.09375,31.265625,2118,0.0),
               ('secondary_hit',2584,40.359375,35.78125,2653,.4000001))
        for action,server_tick,expected,shot,end,ratio in cases:
            fields=dict(m_fLastShotTime=shot,m_nNextPrimaryAttackTick=end,
                m_flNextPrimaryAttackTickRatio=ratio,m_nNextSecondaryAttackTick=end,
                m_flNextSecondaryAttackTickRatio=ratio)
            self.assertEqual(state_timestamp('knife',action,server_tick=server_tick,
                interval=1/64,fields=fields),expected)

    def test_knife_cooldown_inverse_refuses_a_convenient_miss_or_disagreeing_clocks(self):
        fields=dict(m_nNextPrimaryAttackTick=2653,m_flNextPrimaryAttackTickRatio=.4000001,
            m_nNextSecondaryAttackTick=2653,m_flNextSecondaryAttackTickRatio=.4000001)
        args=dict(server_tick=2584,interval=1/64)
        with self.assertRaises(ValueError):state_timestamp('knife','secondary_miss',fields=fields,**args)
        fields['m_nNextSecondaryAttackTick']+=1
        with self.assertRaises(ValueError):state_timestamp('knife','secondary_hit',fields=fields,**args)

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

    def test_legacy_reload_clock_requires_a_corroborated_source_edge(self):
        fields = dict(m_iItemDefinitionIndex=34, m_bInReload=True, m_flSeqStartTime=286.1875,
                      m_nNextPrimaryAttackTick=18454, m_flNextPrimaryAttackTickRatio=.66667175,
                      m_nNextSecondaryAttackTick=18454, m_flNextSecondaryAttackTickRatio=.66667175)
        previous = dict(m_bInReload=False)
        args = dict(server_tick=18316, interval=1/64, rule=dict(item=34, reload_lock_seconds=65/30))
        self.assertEqual(legacy_reload_start(fields, previous, **args), 286.1875)
        self.assertIsNone(legacy_reload_start(fields, dict(m_bInReload=True), **args))
        for key, mismatch in (('m_nNextSecondaryAttackTick', 18455), ('m_flSeqStartTime', 286.18),
                              ('m_iItemDefinitionIndex', 9)):
            self.assertIsNone(legacy_reload_start(dict(fields, **{key: mismatch}), previous, **args))

    def test_legacy_deagle_uses_the_settled_source_reload_clock(self):
        previous = dict(m_iItemDefinitionIndex=1, m_iClip1=2, m_bInReload=False, m_fLastShotTime=395.1631)
        current = dict(previous, m_bInReload=True, m_flSeqStartTime=407.28125,
                       m_nNextPrimaryAttackTick=26208, m_flNextPrimaryAttackTickRatio=.93333435,
                       m_nNextSecondaryAttackTick=26208, m_flNextSecondaryAttackTickRatio=.93333435)
        options = dict(server_tick=26066, interval=1/64, prior_phase='idle', reload_event=True)
        self.assertEqual(settled_reload_start(current, previous, **options), 407.28125)
        for changes in ({'m_iClip1': 3}, {'m_fLastShotTime': 407.28}, {'m_nNextSecondaryAttackTick': 26207},
                        {'m_flSeqStartTime': 407.25}):
            self.assertIsNone(settled_reload_start(dict(current, **changes), previous, **options))
        for changes in ({'prior_phase': 'return'}, {'reload_event': False}, {'interval': 1/128}):
            self.assertIsNone(settled_reload_start(current, previous, **dict(options, **changes)))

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
