import copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).parent
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load('cutoff_admission',HERE/'admit_snapshot_cutoff_14188_v1.py')
fixture=load('cutoff_fixture',HERE/'test_audit_exact_pose_seam_14188_v1.py')
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.out=Path(self.tmp.name).resolve()
        self.rows,self.pawn,self.clock=fixture.fixture();self.native=self.rows[1]['server_tick'];self.h=self.pawn['pawn']['handle'];self.tick=1549
        probe=copy.deepcopy(self.rows)
        for r in probe:r['capture_id']=2
        for r in (probe[0],probe[-1]):r['stop_after_server_tick']=-1
        path=self.out/f'probe-demo-{self.tick}-server-{self.native}-capture-2.jsonl';path.write_bytes(fixture.encode(probe))
        self.summary={'capture_id':1,'native_server_tick':self.native,'demo_tick':self.tick,'demo_tick_after':self.tick,'target_full_handle':self.h,
            'handles':[f'0x{self.h:08x}'],'complete':True,'capture_lifecycle_completed':True,'single_native_server_tick':True,'output_count_equals_bone_count':True,
            'samples':1,'output_count_mismatches':[],'actual_capture_start':self.rows[0],'footer':self.rows[-1],
            'paused_scope':{'demo_tick':self.tick,'demo_tick_after_probe':self.tick,'demo_tick_after_archive':self.tick,'demo_tick_after_actual':self.tick,'native_server_tick':self.native,'single_native_server_tick':True},
            'probe':{'capture_id':2,'complete':True,'samples':1,'server_tick':self.native,'archive_path':str(path),'archive_sha256':m.sha(path)}}
    def admit(self):return m.admit(self.summary,fixture.encode(self.rows),self.tick,self.h,self.out)
    def test_original_probe_and_actual_summary_bind_native_cutoff(self):
        r=self.admit();self.assertEqual(r['native_cutoff'],self.native);self.assertFalse(r['external_clock_phase_qualified'])
    def test_wrong_public_tick_target_native_summary_refused(self):
        original=copy.deepcopy(self.summary)
        for key,value in [('demo_tick_after',1551),('target_full_handle',self.h+1),('native_server_tick',self.native+1),('complete',False),('samples',2),('capture_id',True)]:
            self.summary=copy.deepcopy(original);self.summary[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):self.admit()
    def test_helper_start_footer_must_equal_actual_raw(self):
        for key in ('actual_capture_start','footer'):
            saved=copy.deepcopy(self.summary[key]);self.summary[key]=dict(saved,stop_after_server_tick=self.native+1)
            with self.subTest(key=key),self.assertRaises(ValueError):self.admit()
            self.summary[key]=saved
    def test_probe_bytes_hash_and_identity_guard(self):
        path=Path(self.summary['probe']['archive_path']);raw=path.read_bytes();rows=list(map(json.loads,raw.splitlines()))
        rows[1]['entity_handle']+=1;path.write_bytes(fixture.encode(rows))
        with self.assertRaisesRegex(ValueError,'hash'):self.admit()
        self.summary['probe']['archive_sha256']=m.sha(path)
        with self.assertRaisesRegex(ValueError,'target'):self.admit()
    def test_probe_loss_and_generation_change_refused_even_with_valid_hash(self):
        path=Path(self.summary['probe']['archive_path']);original=path.read_bytes()
        for key,value in [('dropped_samples',1),('write_errors',None)]:
            rows=list(map(json.loads,original.splitlines()));rows[-1][key]=value;path.write_bytes(fixture.encode(rows));self.summary['probe']['archive_sha256']=m.sha(path)
            with self.subTest(key=key),self.assertRaises(ValueError):self.admit()
        rows=list(map(json.loads,original.splitlines()));rows[1]['model']='0x400000';path.write_bytes(fixture.encode(rows));self.summary['probe']['archive_sha256']=m.sha(path)
        with self.assertRaisesRegex(ValueError,'model'):self.admit()
    def test_archive_outside_exact_original_probe_path_refused(self):
        source=Path(self.summary['probe']['archive_path']);other=self.out/'other.jsonl';other.write_bytes(source.read_bytes());self.summary['probe']['archive_path']=str(other)
        with self.assertRaisesRegex(ValueError,'path'):self.admit()
if __name__=='__main__':unittest.main(verbosity=2)
