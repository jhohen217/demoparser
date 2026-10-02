"""Execute actual Attachment9; only external process/socket/memory effects stubbed."""
import types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
p=HERE/'test_named_weapon_attachment_14188_v1.py';s=p.read_text().replace('run_named_weapon_attachment_14188_v1.py','run_named_weapon_attachment_14188_v9.py')
s=s.replace("tick=1549;events=[];data=","tick=0;events=[];data=")
s=s.replace("'owner_token':'cpu_fixture'","'owner_token':'cpu_fixture','demo_path':str(demo),'demo_sha256_pin':m.sha(demo),'paused_after_load_demo_tick':0")
s=s.replace("'pins':{},'samples'","'pins':{},'backward_anchor_tick':7750,'samples'")
s=s.replace("'kind':'genuine'","'kind':'diagnostic'")
s=s.replace("'subclass_id':4269888884};plan=","'subclass_id':4269888884,'geometry_key':'push','weapon_model':wp['model']};plan=")
s=s.replace("'raw_components':[],'desired_target_identity'","'raw_components':[],'holster_cache_observations':[],'desired_target_identity'")
s=s.replace("'entity':'0x100000','rtti'","'entity':'0x100000','identity':'0x50000','valid':True,'rtti'")
s=s.replace("return 'CPU'","return (\"Marked tick \"+str(tick)+\" in '\"+str(demo)+\"'\") if c==['demo_marktick'] else 'CPU'")
s=s.replace("net=Net()","""net=Net()
            def seek(n,t):
                nonlocal tick
                tick=t;events.append(('seek',t));return {'readbacks':[t,t]}""")
s=s.replace("seek_paused_tick=lambda n,t:events.append(('seek',t))","seek_paused_tick=seek")
s=s.replace("m.write(dest,r)","""if '--indices' in argv:
                        row={'pawn':pawn,'controller':{'valid':True,'handle':32769,'rtti':{'name':'.?AVCCSPlayerController@@'}},'reciprocal_pawn_handles':{'m_hPawn':pawn['handle'],'m_hPlayerPawn':pawn['handle']},'name':'Actual Tone Bone','name_utf8_hex':b'Actual Tone Bone'.hex(),'spec_player_argument':'"Actual Tone Bone"','command_dispatched':False}
                        r={'schema':'owned-reciprocal-controller-name-census.14188.v1','native_calls_or_writes':False,'two_pass_equal':True,'process':{'pid':1,'created_utc_ticks':2,'owner_token':'cpu_fixture'},'sources':{str(m.parent.named_selector.NAMES):m.parent.named_selector.NAMES_SHA},'before':[row],'after':[row],'raw_clock_bracket':[clock()]*3}
                    m.write(dest,r)""")
s=s.replace("patch.object(m,'prepare',return_value=plan)","patch.object(m.simple,'record_console_commands',side_effect=lambda *a:None),patch.object(m,'prepare',return_value=plan)")
fixture=types.ModuleType('actual_attachment9_external_fixture');fixture.__file__=str(p);exec(compile(s,str(p),'exec'),fixture.__dict__)
class Tests(unittest.TestCase):
    def test_actual_flow_two_repeats_named_api_exactweapon_and_normalclosure(self):
        r,e,ex=fixture.Tests().run_flow();self.assertIsNone(ex,repr(ex));self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(len(r['measurements']),2);self.assertEqual([x for x in e if type(x) is tuple],[('seek',7750),('seek',1549)]);self.assertEqual(r['selectors'][0]['commands'],['spec_player "Actual Tone Bone"','spec_mode 3']);self.assertIn('holster_cache_observations',r['measurements'][0]);self.assertFalse(r['acceptance']);self.assertNotIn('local_binding_calibration',r)
    def test_actual_flow_held_cursor_failure_retained_and_closes(self):fixture.Tests().test_actual_flow_held_cursor_failure_retained_and_closes()
    def test_actual_api_null_refuses_not_dummyfallback(self):fixture.Tests().test_actual_api_null_refuses_not_dummyfallback()
    def test_actual_callback_loss_refuses_and_closes(self):fixture.Tests().test_actual_callback_loss_refuses_and_closes()
    def test_actual_first_finish_failure_preserves_exit_and_closedfalse(self):fixture.Tests().test_actual_first_finish_failure_preserves_exit_and_closedfalse()
if __name__=='__main__':unittest.main(verbosity=2)
