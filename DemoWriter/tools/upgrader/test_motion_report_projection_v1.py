import copy
import unittest

from .motion_report_projection_v1 import project, expand


class CompactSourceMotionTests(unittest.TestCase):
    def inputs(self):
        raw = dict(demo_label=10, client_frame=4, metrics=dict(step=2), graph_fields=dict(history=['original']))
        native = dict(running_windows=[dict(rows=[raw])])
        report = dict(schema='running-native-component-seam-audit.v2', observation=dict(path='native'),
                      accepted_frames=1, rows=[dict(raw, source_snapshot_label=9, source_active_weapon_matches=True)])
        return report, native

    def test_every_native_value_survives_roundtrip_without_repeating_history(self):
        report, native = self.inputs()
        compact = project(report, native)
        self.assertNotIn('graph_fields', compact['rows'][0]['source_annotations'])
        self.assertEqual(expand(compact, report['observation'], native)['rows'], report['rows'])

    def test_mutated_native_pose_metric_is_refused(self):
        report, native = self.inputs()
        compact = project(report, native)
        native['running_windows'][0]['rows'][0]['metrics']['step'] = 0
        with self.assertRaisesRegex(ValueError, 'native row hash'):
            expand(compact, report['observation'], native)

    def test_source_annotations_cannot_override_a_native_field(self):
        report, native = self.inputs()
        compact = project(report, native)
        compact['rows'][0]['source_annotations']['metrics'] = dict(step=0)
        with self.assertRaisesRegex(ValueError, 'non-overriding'):
            expand(compact, report['observation'], native)

    def test_dropped_row_is_not_silently_accepted(self):
        report, native = self.inputs()
        compact = project(report, native)
        compact['rows'].clear()
        with self.assertRaisesRegex(ValueError, 'Every original native row'):
            expand(compact, report['observation'], native)

    def test_another_parent_observation_is_refused(self):
        report, native = self.inputs()
        compact = project(report, native)
        with self.assertRaisesRegex(ValueError, 'exact observation'):
            expand(compact, dict(path='other-native'), native)

    def test_projection_rejects_already_changed_native_rows(self):
        report, native = self.inputs()
        report['rows'][0]['metrics'] = dict(step=0)
        with self.assertRaisesRegex(ValueError, 'changed a native field'):
            project(report, native)


if __name__ == '__main__':
    unittest.main()
