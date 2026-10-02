from __future__ import annotations
import importlib.util, tempfile, unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
RUN=HERE/'run_derived_sequence_attachment_14188_v1.py'
spec=importlib.util.spec_from_file_location('derived_seq_v1_test',RUN);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
PLAN=Path(r'C:\demoparser\DemoWriter\reports\build-transition-14188-20261001\awp-sequence-one-field-ab-v2-audit-v1\attachment31-derived-scalar-plan-v2.json')
SAVED=__import__('json').loads(PLAN.read_text())
class DerivedSequencePrepareTests(unittest.TestCase):
 def fresh(self,name):return Path(r'C:\demoparser\DemoWriter\.scratch')/('attachment31-test-'+name)
 def inputs(self,out):return (out,m.DERIVED,m.DERIVED_SHA,m.SCHEDULE,'diagnostic',m.PROOF,m.PROOF_SHA,m.SOURCE_KIND)
 def test_actual_prepare_revalidates_base_then_derivation(self):
  out=self.fresh('actual');self.assertFalse(out.exists())
  plan=m.prepare(*self.inputs(out))
  self.assertEqual(plan['candidate_sha256'],m.DERIVED_SHA)
  self.assertEqual(plan['derived_scalar_parent']['candidate_sha256'],m.BASE_SHA)
  self.assertEqual(plan['derived_scalar_parent']['proof_sha256'],m.PROOF_SHA)
  self.assertFalse(plan['derived_scalar_admission']['native_success_inherited'])
  self.assertFalse(plan['acceptance'])
  self.assertIn(str(RUN.resolve()),plan['pins'])
  self.assertFalse(out.exists())
 def test_wrong_candidate_rejected_before_original_binding(self):
  old=m.ORIGINAL_V20_PREPARE;seen=[];m.ORIGINAL_V20_PREPARE=lambda *a,**k:seen.append(a)
  try:
   with self.assertRaises(ValueError):m.prepare(*self.inputs(self.fresh('wrongdemo'))[:1],m.BASE,m.BASE_SHA,m.SCHEDULE,'diagnostic',m.PROOF,m.PROOF_SHA,m.SOURCE_KIND)
   self.assertEqual(seen,[])
  finally:m.ORIGINAL_V20_PREPARE=old
 def test_wrong_original_proof_rejected_before_original_binding(self):
  out=self.fresh('wrongproof');old=m.ORIGINAL_V20_PREPARE;seen=[];m.ORIGINAL_V20_PREPARE=lambda *a,**k:seen.append(a)
  try:
   with self.assertRaises(ValueError):m.prepare(out,m.DERIVED,m.DERIVED_SHA,m.SCHEDULE,'diagnostic',m.PROOF,m.PROOF_SHA+'0',m.SOURCE_KIND)
   self.assertEqual(seen,[])
  finally:m.ORIGINAL_V20_PREPARE=old
 def test_wrong_capture_schedule_rejected_before_original_binding(self):
  out=self.fresh('wrongschedule');old=m.ORIGINAL_V20_PREPARE;seen=[];m.ORIGINAL_V20_PREPARE=lambda *a,**k:seen.append(a)
  try:
   with self.assertRaises(ValueError):m.prepare(out,m.DERIVED,m.DERIVED_SHA,m.WRITE_SCHEDULE,'diagnostic',m.PROOF,m.PROOF_SHA,m.SOURCE_KIND)
   self.assertEqual(seen,[])
  finally:m.ORIGINAL_V20_PREPARE=old
 def test_non_diagnostic_scope_rejected_before_original_binding(self):
  out=self.fresh('wrongkind');old=m.ORIGINAL_V20_PREPARE;seen=[];m.ORIGINAL_V20_PREPARE=lambda *a,**k:seen.append(a)
  try:
   with self.assertRaises(ValueError):m.prepare(out,m.DERIVED,m.DERIVED_SHA,m.SCHEDULE,'candidate',m.PROOF,m.PROOF_SHA,m.SOURCE_KIND)
   with self.assertRaises(ValueError):m.prepare(out,m.DERIVED,m.DERIVED_SHA,m.SCHEDULE,'diagnostic',m.PROOF,m.PROOF_SHA,'standard')
   self.assertEqual(seen,[])
  finally:m.ORIGINAL_V20_PREPARE=old
 def test_modified_derived_pin_fails_before_original_binding(self):
  out=self.fresh('changed-derived');oldsha=m.sha;oldprep=m.ORIGINAL_V20_PREPARE;seen=[]
  m.ORIGINAL_V20_PREPARE=lambda *a,**k:seen.append(a)
  m.sha=lambda p:('0'*64 if Path(p).resolve()==m.DERIVED.resolve() else oldsha(p))
  try:
   with self.assertRaises(ValueError):m.prepare(out,m.DERIVED,m.DERIVED_SHA,m.SCHEDULE,'diagnostic',m.PROOF,m.PROOF_SHA,m.SOURCE_KIND)
   self.assertEqual(seen,[])
  finally:m.sha=oldsha;m.ORIGINAL_V20_PREPARE=oldprep
if __name__=='__main__':unittest.main(verbosity=2)

