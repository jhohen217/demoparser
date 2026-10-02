import importlib.util,sys,types,json,tempfile,copy,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('optional_flow',HERE/'run_corrected_combined_exact_pose_14188_v5b.py');m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
s=importlib.util.spec_from_file_location('flow_base',HERE/'test_noimage_flow_14188_v4.py');f=importlib.util.module_from_spec(s);s.loader.exec_module(f)
s=importlib.util.spec_from_file_location('stream_fixture',HERE/'test_audit_exact_pose_seam_14188_v1.py');g=importlib.util.module_from_spec(s);s.loader.exec_module(g)
s=importlib.util.spec_from_file_location('context_fixture',HERE/'test_context_pose_14188_v1.py');cx=importlib.util.module_from_spec(s);s.loader.exec_module(cx)
class Net:
    def __init__(self):self.tick=1547;self.commands=[]
    def connect(self):pass
    def close(self):pass
    def stable_tick(self,*a):return self.tick
    def command(self,c,timeout):
        self.commands.append(c)
        if c==['demo_step_tick 1']:self.tick+=1
        return 'CPU fixture'
class Tests(unittest.TestCase):
    def run_flow(self,loss=False,clockmove=False,finish_failure=False,context_failure=False):
        with tempfile.TemporaryDirectory(prefix='exactpose-flow-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            tmp=Path(tmp);out=tmp/'out';demo=tmp/'final.dem';demo.write_bytes(b'cpu fixture');pin=m.sha(demo);plan={'output':str(out),'candidate':str(demo),'candidate_sha256':pin,'pins':{},'binding_receipt':str(tmp/'binding.json'),'binding_receipt_sha256':'0'*64,'recipe_inputs':str(tmp/'recipes.json'),'context_groups':[{'target':298,'seek':144,'endpoint':145},{'target':143,'seek':1314,'endpoint':1315},{'target':298,'seek':1548,'endpoint':1549}],'source_expected':{str(t):{str(i):v for i,v in m.simple.expected_at(t).items()} for t in [144,145,1314,1315,1547,1548,1549,1550]}}
            pp=tmp/'plan.json';m.write(pp,plan);events=[];net=Net();data={'cs2_pid':1,'expected_process_start_utc_ticks':2,'owner_token':'cpu_fixture'};capture=0
            class Session:
                def __init__(self,*a):self.data=data
                def assert_owned(self):events.append('owned')
            def clock():return {'pointer':1234,'client_frame':100+capture,'client_time':float(net.tick)/64,'client_tick':net.tick+100000}
            def world():
                result,e=f.f.numeric_fixture();players=[]
                for actor in result['actor_summaries']:
                    i=actor['source_pawn'];want=plan['source_expected'].get(str(net.tick),plan['source_expected']['1548'])[str(i)];weapon=actor['summary']['active'];weapon['rtti']='.?AVC_'+want['weapon_class'][1:]+'@@';weapon['econ_identity']['subclass_id']=int(want['subclass_id'])
                    if i in (298,381) and want['weapon_class']=='CKnife':weapon['econ_identity']['item_definition_index']={298:516,381:519}[i]
                    address=hex(0x100000+i*4096);players.append({'pawn':{'index':i,'handle':32768+i,'entity':address},'presentation':{'scene':hex(0x2000000+i*4096),'scene_owner':address},'active_weapon':{'handle':actor['summary']['active']['identity']['handle']}})
                result.update(after={'player_pawns':players},raw_clock_bracket=[clock()],observer_camera={'local_current_pawn':{'observer':{'mode_u8':3}}},target={'HUD_match_measured':True},observer_target_is_census_target=True)
                return result
            hook=tmp/'private.jsonl';log=tmp/'private.log'
            def seek(n,t):n.tick=t;events.append(('seek',t));return {'readbacks':[t,t]}
            helper=types.SimpleNamespace(HOOK_OUTPUT=hook,HOOK_LOG=log,Session=Session,NetCon=lambda *a:net,seek_paused_tick=seek,base=types.SimpleNamespace(game_processes=lambda:[]))
            def run(argv,**kw):
                nonlocal capture
                events.append(argv)
                if '-Output' in argv:
                    path=Path(argv[argv.index('-Output')+1]);m.write(path,{'occupancy_and_known_baselines_clear':True});return types.SimpleNamespace(returncode=0,stdout='',stderr='')
                if '--output' in argv:
                    path=Path(argv[argv.index('--output')+1]);result=world()
                    if '--observer-only' in argv:
                        selected=int(argv[argv.index('--target-index')+1]);result=f.f.observation(3,32768+selected);result['desired_target_identity']['handle']=32768+selected
                    elif clockmove and path.stem=='after-1548':result['raw_clock_bracket'][0]['client_time']+=1
                    m.write(path,result);return types.SimpleNamespace(returncode=0,stdout='',stderr='')
                if 'launch' in argv:m.write(out/'session.json',data)
                if 'inject' in argv:log.write_bytes(b'CPU ready fixture')
                if 'snapshot' in argv:
                    capture+=1;h=int(argv[argv.index('--target-handle')+1]);index=h&0x7fff;actors=world()['after']['player_pawns'];pawn=next(x for x in actors if x['pawn']['index']==index);rows,_,_=g.fixture();a,r,b=rows;cl=clock()
                    for x in rows:x['capture_id']=capture
                    for x in [a,b]:x['target_full_handle']=f'0x{h:08x}';x['stop_after_server_tick']=cl['client_tick']
                    r.update(entity_handle=h,entity_handle_hex=f'0x{h:08x}',entity_index=index,entity_serial=h>>15,entity_ptr=pawn['pawn']['entity'],scene=pawn['presentation']['scene'],frame_id=cl['client_frame'],server_tick=cl['client_tick'],demo_time_f32_bits=f"0x{g.struct.unpack('<I',g.struct.pack('<f',cl['client_time']))[0]:08x}")
                    if loss:b['write_errors']=1
                    hook.write_bytes(g.encode(rows));return types.SimpleNamespace(returncode=0,stdout=json.dumps({'demo_tick':net.tick,'target_full_handle':h,'capture_id':capture}),stderr='')
                if 'finish' in argv:
                    data.update(cs2_pid=None,lookat_restored=True)
                    return types.SimpleNamespace(returncode=1 if finish_failure else 0,stdout='',stderr='fixture first finish failure' if finish_failure else '')
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            def traced(helper,session,before,endpoint,index,out,ordinary):
                p,s,b,a,ix=cx.fixture();actor=next(x for x in before['after']['player_pawns'] if x['pawn']['index']==index);h=actor['pawn']['handle'];cl0=before['raw_clock_bracket'][0];ordinary(endpoint);after=world();end=next(x for x in after['after']['player_pawns'] if x['pawn']['index']==index);cl1=after['raw_clock_bracket'][0]
                for row in p+s:row['capture_id']=1000+endpoint
                for row in [p[0],p[-1]]:row['target_full_handle']=f'0x{h:08x}';row['stop_after_server_tick']=cl1['client_tick']
                for n,row in enumerate(p[1:-1]):
                    actor_now=actor if n==0 else end;cl=cl0 if n==0 else cl1;wh=actor_now['active_weapon']['handle'];row.update(entity_handle=h,entity_handle_hex=f'0x{h:08x}',entity_index=index,entity_serial=h>>15,entity_ptr=actor['pawn']['entity'],scene=actor['presentation']['scene'],server_tick=cl['client_tick'],demo_time=cl['client_time'],demo_time_f32_bits=cx.m.clock_key(cl)[1],active_weapon={'status':'resolved','handle':wh,'handle_hex':f'0x{wh:08x}','class_name':'weapon_knife'});row['resident_ag2']['pawn']=actor['pawn']['entity']
                for row in s:row['target_handle']=f'0x{h:08x}'
                ev=s[1];ev.update(pawn=actor['pawn']['entity'],scene=actor['presentation']['scene']);ev['clock_before']={'frame':43,'server_tick':cl1['client_tick'],'time_bits':cx.m.clock_key(cl1)[1]};ev['clock_after']=dict(ev['clock_before'])
                if context_failure:ev['target_handle']='0x00000002'
                return {'record':{'capture_id':1000+endpoint},'pose_raw':cx.encode(p),'side_raw':cx.encode(s),'start_pose':cx.encode(p[:1]),'start_side':cx.encode(s[:1])}
            with patch.object(m.recipes,'admit',return_value=({}, {i:cx.fixture()[-1] for i in [143,298]}, {})),patch.object(m.context_step,'capture',side_effect=traced),patch.object(m,'prepare',return_value=plan),patch.object(m.pose,'load_helper',return_value=helper),patch.object(m.subprocess,'run',side_effect=run),patch.object(m.C,'WinDLL',return_value=f.Kernel()):
                failure=None
                try:m.execute(pp,m.sha(pp))
                except BaseException as ex:failure=ex
            requirepath=out/'pose-validation-receipt.json'
            if not requirepath.exists():raise AssertionError(repr(failure))
            result=json.loads(requirepath.read_text());return result,events,failure
    def test_actual30_target_calls_ordinary_only_model_pose_join_and_normal_finish(self):
        r,e,ex=self.run_flow();self.assertIsNone(ex);self.assertEqual(len(r['captures']),30);self.assertEqual(len(r['seam_measurements']),20);self.assertTrue(r['all10_three_ticks_exact_pose_join']);self.assertEqual(len(r['context_traces']),3);self.assertTrue(r['all3_context_streams_closed']);self.assertTrue(r['closed']);self.assertEqual(r['owned_exit_code'],0);self.assertTrue(r['post_host_clear'])
        calls=[x for x in e if type(x) is list and 'snapshot' in x];self.assertEqual(len(calls),30);self.assertTrue(all('--already-paused' in x and '--target-handle' in x for x in calls));self.assertEqual([x for x in e if type(x) is tuple],[('seek',1547),('seek',144),('seek',1314),('seek',1548)])
    def test_actual_loss_keeps_raw_snapshot_failure_and_normal_cleanup(self):
        r,e,ex=self.run_flow(loss=True);self.assertIsInstance(ex,ValueError);self.assertFalse(r.get('all10_three_ticks_exact_pose_join',False));self.assertTrue(r['closed']);self.assertIn('loss/invalid',r['failure']['message'])
    def test_actual_native_cursor_movement_rejects_whole_batch_after10(self):
        r,e,ex=self.run_flow(clockmove=True);self.assertIsInstance(ex,ValueError);self.assertEqual(len(r['captures']),10);self.assertIn('cursor changed',r['failure']['message']);self.assertTrue(r['closed'])
    def test_actual_first_finish_failure_preserves0exit_and_closedfalse(self):
        r,e,ex=self.run_flow(finish_failure=True);self.assertIsInstance(ex,ValueError);self.assertEqual(r['finish_first_returncode'],1);self.assertEqual(r['owned_exit_code'],0);self.assertFalse(r['closed']);self.assertIn('separate exact-absence finish',r['cleanup_failure']['message'])
    def test_context_identity_failure_after30_keeps_originalposes_and_normalclosure(self):
        r,e,ex=self.run_flow(context_failure=True);self.assertIsInstance(ex,ValueError);self.assertEqual(len(r['captures']),30);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertFalse(r.get('all3_context_streams_closed',False));self.assertIn('Import target identity',r['failure']['message'])
if __name__=='__main__':unittest.main(verbosity=2)
