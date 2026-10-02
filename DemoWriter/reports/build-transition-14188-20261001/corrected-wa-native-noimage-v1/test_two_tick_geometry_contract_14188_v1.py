import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
import two_tick_geometry_contract_14188_v1 as c
import select_reciprocal_named_chase_14188_v1 as selector
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class Tests(unittest.TestCase):
    def test_actual_partial_run_is_diagnostic_not_whole_pass(self):
        p=HERE.parents[2]/'.scratch/final-14188-backward-hud-world-v4-root/validation-receipt.json'
        # The real receipt retains selector failure and one valid all-ten-actor row.
        pose=load(HERE/'run_corrected_combined_exact_pose_14188_v15.py','actual_pose15_admission')
        r=json.loads(p.read_text());demo=Path(r['owner']['demo_path']);a=c.admit(p,c.sha(p),demo,c.sha(demo),load,pose.admit_query_worker)
        self.assertEqual(a['original_failure']['message'],'Chase selector deadline');self.assertFalse(a['full_noimage_validation_passed']);self.assertFalse(a['acceptance'])
    def test_actual_tick_endpoints_and_only_one_mutation(self):
        for delta in (1,2,3):
            class Net:
                tick=1547;commands=[]
                def command(self,commands,timeout):self.commands.append(commands);self.tick+=delta;return 'raw'
            n=Net()
            def exact(n,t):
                c.require(n.tick==t,'Actual public endpoint differs');return {'demo_tick_reads':[t,t]}
            if delta==2:
                r=c.step(n,1549,lambda:None,exact);self.assertEqual(r['elapsed_public_ticks'],2);self.assertFalse(r['corrective_seek'])
            else:
                with self.assertRaises(ValueError):c.step(n,1549,lambda:None,exact)
            self.assertEqual(n.commands,[['demo_step_tick 1']])
    def test_sparse_schedule_is_explicit_not_consecutive(self):
        c.schedule_steps(1547,1551,[1549,1551]);c.schedule_steps(1549,1549,[])
        for s,t,steps in [(1547,1550,[1548,1549,1550]),(1547,1551,[1549,1550]),(1549,1548,[])]:
            with self.assertRaises(ValueError):c.schedule_steps(s,t,steps)
    def fixture(self):
        h=32768+381;row={'pawn':{'valid':True,'handle':h,'entity':'0x20000','identity':'0x50000','rtti':{'name':'.?AVC_CSPlayerPawn@@'}},'controller':{'valid':True,'handle':32768+21,'entity':'0x30000','identity':'0x51000','rtti':{'name':'.?AVCCSPlayerController@@'}},'reciprocal_pawn_handles':{'m_hPawn':h,'m_hPlayerPawn':h},'name':'Actual Tone Bone','name_utf8_hex':b'Actual Tone Bone'.hex(),'spec_player_argument':'"Actual Tone Bone"','command_dispatched':False}
        data={'cs2_pid':1,'expected_process_start_utc_ticks':2,'owner_token':'owned'}
        r={'schema':'owned-reciprocal-controller-name-census.14188.v1','native_calls_or_writes':False,'two_pass_equal':True,'process':{'pid':1,'created_utc_ticks':2,'owner_token':'owned'},'sources':{str(selector.NAMES):selector.NAMES_SHA},'before':[row],'after':[row],'raw_clock_bracket':[{'client_tick':10,'client_time':1,'client_frame':x} for x in (1,2,3)]}
        observed={'desired_target_identity':row['pawn'],'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':3,'target':{'handle':h}}}}}
        return data,r,observed
    def test_actual_selector_one_exact_name_command_and_typed_pair(self):
        data,r,o=self.fixture();commands=[]
        nc=SimpleNamespace(command=lambda c,timeout:commands.append(c) or 'ack')
        with tempfile.TemporaryDirectory(dir=HERE.parents[2]/'.scratch') as td:
            write=lambda p,d:Path(p).write_text(json.dumps(d))
            result=selector.select(nc,1549,381,SimpleNamespace(data=data,assert_owned=lambda:None),Path(td),lambda:r,lambda _:copy.deepcopy(o),lambda n,t:{'demo_tick_reads':[t,t]},write)
            self.assertTrue(result['qualified']);self.assertEqual(commands,[['spec_player "Actual Tone Bone"','spec_mode 3']]);self.assertEqual(len(list(Path(td).glob('*.json'))),3)
    def test_wrong_mode_or_target_retains_raw_and_never_retries(self):
        for wrong in ('mode','serial'):
            data,r,o=self.fixture();commands=[]
            if wrong=='mode':o['observer_camera']['local_current_pawn']['observer']['mode_u8']=2
            else:o['observer_camera']['local_current_pawn']['observer']['target']['handle']+=32768
            with tempfile.TemporaryDirectory(dir=HERE.parents[2]/'.scratch') as td:
                nc=SimpleNamespace(command=lambda c,timeout:commands.append(c) or 'ack');write=lambda p,d:Path(p).write_text(json.dumps(d))
                with self.assertRaises(ValueError):selector.select(nc,1549,381,SimpleNamespace(data=data,assert_owned=lambda:None),Path(td),lambda:r,lambda _:copy.deepcopy(o),lambda n,t:{'demo_tick_reads':[t,t]},write)
                self.assertEqual(len(commands),1);final=json.loads(next(Path(td).glob('*381.json')).read_text());self.assertIn('failure',final);self.assertEqual(final['reply'],'ack')
    def test_bad_name_or_owner_before_any_dispatch(self):
        for wrong in ('owner','reciprocal','name'):
            data,r,o=self.fixture()
            if wrong=='owner':r['process']['pid']=2
            elif wrong=='reciprocal':r['after'][0]['reciprocal_pawn_handles']['m_hPawn']+=32768
            else:r['after'][0]['name']='X;quit'
            commands=[]
            with tempfile.TemporaryDirectory(dir=HERE.parents[2]/'.scratch') as td:
                with self.assertRaises(ValueError):selector.select(SimpleNamespace(command=lambda c,timeout:commands.append(c)),1549,381,SimpleNamespace(data=data,assert_owned=lambda:None),Path(td),lambda:r,lambda _:o,lambda n,t:{},lambda p,d:Path(p).write_text(json.dumps(d)))
            self.assertFalse(commands)
if __name__=='__main__':unittest.main(verbosity=2)
