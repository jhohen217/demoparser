import copy
import unittest

from .capture_source_roles_v1 import select, validate_motion_rows, require_clock_correspondence, GENUINE, CANDIDATE


class OriginalSourceRoles(unittest.TestCase):
    def inputs(self):
        original = dict(path='original.dem', bytes=3, sha256='A')
        converted = dict(path='converted.dem', bytes=4, sha256='B')
        native = dict(schema=CANDIDATE, demo=converted)
        roster = dict(source=original)
        plan = dict(source=converted, original_source=original)
        motion = dict(source=original, candidate=converted)
        return original, converted, native, roster, plan, motion

    def test_converted_demo_never_supplies_original_values(self):
        original, converted, native, roster, plan, motion = self.inputs()
        result = select(native, roster, plan, motion)
        self.assertEqual(result['original_source'], original)
        self.assertEqual(result['native_demo'], converted)

    def test_candidate_without_original_proof_is_refused(self):
        _, _, native, roster, plan, _ = self.inputs()
        with self.assertRaisesRegex(ValueError, 'motion proof'):
            select(native, roster, plan)

    def test_candidate_cannot_name_itself_as_its_original(self):
        _, converted, native, roster, plan, motion = self.inputs()
        plan['original_source'] = converted
        with self.assertRaisesRegex(ValueError, 'immutable capture roster'):
            select(native, roster, plan, motion)

    def test_another_original_in_motion_proof_is_refused(self):
        _, _, native, roster, plan, motion = self.inputs()
        motion['source'] = dict(path='unrelated.dem')
        with self.assertRaisesRegex(ValueError, 'roles must match'):
            select(native, roster, plan, motion)

    def test_copy_of_candidate_under_another_path_is_not_an_original(self):
        _, converted, native, roster, plan, motion = self.inputs()
        alias = dict(converted, path='copied-native.dem')
        roster['source'] = plan['original_source'] = motion['source'] = alias
        with self.assertRaisesRegex(ValueError, 'immutable capture roster'):
            select(native, roster, plan, motion)

    def test_genuine_reference_is_explicit_not_a_candidate_fallback(self):
        original, _, _, _, _, _ = self.inputs()
        native = dict(schema=GENUINE, demo=original, recording_provenance=dict(kind='genuine'))
        self.assertEqual(select(native, dict(recorded_demo=original), dict(source=original))['role'], 'genuine_reference')
        native['schema'] = CANDIDATE
        with self.assertRaises(ValueError):
            select(native, dict(source=original), dict(source=original))

    def test_history_clock_mismatch_is_not_hidden_by_matching_observed_labels(self):
        require_clock_correspondence({101: 50, 102: 51}, {101: 50, 102: 51})
        with self.assertRaisesRegex(ValueError, 'Every selected original'):
            require_clock_correspondence({100: 49, 101: 50}, {100: 48, 101: 50})

    def test_missing_clock_is_not_a_zero_offset_proof(self):
        with self.assertRaises(ValueError):
            require_clock_correspondence({}, {})


class FullOriginalMotionRows(unittest.TestCase):
    def fixture(self):
        raw = dict(demo_label=10, client_frame=100, active_weapon_wire_handle=34, metrics=dict(step=2))
        native = dict(demo=dict(path='native'), running_windows=[dict(rows=[raw])])
        row = dict(raw, source_active_weapon_matches=True, source_active_weapon_wire_handle=34,
                   source_body_snapshot_label=8, source_snapshot_label=10)
        audit = dict(schema='running-native-component-seam-audit.v2', observation=dict(path='raw'),
            candidate=native['demo'], source_clock_kind='exact_recipe_body_and_typed_component_identity',
            source_clock_added_offset=0, excluded_observation_frames=0, missing_source_motion_fields=[],
            rows=[row], accepted_frames=1)
        bindings = [dict(body_packet_label=8, component_packet_label=10)]
        return native, audit, bindings

    def test_separate_body_and_live_epochs_are_retained(self):
        native, audit, bindings = self.fixture()
        validate_motion_rows(dict(path='raw'), native, audit, bindings)

    def test_altered_native_metric_is_not_accepted_as_original_data(self):
        native, audit, bindings = self.fixture()
        audit['rows'][0]['metrics'] = dict(step=0)
        with self.assertRaisesRegex(ValueError, 'untouched native row'):
            validate_motion_rows(dict(path='raw'), native, audit, bindings)

    def test_missing_row_is_not_silently_dropped(self):
        native, audit, bindings = self.fixture()
        audit['rows'].clear()
        with self.assertRaisesRegex(ValueError, 'Complete same-observation'):
            validate_motion_rows(dict(path='raw'), native, audit, bindings)


if __name__ == '__main__':
    unittest.main()
