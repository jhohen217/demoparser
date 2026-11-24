import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from .restore_weapon_bodygroups_v1 import (
    ABSENT, ALL_MESHES, authored_legacy_choices, choices_at, creates, discover_repairs, economy_knife_choices, main,
    plan_repairs,
)


class WeaponBodygroupPublicationTests(unittest.TestCase):
    def test_economy_knife_uses_only_an_exact_installed_model_carrier(self):
        bayonet = ('CKnife', 500, 101, 0, ALL_MESHES)
        carrier = ('CKnife', 42, 101, 0, ALL_MESHES)
        states = {key: (key, None) for key in (bayonet, carrier, ('CKnife', 508, 101, 0, ALL_MESHES),
                  ('CKnife', 500, 101, 14, ALL_MESHES), ('CKnife', 500, 101, 0, 1))}
        items = {500: 101, 508: 102}
        self.assertEqual(economy_knife_choices(states, {carrier: (0,)}, items), {bayonet: (0,)})
        self.assertEqual(economy_knife_choices(states, {carrier: (0, 0)}, items), {})
        self.assertEqual(economy_knife_choices(states, {carrier: (0,), bayonet: (1,)}, items), {})
        states[bayonet] = bayonet, (1,)
        self.assertEqual(economy_knife_choices(states, {carrier: (0,)}, items), {})

    def test_legacy_choice_requires_authored_model_and_exact_hd_control(self):
        ak = ('CAK47', 7, 1234, 0, 2)
        awp = ('CWeaponAWP', 9, 5678, 0, 2)
        models = {1234: {'choice': (1,)}, 5678: {'choice': (1,)}}
        hd = (*ak[:-1], 1)
        states = dict(ak=(ak, None), awp=(awp, None), painted=((*ak[:3], 25, 2), None),
                      unknown=(('CAK47', 7, 9999, 0, 2), None), hd=(hd, None))
        self.assertEqual(authored_legacy_choices(states, {hd: (0,)}, models), {ak: (1,)})
        self.assertEqual(authored_legacy_choices(states, {hd: (0,), ak: (2,)}, models), {})
        self.assertEqual(authored_legacy_choices(states, {hd: (0, 0)}, models), {})
        self.assertEqual(authored_legacy_choices(dict(ak=(ak, (2,))), {hd: (0,)}, models), {})

    def test_repeat_create_uses_one_schedule_for_two_physical_frames(self):
        actor = (370, 0, 13)
        ordinary = (100, 7, 900, actor)
        checkpoint = (101, 13, 900, actor)
        asset = ('CAK47', 7, 1234, 0, 1)
        preserved = (102, 7, 901, (410, 2, 29))
        other_asset = ('CWeaponAWP', 9, 5678, 321, 1)
        expected, changed, writes = plan_repairs(
            {ordinary: (asset, None), checkpoint: (asset, ()), preserved: (other_asset, (1,))},
            {asset: (0,)}, {'CAK47': (4, 49), 'CWeaponAWP': (4, 24)})
        self.assertEqual(changed, {100: (7, 900), 101: (13, 900)})
        self.assertEqual(expected, {ordinary: (asset, (0,)), checkpoint: (asset, (0,)), preserved: (other_asset, (1,))})
        self.assertEqual([(row['field_path'], row['value']) for row in writes],
                         [((4, 49), {'type': 'u32', 'value': 1}), ((4, 49, 0), {'type': 'i32', 'value': 0})])

    def test_missing_paint_match_refuses_publication(self):
        cell = (100, 7, 900, (370, 0, 13))
        with self.assertRaisesRegex(ValueError, 'No matched control'):
            plan_repairs({cell: (('CAK47', 7, 1234, 5, 1), None)},
                         {('CAK47', 7, 1234, 0, 1): (0,)}, {'CAK47': (4, 49)})

    def test_distinguishes_absence_empty_and_authored_zero(self):
        path = (4, 24)
        self.assertIsNone(choices_at({path: ABSENT, (*path, 0): ABSENT}, path))
        self.assertEqual(choices_at({path: 'U32(0)', (*path, 0): ABSENT}, path), ())
        self.assertEqual(choices_at({path: 'U32(1)', (*path, 0): 'I32(0)', (*path, 1): ABSENT}, path), (0,))

    def test_discovery_skips_a_lifetime_with_an_unmatched_checkpoint(self):
        selected = (370, 0, 13)
        incomplete = (407, 1, 438)
        calibrated = ('CAK47', 7, 1234, 0, 1)
        other_paint = ('CAK47', 7, 1234, 8, 1)
        rows = {(10, 7, 1, selected): (calibrated, None),
                (11, 13, 2, selected): (calibrated, (0,)),
                (12, 7, 3, incomplete): (calibrated, None),
                (13, 13, 4, incomplete): (other_paint, None)}
        chosen, gaps = discover_repairs(rows, {calibrated: (0,)})
        self.assertEqual(set(chosen), {(10, 7, 1, selected), (11, 13, 2, selected)})
        self.assertEqual(gaps, [dict(actor=incomplete, missing_copies=2, unmatched=[((13, 13, 4), other_paint)])])

    def test_discovery_filters_later_class_reuse_from_lifecycle_report(self):
        good = dict(kind='create_or_reenter', raw_decoder_class_name='CAK47', entity=370, serial=13,
                    class_id=0, identity_conflict=False, tick=900, frame_command=7, frame_ordinal=100)
        reused = dict(good, raw_decoder_class_name='CBaseModelEntity', serial=14, class_id=3,
                      tick=901, frame_ordinal=101)
        report = dict(schema='ordered-entity-lifecycle-class-DATA.v1', class_name='CAK47', entries=[good, reused])
        excluded = []
        with patch('tools.upgrader.restore_weapon_bodygroups_v1.inspect', return_value=report):
            actual = creates({}, {}, [], discover={'CAK47'}, exclusions=excluded)
        self.assertEqual(actual, {(100, 7, 900, (370, 0, 13)): 'CAK47'})
        self.assertEqual(excluded, [])

    def test_discovery_refuses_conflicting_values_on_same_tick_create_copies(self):
        actor = (370, 0, 13)
        asset = ('CAK47', 7, 1234, 0, 1)
        rows = {(100, 7, 900, actor): (asset, (1,)), (101, 13, 900, actor): (asset, None)}
        chosen, gaps = discover_repairs(rows, {asset: (0,)})
        self.assertEqual(chosen, {})
        self.assertEqual(gaps, [dict(actor=actor, missing_copies=1, conflicting_create_ticks=[900])])

    def test_cli_groups_samples_by_control_demo(self):
        args = ['original.dem', '--receiver', 'receiver.dem', '--out', 'fresh', '--discover',
                '--control', 'first.dem', '--sample', 'CAK47:370:13:900',
                '--sample-from', 'second.dem', 'CAK47:370:13:900',
                '--sample-from', 'second.dem', 'CKnife:476:23:519']
        with patch('tools.upgrader.restore_weapon_bodygroups_v1.build', return_value=({}, {})) as build:
            with redirect_stdout(StringIO()):
                self.assertEqual(main(args), 0)
        self.assertEqual(build.call_args.args[2], [
            (Path('first.dem').resolve(), [('CAK47', 370, 13, 900)]),
            (Path('second.dem').resolve(), [('CAK47', 370, 13, 900), ('CKnife', 476, 23, 519)]),
        ])
        self.assertEqual(build.call_args.kwargs, {'discover': True, 'legacy_models': [], 'economy_knives': []})

    def test_cli_reuses_a_complete_calibration_and_pins_its_controls(self):
        args = ['original.dem', '--receiver', 'receiver.dem', '--out', 'fresh', '--discover',
                '--calibration-receipt', 'calibration.json',
                '--sample-from', 'knife.dem', 'CKnife:476:23:519']
        ref = dict(path='calibration.json', sha256='calibration', bytes=100)
        control = dict(path='first.dem', sha256='control', bytes=200)
        receipt = dict(schema='weapon-bodygroups-upgrade.v1', discovery=True, unmatched=[], excluded_creates=[],
                       physical_creates_checked=1, authored_legacy_models={}, economy_knife_catalog=None,
                       calibration_inputs=[dict(demo=control, samples=[['CAK47', 370, 13, 900]])])
        with (patch('tools.upgrader.restore_weapon_bodygroups_v1.document', return_value=(ref, receipt)),
              patch('tools.upgrader.restore_weapon_bodygroups_v1.pin_demo', return_value=control),
              patch('tools.upgrader.restore_weapon_bodygroups_v1.build', return_value=({}, {})) as build,
              redirect_stdout(StringIO())):
            self.assertEqual(main(args), 0)
        self.assertEqual(build.call_args.args[2], [(Path('first.dem'), [('CAK47', 370, 13, 900)]),
                                                   (Path('knife.dem').resolve(), [('CKnife', 476, 23, 519)])])
        self.assertEqual(build.call_args.kwargs['calibration_receipt'], ref)


if __name__ == '__main__':
    unittest.main()
