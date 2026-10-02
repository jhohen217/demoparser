import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
SCRIPT=HERE/'run_corrected_combined_noimage_14188_v16.py'
ROOT=HERE.parents[2]
DEMO=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
DEMO_SHA='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
spec=importlib.util.spec_from_file_location('noimage_v16_test',SCRIPT)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
class V16AdmissionTests(unittest.TestCase):
    def test_actual_prepare_binds_fresh_candidate_five_seeks_current_census_and_recovery_settings(self):
        out=ROOT/'.scratch/noimage-v16-test-output-not-created'
        plan=module.prepare(out,DEMO,DEMO_SHA)
        self.assertEqual(plan['schema'],'corrected-combined-noimage-native-plan.14188.v16')
        self.assertEqual(plan['candidate_sha256'],DEMO_SHA)
        self.assertEqual(plan['checkpoint_seeks'],[600,2000,5200,3900,7750])
        self.assertEqual(plan['full_playback_last_tick'],7859)
        self.assertEqual(plan['expected_nvidia_event_record_id'],76277)
        self.assertEqual(plan['census_path'],str(module.CENSUS))
        self.assertEqual(plan['census_sha256'],module.CENSUS_SHA)
        self.assertEqual(plan['pins'][str(module.CENSUS)],module.CENSUS_SHA)
        self.assertEqual(plan['runtime_settings'],{'fps_max':30,'windowed':True,'width':1280,'height':720})
        self.assertEqual(plan['pins'][str(module.RECOVERY_MANIFEST)],module.RECOVERY_MANIFEST_SHA)
        self.assertIn(str(module.OWNED),plan['pins'])
        self.assertIs(plan['images_requested'],False)
        self.assertIs(plan['native_execution_performed'],False)
        self.assertFalse(out.exists())
    def test_plan_refuses_stale_census_pin(self):
        original_sha=module.sha
        with patch.object(module,'sha',side_effect=lambda p: '0'*64 if Path(p)==module.CENSUS else original_sha(p)):
            with self.assertRaisesRegex(ValueError,'Current event76277 census V4 changed'):
                module.prepare(ROOT/'.scratch/noimage-v16-test-stale-out',DEMO,DEMO_SHA)
    def test_prepare_does_not_run_host_census(self):
        out=ROOT/'.scratch/noimage-v16-test-output-not-created'
        with patch.object(module.subprocess,'run',side_effect=AssertionError('prepare invoked a subprocess')):
            plan=module.prepare(out,DEMO,DEMO_SHA)
        self.assertEqual(plan['census_sha256'],module.CENSUS_SHA)
        self.assertFalse(out.exists())
    def test_current_runtime_manifest_refusal(self):
        with patch.object(module,'RECOVERY_MANIFEST_SHA','0'*64):
            with self.assertRaisesRegex(ValueError,'Current controlled recovery manifest changed'):
                module.prepare(ROOT/'.scratch/noimage-v16-test-manifest-out',DEMO,DEMO_SHA)
if __name__=='__main__':unittest.main(verbosity=2)
