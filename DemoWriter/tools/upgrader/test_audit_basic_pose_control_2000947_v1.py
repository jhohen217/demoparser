import copy
import unittest

from .audit_basic_pose_control_2000947_v1 import closed_samples


def fixture():
    pose = dict(model_name='model.vmdl', bone_count=1, records=[[0., 0., 0., 1., 0., 0., 0., 1.]], names=['root'], parents=[-1])
    model = dict(model_name='model.vmdl', resource_binding_present=True, model_bone_count=1, cached_bone_count=1)
    actor = dict(two_pass_equal=True, pawn=copy.deepcopy(pose), weapon=copy.deepcopy(pose))
    scene = dict(two_pass_equal=True, pawn=copy.deepcopy(model), weapon=copy.deepcopy(model))
    sample = dict(requested_tick=100, actual_paused_console_label=100, scene_errors=[], errors=[],
        actors=[actor], scene_metadata=[scene], console_label_stable=True, observer_target_bracketed=True,
        demo_player_before=dict(normalized_tick_readonly_candidate=100),
        demo_player_after=dict(normalized_tick_readonly_candidate=100))
    native = dict(schema='owned-readonly-genuine-control-playback.2000947.v1', state='observations_collected',
        failures=[], process_exit_code=0, recording_provenance=dict(kind='genuine'), owned_process_closed=True,
        source_unchanged=True, runtime_unchanged=True, adapter_sources_unchanged=True, alias_removed=True,
        fps_limit_controls_restored=True, samples=[sample])
    return native, dict(ticks=[100])


class BasicControlAuditTests(unittest.TestCase):
    def test_closed_complete_control(self):
        native, plan = fixture()
        self.assertEqual(closed_samples(native, plan)[0][0], 100)

    def test_different_provider_clock_is_refused(self):
        native, plan = fixture()
        native['samples'][0]['demo_player_after']['normalized_tick_readonly_candidate'] = 101
        with self.assertRaises(ValueError):
            closed_samples(native, plan)

    def test_incomplete_pose_array_is_refused(self):
        native, plan = fixture()
        native['samples'][0]['actors'][0]['weapon']['records'] = []
        with self.assertRaises(ValueError):
            closed_samples(native, plan)

    def test_missing_planned_label_is_refused(self):
        native, plan = fixture()
        plan['ticks'].append(101)
        with self.assertRaises(ValueError):
            closed_samples(native, plan)

    def test_client_must_be_closed_and_restored(self):
        for key in ('owned_process_closed', 'fps_limit_controls_restored'):
            native, plan = fixture()
            native[key] = False
            with self.assertRaises(ValueError):
                closed_samples(native, plan)


if __name__ == '__main__':
    unittest.main()
