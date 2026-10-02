"""Closed-session joins against actual archived metadata, synthetic198F alias.

This checks admission logic only; no native zero qualification is claimed.
"""
import copy
import json
import unittest
from pathlib import Path
from tools.weapon_zoo import qualify_generated_body_zero_restore_14188_v2 as m

class ClosedSession(unittest.TestCase):
    def fixture(self):
        result=json.loads((m.old.reader.ROOT/'.scratch/controller-words-diagnostic-v3-root/result.json').read_text())
        case=result['cases'][0];session=json.loads(Path(case['cleanup']['session_path']).read_text())
        digest='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
        case['owner']['demo_sha256_pin']=digest
        session['demo_sha256_pin']=digest
        return case,session,digest
    def test_actual_session_shape_with_explicit_synthetic_candidate_alias(self):
        case,session,digest=self.fixture();m.validate_session(case,session,digest)
    def test_wrong_actual_loaded_demo_hash_refuses_even_with_correct_case_hash(self):
        case,session,digest=self.fixture();session['demo_sha256_pin']='AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9'
        with self.assertRaisesRegex(ValueError,'Closed session'):m.validate_session(case,session,digest)
    def test_generation_owner_configuration_and_diagnostic_error_refused(self):
        case,session,digest=self.fixture()
        for key,value in [('lookat_restored',False),('pid_released',session['pid_released']+1),
                          ('expected_process_start_utc_ticks',session['expected_process_start_utc_ticks']+1),('owner_token','n14185_owner_foreign')]:
            changed=copy.deepcopy(session);changed[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):m.validate_session(case,changed,digest)
        case['diagnostic_error']={'message':'guard failed'}
        with self.assertRaisesRegex(ValueError,'diagnostic error'):m.validate_session(case,session,digest)

if __name__=='__main__':unittest.main()
