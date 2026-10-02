import hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(r'C:\\demoparser\\DemoWriter')
MODULE=ROOT/'tools/weapon_zoo/admit_clean_recovery_context_14188_v1.py'
spec=importlib.util.spec_from_file_location('recovery_admission_test',MODULE);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
class RecoveryAdmissionTests(unittest.TestCase):
 def test_actual_closed_lowfps_recovery_and76274_census_admitted_as_limited_diagnostic(self):
  r=m.verify();self.assertTrue(r['diagnostic_control_context_qualified']);self.assertFalse(r['gpu_health_or_visibility_qualified']);self.assertFalse(r['native_acceptance']);self.assertEqual(r['recovery_runtime_settings'],{'fps_max':30,'windowed':True,'width':1280,'height':720});self.assertEqual(r['historical_nv_event']['record_id'],76274)
 def test_wrong_result_hash_fails_before_consumers(self):
  with mock.patch.object(m,'RESULT_SHA','0'*64):
   with self.assertRaisesRegex(ValueError,'Recovery admission input changed'):m.verify()
 def test_semantically_changed_result_rejected_even_when_pinned(self):
  original=json.loads(m.RESULT.read_text());original['argv']=list(original['argv']);original['argv'][original['argv'].index('30')]='256'
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'result.json';p.write_text(json.dumps(original));
   with mock.patch.object(m,'RESULT',p),mock.patch.object(m,'RESULT_SHA',digest(p)):
    with self.assertRaisesRegex(ValueError,'Recovery launch settings differ'):m.verify()
 def test_semantically_changed_nv_event_rejected_even_when_pinned(self):
  original=json.loads(m.NV_EVENT.read_text());original['level']='Information'
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'event.json';p.write_text(json.dumps(original));
   with mock.patch.object(m,'NV_EVENT',p),mock.patch.object(m,'NV_EVENT_SHA',digest(p)):
    with self.assertRaisesRegex(ValueError,'Expected historical NVIDIA event'):m.verify()
 def test_capture_candidate_in_external_census_blocks_rejoin(self):
  original=json.loads(m.BEFORE.read_text());original['other_capture_candidates']=[{'pid':5,'path':'B:/ag2-parity/fake.exe'}]
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'before.json';p.write_text(json.dumps(original));
   with mock.patch.object(m,'BEFORE',p),mock.patch.object(m,'BEFORE_SHA',digest(p)):
    with self.assertRaisesRegex(ValueError,'External capture process census'):m.verify()
if __name__=='__main__':unittest.main(verbosity=2)
