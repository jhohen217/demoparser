import importlib.util,unittest
from pathlib import Path
HERE=Path(__file__).parent
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load('clock_observer_v2',HERE/'observe_exact_pose_clock_14188_v2.py')
fixture=load('clock_fixture_v2',HERE/'test_audit_exact_pose_seam_14188_v1.py')
class Tests(unittest.TestCase):
    def observe(self,rows,pawn,clock,cutoff=None):
        return m.diagnostic_stream(fixture.encode(rows),1,pawn,clock,native_cutoff=rows[0]['stop_after_server_tick'] if cutoff is None else cutoff)
    def test_external_tick_mismatch_retains_original_refusal_and_actual_cutoff(self):
        rows,pawn,clock=fixture.fixture();clock['client_tick']+=1
        result=self.observe(rows,pawn,clock)
        self.assertEqual(result['external_clock'],clock)
        self.assertFalse(result['original_strict_admission']);self.assertFalse(result['strict_external_tick_match'])
        self.assertEqual(result['original_strict_rejection']['message'],'Actual callback native cursor/cutoff differs')
        self.assertEqual(result['snapshot_native_cutoff'],rows[1]['server_tick'])
        self.assertFalse(result['phase_qualification']);self.assertTrue(result['all_bones_valid'])
    def test_time_refusal_and_matching_clocks_remain_nonacceptance(self):
        rows,pawn,clock=fixture.fixture();clock['client_time']+=.001
        result=self.observe(rows,pawn,clock)
        self.assertEqual(result['original_strict_rejection']['message'],'Callback native time bits differ')
        rows,pawn,clock=fixture.fixture();result=self.observe(rows,pawn,clock)
        self.assertTrue(result['original_strict_admission']);self.assertFalse(result['physical_acceptance'])
    def test_cutoff_mutation_and_boolean_rejected(self):
        rows,pawn,clock=fixture.fixture()
        for cutoff in (True,rows[1]['server_tick']+1,2**40):
            with self.subTest(cutoff=cutoff),self.assertRaises(ValueError):self.observe(rows,pawn,clock,cutoff)
    def test_tick_phase_observation_does_not_admit_bad_stream_or_identity(self):
        for key,value in [('entity_handle',1),('frame_id',None),('bone_count',0),('output_count',3),('incomplete',True),('transforms',[[float('nan')]*12]*2),('valid_mask',[-1])]:
            rows,pawn,clock=fixture.fixture();clock['client_tick']+=1;rows[1][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):self.observe(rows,pawn,clock)
    def test_start_footer_callback_tick_disagreement_rejected(self):
        for index in (0,1,2):
            rows,pawn,clock=fixture.fixture();clock['client_tick']+=1
            rows[index]['server_tick' if index==1 else 'stop_after_server_tick']+=1
            with self.subTest(index=index),self.assertRaises(ValueError):self.observe(rows,pawn,clock,rows[1]['server_tick'])
    def test_loss_and_nonfinite_callback_rejected_after_external_mismatch(self):
        for mutation in ('loss','time','clock'):
            rows,pawn,clock=fixture.fixture();clock['client_tick']+=1
            if mutation=='loss':rows[-1]['dropped_samples']=1
            elif mutation=='time':rows[1]['demo_time_f32_bits']='0x7fc00000'
            else:clock['client_time']=float('inf')
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):self.observe(rows,pawn,clock)
if __name__=='__main__':unittest.main(verbosity=2)
