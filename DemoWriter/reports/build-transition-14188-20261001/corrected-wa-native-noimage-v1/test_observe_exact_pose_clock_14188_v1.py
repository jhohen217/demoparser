import copy,importlib.util,json,struct,unittest
from pathlib import Path

HERE=Path(__file__).parent
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load('pose_clock_observer',HERE/'observe_exact_pose_clock_14188_v1.py')
fixture=load('pose_clock_fixture',HERE/'test_audit_exact_pose_seam_14188_v1.py')

class Tests(unittest.TestCase):
    def observe(self,rows,pawn,clock):return m.observe_stream(fixture.encode(rows),1,pawn,clock)
    def mismatch(self):
        rows,pawn,clock=fixture.fixture();clock['client_time']+=.001
        return rows,pawn,clock
    def test_original_rejects_mismatch_observer_retains_both_clocks(self):
        rows,pawn,clock=self.mismatch()
        with self.assertRaisesRegex(ValueError,'Callback native time bits differ'):
            fixture.m.admit_stream(fixture.encode(rows),1,pawn,clock)
        result=self.observe(rows,pawn,clock)
        self.assertFalse(result['strict_external_time_match']);self.assertFalse(result['phase_qualification'])
        self.assertTrue(result['all_bones_valid']);self.assertEqual(result['external_clock'],clock)
        self.assertEqual(result['row'],rows[1]);self.assertFalse(result['physical_acceptance'])
    def test_equal_clocks_remain_observation_not_acceptance(self):
        rows,pawn,clock=fixture.fixture();result=self.observe(rows,pawn,clock)
        self.assertTrue(result['strict_external_time_match']);self.assertFalse(result['physical_acceptance'])
    def test_checks_after_time_guard_still_reject(self):
        for key,value in [('frame_id',None),('bone_count',0),('output_count',3),('incomplete',True),
                          ('transforms',[[float('nan')]*12]*2),('valid_mask',[-1])]:
            with self.subTest(key=key):
                rows,pawn,clock=self.mismatch();rows[1][key]=value
                with self.assertRaises(ValueError):self.observe(rows,pawn,clock)
    def test_identity_tick_cutoff_and_losses_reject(self):
        for mutation in ('identity','tick','cutoff','loss','owner'):
            with self.subTest(mutation=mutation):
                rows,pawn,clock=self.mismatch()
                if mutation=='identity':rows[1]['entity_serial']+=1
                elif mutation=='tick':rows[1]['server_tick']+=1
                elif mutation=='cutoff':rows[0]['stop_after_server_tick']+=1
                elif mutation=='loss':rows[-1]['dropped_samples']=1
                else:pawn['presentation']['scene_owner']='0x400000'
                with self.assertRaises(ValueError):self.observe(rows,pawn,clock)
    def test_callback_time_is_finite_exact_u32_not_self_join(self):
        for bits in ('0x7fc00000','0x7f800000','0x1','0X00000000',123,None):
            rows,pawn,clock=self.mismatch();rows[1]['demo_time_f32_bits']=bits
            with self.assertRaises(ValueError):self.observe(rows,pawn,clock)
    def test_partial_mask_preserved(self):
        rows,pawn,clock=self.mismatch();rows[1]['valid_mask']=[1]
        self.assertFalse(self.observe(rows,pawn,clock)['all_bones_valid'])
    def test_original_strict_result_retained_in_diagnostic_wrapper(self):
        rows,pawn,clock=self.mismatch()
        result=m.diagnostic_stream(fixture.encode(rows),1,pawn,clock)
        self.assertFalse(result['original_strict_admission'])
        self.assertEqual(result['original_strict_rejection']['message'],'Callback native time bits differ')
        rows,pawn,clock=fixture.fixture()
        result=m.diagnostic_stream(fixture.encode(rows),1,pawn,clock)
        self.assertTrue(result['original_strict_admission']);self.assertIsNone(result['original_strict_rejection'])

if __name__=='__main__':unittest.main(verbosity=2)
