import ast
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from . import component_seam_dataset_v5 as data


class SourcePhaseAdmissionTests(unittest.TestCase):
    def inputs(self):
        root = Path(data.__file__).parent
        ref = dict(path='native', bytes=1, sha256='A')
        original = dict(path='original', bytes=1, sha256='B')
        audit = dict(schema='running-native-component-seam-audit.v2',
            producer=data.io.pin(root/'audit_running_pose_components_v6.py'),
            source_clock_kind='exact_recipe_body_and_typed_component_identity', source_clock_added_offset=0,
            excluded_observation_frames=0, missing_source_motion_fields=[], observation=ref, source=original,
            epoch_proof=dict(recipe_epochs=dict(path='recipes'), component_state=dict(path='components')))
        native = dict(label_boundaries=True, running_windows=[dict(paused_end_clock_matches_console=True)])
        phase = dict(schema='combined-source-body-eye-phase-audit.2000946.v3',
            producer=data.io.pin(root/'audit_combined_pose_phase_v3.py'),
            sampled_aim_producer=data.io.pin(root/'source_sampled_aim_v2.py'),
            source_sampled_relative_aim_checked=True, original_source_scene_angles_used=True,
            observation=ref, source=original, native_bones_used_as_conditioning_values=False,
            rows=[dict(direct_source_eye_bit_exact=True, geometry=dict(cache_time_matches=True))])
        return audit, native, phase, ref

    def reject(self, mutate):
        audit, native, phase, ref = self.inputs()
        mutate(phase)
        with patch.object(data, 'document', side_effect=[({}, audit), (ref, native), ({}, phase)]), \
             patch.object(data, 'load_epochs', return_value=([], {})):
            with self.assertRaisesRegex(ValueError, 'original-source phase inputs'):
                data.load_audit('motion', 'phase')

    def test_candidate_angle_catalog_cannot_replace_original_source(self):
        self.reject(lambda p: p.update(source=dict(path='converted', bytes=1, sha256='C')))

    def test_other_native_observation_is_refused(self):
        self.reject(lambda p: p.update(observation=dict(path='another-native', bytes=1, sha256='D')))

    def test_missing_direct_source_control_is_refused(self):
        self.reject(lambda p: p['rows'][0].update(direct_source_eye_bit_exact=False))

    def test_stronger_admission_keeps_all_grouping_and_metrics_unchanged(self):
        root = Path(data.__file__).parent
        def function(version):
            tree = ast.parse((root/f'component_seam_dataset_v{version}.py').read_text(encoding='utf8'))
            return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'measured_rows')
        self.assertEqual(ast.dump(function(4)), ast.dump(function(5)))


if __name__ == '__main__':
    unittest.main()
