import ast
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from . import capture_equivalence_2000947_v2 as capture
from . import component_seam_dataset_v9 as dataset
from .port.prepare_current_source_gate_2000947_v1 import MODULES, project_previous


class CurrentSourceGateTests(unittest.TestCase):
    def test_audits_keep_every_original_guard_and_formula(self):
        root = Path(__file__).parent
        for old,new in MODULES.items():
            with self.subTest(module=new):
                self.assertEqual(ast.dump(ast.parse((root/(old+'.py')).read_text(encoding='utf8'))),
                    ast.dump(ast.parse(project_previous((root/(new+'.py')).read_text(encoding='utf8')))))

    def test_admission_proof_checks_the_current_source_bytes(self):
        capture.admission_only_sources()
        with patch.object(capture,'same_original_shape',return_value=False):
            with self.assertRaises(ValueError):capture.admission_only_sources()

    def native(self, version):
        pin = capture.io.pin
        root = capture.ROOT
        wrapper = pin(root/('capture_readonly_pose_2000947_v'+str(version)+'.py'))
        dependencies = [wrapper,pin(root/'readonly_combined_pose_phase_2000947_v6.py')]
        if version == 5:dependencies += [pin(root/'validate_recorded_reference_2000947_v1.py')]
        return dict(reader=wrapper,adapter_sources=dependencies,
            producer=pin(root/'capture_readonly_pose_step_2000946_v4.py'),runtime={'sha256':'same-runtime'},
            running_metrics='actual-metrics',requested_observer_modes=[4],fast_mode=True,
            exact_seek=True,label_boundaries=True,observer_preroll_ticks=2,seek_timescale=.125,fps_limit=30,
            run_sample_limit=1500,demo_prediction_control={'actual':0},demo_prediction_control_restored=True,
            running_windows=[dict(timescale=.125,wall_seconds=4)],samples=[])

    def test_actual_reader_identities_are_preserved_across_comparison(self):
        a,b = self.native(4),self.native(5)
        before = copy.deepcopy((a,b))
        capture.same_capture(a,b)
        self.assertEqual((a,b),before)
        self.assertNotEqual(a['reader'],b['reader'])

    def test_observation_control_differences_are_refused(self):
        for key,value in (('fps_limit',31),('run_sample_limit',1400),('running_metrics','other-metrics'),
                          ('requested_observer_modes',[5]),('observer_preroll_ticks',3)):
            with self.subTest(field=key):
                a,b = self.native(4),self.native(5)
                b[key] = value
                with self.assertRaises(ValueError):capture.same_capture(a,b)

    def test_measurement_dependency_differences_are_refused(self):
        a,b = self.native(4),self.native(5)
        b['adapter_sources'].append(capture.io.pin(capture.ROOT/'normal_step_preroll_2000947_v4.py'))
        with self.assertRaises(ValueError):capture.same_capture(a,b)

    def test_v5_requires_its_actual_source_validator_dependency(self):
        a = self.native(5)
        a['adapter_sources'].pop()
        with self.assertRaises(ValueError):capture.check_capture(a,[a['reader']])

    def test_unknown_audit_is_not_fallen_back_to_training_path(self):
        with patch.object(dataset,'document',return_value=({},dict(producer={'path':'unknown'}))), \
             patch.object(dataset.retained,'load_audit') as retained, \
             patch.object(dataset.current,'load_audit') as current:
            with self.assertRaises(ValueError):dataset.load_audit('motion','phase')
            retained.assert_not_called()
            current.assert_not_called()

    def test_unchanged_training_path_is_dispatched_by_actual_producer(self):
        producer = capture.io.pin(Path(__file__).with_name('audit_running_pose_components_v8.py'))
        with patch.object(dataset,'document',return_value=({},dict(producer=producer))), \
             patch.object(dataset.retained,'load_audit',return_value='retained') as retained, \
             patch.object(dataset.current,'load_audit') as current:
            self.assertEqual(dataset.load_audit('motion','phase'),'retained')
            retained.assert_called_once_with('motion','phase')
            current.assert_not_called()


if __name__ == '__main__':
    unittest.main()
