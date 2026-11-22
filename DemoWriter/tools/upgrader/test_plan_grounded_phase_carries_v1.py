import unittest
from fractions import Fraction
from unittest.mock import Mock, patch

from . import plan_grounded_phase_carries_v1 as plan


def window():
    phases = [19000, 20000, *(1000+1500*i for i in range(85))]
    rows = [dict(tick=98+i, slot='1', topology='01', payload=((phase % 65536).to_bytes(2,'little')+bytes([i>=2])).hex(),
                 life_state='0', flags='1', active_weapon_handle='439') for i,phase in enumerate(phases)]
    edge = dict(tick=100, pawn=395, serial=21, source_active_weapon=439,
                banks=['knife','rifle'], directions=['run_n','run_ne'])
    return dict(edge=edge, rows=rows)


def recipe(pose, _mapping):
    value = pose['b0'] + 256*pose['b1']
    return value, pose['b2']


def prefix(value, bank_flag, _context):
    bank = 'rifle' if bank_flag else 'knife'
    return [{'raw':value}], [('run_n',bank),('run_ne',bank)]


class GroundedPhasePlanTests(unittest.TestCase):
    @patch.object(plan,'read_recipe',side_effect=recipe)
    @patch.object(plan,'grounded_prefix',side_effect=prefix)
    def test_selects_rejoin_during_sustained_grounded_run(self, _prefix, _recipe):
        fixture = window()
        fixture['rows'] = fixture['rows'][:64]
        result = plan.observe(fixture, Mock(context=lambda _: {}))
        self.assertEqual(result['disposition'], 'shape_candidate')
        self.assertEqual(result['first'],100)
        self.assertEqual(result['rejoin'],160)

    @patch.object(plan,'read_recipe',side_effect=recipe)
    @patch.object(plan,'grounded_prefix',side_effect=prefix)
    def test_refuses_to_bridge_missing_packet_before_rejoin(self, _prefix, _recipe):
        fixture = window()
        fixture['rows'].pop(20)
        result = plan.observe(fixture, Mock(context=lambda _: {}))
        self.assertEqual(result['disposition'], 'insufficient_grounded_phase')
        self.assertEqual(result['barrier'], 'pose_gap')

    @patch.object(plan, 'read_recipe', side_effect=recipe)
    @patch.object(plan, 'grounded_prefix', side_effect=prefix)
    def test_relaxed_plan_can_cross_one_stable_weapon_switch(self, _prefix, _recipe):
        fixture = window()
        for row in fixture['rows'][42:]:
            row['active_weapon_handle'] = '908'
        mapping = Mock(context=lambda _: {})
        rejected = plan.observe(fixture, mapping)
        self.assertEqual(rejected['disposition'], 'insufficient_grounded_phase')
        result = plan.observe(fixture, mapping, allow_weapon_switch=True)
        self.assertEqual(result['rejoin'], 160)
        self.assertEqual(result['weapon_switch'], {'tick': 140, 'weapon': 908})
        for value in ('439', '4294967295'):
            with self.subTest(second_weapon=value):
                fixture['rows'][52]['active_weapon_handle'] = value
                rejected = plan.observe(fixture, mapping, allow_weapon_switch=True)
                self.assertEqual(rejected['disposition'], 'insufficient_grounded_phase')

    def test_source_cycle_must_advance_through_the_weapon_switch(self):
        self.assertTrue(plan.continuous_handoff_cycle([.94, .96, .98, 0, .02, .04, .06]))
        for phase in (.98, .3, None):
            self.assertFalse(plan.continuous_handoff_cycle([.94, .96, .98, phase, .02, .04, .06]))

    @patch.object(plan, 'read_recipe', side_effect=recipe)
    def test_fade_requires_a_decoded_grounded_terminal_recipe(self, _recipe):
        fixture = window()
        fixture['rows'] = fixture['rows'][:6]

        def carried(value, bank_flag, context):
            if value == 5500:
                raise ValueError('Outgoing clock omitted')
            return prefix(value, bank_flag, context), Fraction(1)

        mapping = Mock(context=lambda _: {})
        with patch.object(plan, 'carried_prefix', side_effect=carried), patch.object(
            plan, 'fade_prefixes', return_value=([], [Fraction(1, 2), Fraction(1, 10)]),
        ) as fade_check:
            result = plan.observe(fixture, mapping, until_fade=True)
            self.assertEqual(result['disposition'], 'shape_candidate')
            self.assertEqual((result['first'], result['fade_first'], result['rejoin']), (100, 101, 103))
            self.assertEqual(result['phase_offset'], 20000)
            self.assertEqual(len(fade_check.call_args.args[0]), 6)

            for change in ({'flags': '0'}, {'active_weapon_handle': '999'}, {'tick': 104}):
                with self.subTest(terminal_change=change):
                    fade_check.reset_mock()
                    rows = [*fixture['rows'][:-1], dict(fixture['rows'][-1], **change)]
                    refused = plan.observe(dict(fixture, rows=rows), mapping, until_fade=True)
                    self.assertEqual(refused['disposition'], 'fade_release_unobserved')
                    fade_check.assert_not_called()
