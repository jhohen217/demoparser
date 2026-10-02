import hashlib, importlib.util, json, tempfile, unittest
from pathlib import Path
ROOT=Path(r'C:\\demoparser\\DemoWriter')
TOOL=ROOT/'tools/weapon_zoo/prepare_named_attachment_manifest_14188_v1.py'
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
MANIFEST=ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
def load(p,n):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
class PrepareCliTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.tool=load(TOOL,'prepare_manifest_cli_test')
 def test_serialization_writes_real_newline_and_valid_json(self):
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/'plan.json';plan={'schema':'example','nonascii':'SAS'}
   h=self.tool.write_plan(path,plan);raw=path.read_bytes()
   self.assertTrue(raw.endswith(b'\n'));self.assertFalse(raw.endswith(b'\\n'));self.assertEqual(json.loads(raw),plan);self.assertEqual(h,digest(path))
   with self.assertRaises(FileExistsError):self.tool.write_plan(path,plan)
 def test_actual_v19_v20_prepare_inputs_roundtrip_without_launch(self):
  for version,old in [('v19','attachment19-awp-sas-reference-plan-v1.json'),('v20','attachment20-candidate-plan-v1.json')]:
   q=json.loads((HERE/old).read_text())
   with tempfile.TemporaryDirectory() as td:
    args=type('Args',(),{})();args.base_runner=version;args.recovery_manifest=MANIFEST;args.recovery_manifest_sha256=digest(MANIFEST)
    args.plan=Path(td)/f'{version}.json';args.out=ROOT/f'.scratch/prepare-cli-{version}-no-launch'
    args.demo=Path(q['candidate']);args.demo_sha256=q['candidate_sha256'];args.schedule=Path(q['schedule']);args.kind=q['kind']
    args.source_kind=q.get('source_kind','standard');args.proof=Path(q['proof']);args.proof_sha256=q['proof_sha256']
    receipt=self.tool.prepare(args);raw=args.plan.read_bytes();d=json.loads(raw)
    self.assertTrue(raw.endswith(b'\n'));self.assertFalse(raw.endswith(b'\\n'));self.assertEqual(d['schema'],'named-weapon-attachment-manifest-bound-plan.14188.v1')
    self.assertFalse(receipt['native_execution']);self.assertTrue(receipt['execution_allowed']);self.assertEqual(receipt['sha256'],digest(args.plan))
if __name__=='__main__':unittest.main(verbosity=2)
