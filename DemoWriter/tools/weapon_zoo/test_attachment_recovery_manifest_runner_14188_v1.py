import hashlib, importlib.util, json, tempfile, unittest
from pathlib import Path
ROOT=Path(r'C:\\demoparser\\DemoWriter')
MANIFEST=ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76274-historical.json'
def load(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
class ManifestRunnerTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.verifier=load(ROOT/'tools/weapon_zoo/verify_clean_recovery_manifest_14188_v1.py','manifest_verifier_test')
  here=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
  cls.runners=[load(here/f'run_named_weapon_attachment_14188_{v}.py',f'manifest_runner_{v}') for v in ('v21','v22')]
 def test_historical_manifest_is_valid_but_not_execution_admitted(self):
  a=self.verifier.verify_manifest(MANIFEST,digest(MANIFEST))
  self.assertTrue(a['diagnostic_control_context_qualified']);self.assertFalse(a['execution_allowed']);self.assertFalse(a['native_acceptance']);self.assertFalse(a['gpu_health_or_visibility_qualified'])
  self.assertEqual(a['recovery_runtime_settings'],{'fps_max':30,'windowed':True,'width':1280,'height':720})
 def test_manifest_wrong_hash_refused(self):
  with self.assertRaisesRegex(ValueError,'manifest missing or SHA256 mismatch'):
   self.verifier.verify_manifest(MANIFEST,'0'*64)
 def test_both_callers_bind_exact_pinned_census_and_manifest(self):
  for runner in self.runners:
   a=runner.bind_recovery_manifest(MANIFEST,digest(MANIFEST))
   self.assertEqual(str(runner.simple.CENSUS),a['artifacts']['census_collector']['path'])
   self.assertEqual(a['expected_nvidia_event_record_id'],76274)
 def test_disabled_manifest_blocks_before_base_execute(self):
  for runner in self.runners:
   with tempfile.TemporaryDirectory() as td:
    td=Path(td); plan=td/'plan.json'; fake={'recovery_manifest_path':str(MANIFEST.resolve()),'recovery_manifest_sha256':digest(MANIFEST)}
    plan.write_text(json.dumps(fake),encoding='utf-8');called=[];old=runner._base_execute_for_manifest
    runner._base_execute_for_manifest=lambda *a:called.append(a)
    try:
     with self.assertRaisesRegex(ValueError,'historical or execution-disabled'):
      runner.execute(plan,digest(plan),MANIFEST,digest(MANIFEST))
     self.assertEqual(called,[])
    finally:runner._base_execute_for_manifest=old
 def test_changed_manifest_after_plan_hash_is_rejected(self):
  runner=self.runners[0]
  with tempfile.TemporaryDirectory() as td:
   td=Path(td); edited=json.loads(MANIFEST.read_text());edited['execution_allowed']=True
   m=td/'m.json';m.write_text(json.dumps(edited),encoding='utf-8');plan=td/'p.json';plan.write_text(json.dumps({'recovery_manifest_path':str(MANIFEST.resolve()),'recovery_manifest_sha256':digest(MANIFEST)}),encoding='utf-8')
   with self.assertRaisesRegex(ValueError,'Execution manifest differs'):
    runner.execute(plan,digest(plan),m,digest(m))
if __name__=='__main__':unittest.main(verbosity=2)
