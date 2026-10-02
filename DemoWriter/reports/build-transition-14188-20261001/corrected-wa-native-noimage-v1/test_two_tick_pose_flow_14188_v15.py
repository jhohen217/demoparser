"""Actual Pose15 execute with external process/socket/readback effects mocked."""
import types,unittest,json
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
p=HERE/'test_exact_pose_flow_14188_v2.py';s=p.read_text()
s=s.replace('run_corrected_combined_exact_pose_14188_v2.py','run_corrected_combined_exact_pose_14188_v15.py')
s=s.replace('self.tick=1547;self.commands=[]','self.tick=0;self.commands=[]').replace('self.tick+=1','self.tick+=2')
s=s.replace("return 'CPU fixture'",'''return ("Marked tick "+str(self.tick)+" in '"+str(self.demo)+"'") if c==['demo_marktick'] else 'CPU fixture' ''')
s=s.replace('net=Net();data=',"net=Net();net.demo=demo;data=")
s=s.replace("'owner_token':'cpu_fixture'","'owner_token':'cpu_fixture','demo_path':str(demo),'demo_sha256_pin':pin,'paused_after_load_demo_tick':0")
s=s.replace("for t in [1548,1549,1550]","for t in [1547,1549,1551]").replace("plan['source_expected']['1548']","plan['source_expected']['1547']")
s=s.replace("'source_expected':{str(t):","'backward_anchor_tick':7750,'diagnostic_admission':{'acceptance':False,'full_noimage_validation_passed':False},'recipe_inputs':str(tmp/'unused-recipe-contract.json'),'source_expected':{str(t):")
s=s.replace("HOOK_LOG=log,Session=Session","HOOK_LOG=log,RECIPE_IMPORT_OUTPUT=tmp/'unused-import.jsonl',Session=Session")
s=s.replace("elif clockmove and path.stem=='after-1548'","elif clockmove and path.stem=='after-1549'")
s=s.replace("m.write(path,result);return types.SimpleNamespace(returncode=0,stdout='',stderr='')", """if '--observer-only' in argv:
                        pawn=world()['after']['player_pawns'][6]['pawn'];pawn.update(identity='0x50000',rtti={'name':'.?AVC_CSPlayerPawn@@'})
                        result={'desired_target_identity':pawn,'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':3,'target':{'handle':pawn['handle']}}}}}
                    if '--indices' in argv:
                        pawn=world()['after']['player_pawns'][6]['pawn'];pawn.update(identity='0x50000',valid=True,rtti={'name':'.?AVC_CSPlayerPawn@@'})
                        row={'pawn':pawn,'controller':{'valid':True,'handle':32769,'rtti':{'name':'.?AVCCSPlayerController@@'}},'reciprocal_pawn_handles':{'m_hPawn':pawn['handle'],'m_hPlayerPawn':pawn['handle']},'name':'Actual Tone Bone','name_utf8_hex':b'Actual Tone Bone'.hex(),'spec_player_argument':'"Actual Tone Bone"','command_dispatched':False}
                        result={'schema':'owned-reciprocal-controller-name-census.14188.v1','native_calls_or_writes':False,'two_pass_equal':True,'process':{'pid':1,'created_utc_ticks':2,'owner_token':'cpu_fixture'},'sources':{str(m.named_selector.NAMES):m.named_selector.NAMES_SHA},'before':[row],'after':[row],'raw_clock_bracket':[clock()]*3}
                    m.write(path,result);return types.SimpleNamespace(returncode=0,stdout='',stderr='')""")
s=s.replace("patch.object(m,'prepare',return_value=plan)","patch.object(m.simple,'record_console_commands',side_effect=lambda *a:None),patch.object(m,'prepare',return_value=plan)")
# Base fixture assertions remain in this inert module; only focused updated
# tests below are registered. The production execute function itself is real.
f=types.ModuleType('actual_pose15_external_fixture');f.__file__=str(p);exec(compile(s,str(p),'exec'),f.__dict__)
class Tests(f.Tests):
    def test_actual30_target_calls_ordinary_only_model_pose_join_and_normal_finish(self):
        r,e,ex=self.run_flow();self.assertIsNone(ex);self.assertEqual(sorted({x['demo_tick'] for x in r['captures']}),[1547,1549,1551]);self.assertEqual(len(r['captures']),30);self.assertEqual(len(r['seam_measurements']),20);self.assertEqual(len(r['ordinary_steps']),2);self.assertTrue(all(x['elapsed_public_ticks']==2 for x in r['ordinary_steps']));self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(r['owned_exit_code'],0);self.assertFalse(r['context_streams_measured']);self.assertFalse(r['full_noimage_validation_passed'])
        self.assertEqual([x for x in e if type(x) is tuple],[('seek',7750),('seek',1547)]);self.assertEqual(r['selector']['commands'],['spec_player "Actual Tone Bone"','spec_mode 3'])
    def test_actual_native_cursor_movement_rejects_whole_batch_after10(self):
        r,e,ex=self.run_flow(clockmove=True);self.assertIsInstance(ex,ValueError);self.assertEqual(len(r['captures']),20);self.assertIn('cursor changed',r['failure']['message']);self.assertTrue(r['closed'])
if __name__=='__main__':unittest.main(verbosity=2)
