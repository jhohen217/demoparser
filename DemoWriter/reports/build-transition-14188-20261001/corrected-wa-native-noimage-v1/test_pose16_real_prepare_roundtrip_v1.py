"""Real input preparation and executable admission; no native effects permitted."""
import copy,hashlib,importlib.util,json,sys,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
SOURCE=HERE/'run_corrected_combined_exact_pose_14188_v16.py'
s=importlib.util.spec_from_file_location('pose16_real_roundtrip_test',SOURCE);m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
PARENT_PLAN=HERE.parent/'two-tick-geometry-cpu-checkpoint-v1/pose15-root-plan.json'
class Tests(unittest.TestCase):
    def actual(self):
        p=json.loads(PARENT_PLAN.read_text());out=m.simple.SCRATCH/('pose16-cpu-uncreated-'+uuid.uuid4().hex)
        p=m.prepare(out,Path(p['candidate']),p['candidate_sha256'],Path(p['binding_receipt']),p['binding_receipt_sha256'],Path(p['recipe_inputs']))
        return p
    def test_actual_prepare_saved_loaded_equals_exact_execute_path_arguments(self):
        p=self.actual()
        with tempfile.TemporaryDirectory(prefix='pose16-json-cpu-',dir=m.simple.SCRATCH) as td:
            path=Path(td)/'plan.json';m.write(path,p);r=json.loads(path.read_text());actual=m.prepare(Path(r['output']),Path(r['candidate']),r['candidate_sha256'],Path(r['binding_receipt']),r['binding_receipt_sha256'],Path(r['recipe_inputs']))
            self.assertEqual(actual,r);self.assertFalse(Path(r['output']).exists());self.assertTrue(all(type(k) is str for t in ('1547','1549','1551') for k in actual['source_expected'][t]))
    def test_actual_execute_refuses_changed_source_weapon_before_native_dispatch(self):
        p=self.actual();p=copy.deepcopy(p);p['source_expected']['1547']['143']['weapon_class']='CPU_MUTATED_WEAPON'
        with tempfile.TemporaryDirectory(prefix='pose16-refusal-cpu-',dir=m.simple.SCRATCH) as td:
            path=Path(td)/'plan.json';m.write(path,p)
            with patch.object(m.subprocess,'run',side_effect=AssertionError('Native dispatch forbidden')) as native:
                with self.assertRaisesRegex(ValueError,'Optional prepared contract changed'):m.execute(path,m.sha(path))
                native.assert_not_called()
            self.assertFalse(Path(p['output']).exists())
    def test_minimal_builder_bytes_match_and_execute_stage_is_unchanged(self):
        import build_pose16_json_key_successor_v1 as builder
        self.assertEqual(builder.source(),SOURCE.read_bytes());old=builder.PARENT.read_text();new=SOURCE.read_text();a=old[old.index('def execute('):old.index('def main(')];b=new[new.index('def execute('):new.index('def main(')]
        self.assertEqual(a.replace('corrected-combined-context-pose-run.14188.v15','corrected-combined-context-pose-run.14188.v16'),b)
if __name__=='__main__':unittest.main(verbosity=2)
