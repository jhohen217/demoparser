import copy,importlib.util,json,re,struct,sys,tempfile,types,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
def load(p,name):
    s=importlib.util.spec_from_file_location(name,HERE/p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
m=load('run_named_weapon_attachment_14188_v1.py','attachment_test_api');a=m.metric
fixture=load('test_audit_exact_pose_seam_14188_v1.py','attachment_stream_fixture')
kernel=load('test_noimage_flow_14188_v4.py','attachment_kernel_fixture')
I=[1,0,0,0,0,1,0,0,0,0,1,0]
class Tests(unittest.TestCase):
    def test_actual_current_model_digest_names_and_no_dummy_bone(self):
        manifest=a.models();phoenix=next(x for x in manifest if 'tm_phoenix' in x['model']);self.assertEqual(phoenix['names'][24],'wpn');self.assertNotIn('weapon_center',phoenix['names']);self.assertEqual(phoenix['attachments']['primary']['m_influenceNames'][0],'jiggle_primary')
        self.assertEqual(len(manifest),11);self.assertTrue(all(x['names'].count('weapon')==1 for x in manifest if '/weapons/' in '/'+x['model']))
    def test_named_attachment_strict_identity_duplicates_and_nonfinite(self):
        r={'pawn_full_handle':33066,'active_full_handle':33100,'attachments':{n:{'position':[1,2,3],'quaternion_wxyz':[1,0,0,0]} for n in a.NAMES}};token='a'*32;text='noise\nATTACHMENT_V1_'+token+' '+json.dumps(r)+'\n'
        self.assertEqual(a.parse_named_reply(text,token,33066,33100),r)
        for t in [text+text,text.replace('33066','33067'),text.replace('[1, 2, 3]','[NaN, 2, 3]')]:
            with self.assertRaises(ValueError):a.parse_named_reply(t,token,33066,33100)
    def test_affine_relative_math_and_nonfinite_singular_reject(self):
        anchor=I.copy();anchor[3]=10;anchor[7]=20;b=I.copy();b[3]=13;b[7]=24;r=a.relative(anchor,b);self.assertEqual([r[3],r[7],r[11]],[3,4,0]);self.assertEqual(a.delta(anchor,b)['translation_distance'],5)
        with self.assertRaises(ValueError):a.relative([0]*12,b)
        with self.assertRaises(ValueError):a.matrix([float('inf')]+I[1:])
    def test_no_arbitrary_index_or_callback_mutation_in_generated_script(self):
        s=a.script(298,33066,33100,'a'*32);self.assertIn('getAttachment(n)',s);self.assertNotIn('weapon_center',s);self.assertNotIn('mirv.exec',s);self.assertNotIn('onFrame',s)
        with self.assertRaises(ValueError):a.script(298,33067,33100,'a'*32)
    def test_actual_generated_JS_controller_reciprocal_unsigned_and_rejection(self):
        h=0x8cde012a;active=0xef8081f2;index=h&0x7fff;token='a'*32
        js=a.script(index,h,active,token)
        fixturejs='const e={isValid:()=>true,getPlayerPawnHandle:()=>{throw Error("wrong API on pawn")},getPlayerControllerHandle:()=>-1878982387,getActiveWeaponHandle:()=>'+str(active-2**32)+',getClassName:()=>"C_CSPlayerPawn",getAttachment:n=>({position:{x:1,y:2,z:3},angles:{w:1,x:0,y:0,z:0}})};const c={isValid:()=>true,getPlayerPawnHandle:()=>'+str(h-2**32)+'};const mirv={getEntityFromIndex:i=>i==='+str(index)+'?e:c,getHandleEntryIndex:h=>h&32767,message:s=>process.stdout.write(s)};'
        r=subprocess.run(['C:/Program Files/nodejs/node.exe','-e',fixturejs+js],capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr);parsed=a.parse_named_reply(r.stdout,token,h,active);self.assertEqual(parsed['active_full_handle'],active)
        r=subprocess.run(['C:/Program Files/nodejs/node.exe','-e',fixturejs.replace('getPlayerPawnHandle:()=>'+str(h-2**32),'getPlayerPawnHandle:()=>123')+js],capture_output=True,text=True);self.assertNotEqual(r.returncode,0);self.assertNotIn('ATTACHMENT_V1_',r.stdout)
    def test_additive_reader_keeps_historical_default_and_full_type_guard(self):
        source=(HERE/'read_owned_world_14188_v3.py').read_text();old=(HERE/'read_owned_world_14188_v2.py').read_text();self.assertEqual(m.sha(HERE/'read_owned_world_14188_v2.py'),'6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84');self.assertIn('observer_control_index=298',source);self.assertIn("p.add_argument('--observer-control-index',type=int,default=298)",source);self.assertIn("control['rtti']['name']=='.?AVC_CSPlayerPawn@@'",source)
        for marker in ['verified_client_entity_system','QueryFullProcessImageNameW','module_sha256','owned_process','compare_stable_identity_snapshots']:
            self.assertEqual(source.count(marker),old.count(marker))
    def test_model_bone_order_wrong_and_invalid_named_root_reject(self):
        md=next(x for x in a.models() if 'knife_push' in x['model']);p={'bone_count':len(md['names']),'bone_order_sha256':md['bone_order_sha256'],'valid_mask':[31],'transforms':[I.copy() for _ in md['names']]};self.assertEqual(a.named_bone(p,md['model'],'weapon',a.models()),I)
        p['bone_order_sha256']='ab'*32
        with self.assertRaises(ValueError):a.named_bone(p,md['model'],'weapon',a.models())
        p['bone_order_sha256']=md['bone_order_sha256'];p['valid_mask']=[30]
        with self.assertRaises(ValueError):a.named_bone(p,md['model'],'weapon',a.models())
    def test_control_comparison_sensitive_to_moved_inactive_root_without_nearest_rule(self):
        item={'model':'weapons/models/knife/knife_push/weapon_knife_push.vmdl','active':False,'full_handle':1,'econ_identity':{'item_definition_index':516,'subclass_id':4269888884},'relative_to_named_body_attachment':{n:I.copy() for n in a.NAMES}}
        control={'weapons':[copy.deepcopy(item)]};candidate={'weapons':[copy.deepcopy(item)]};candidate['weapons'][0]['relative_to_named_body_attachment']['knife'][3]=32
        r=a.compare_control(control,candidate)[0];self.assertTrue(r['qualified_control']);self.assertEqual(r['relative_matrix_deltas_per_control'][0]['knife']['translation_distance'],32);self.assertFalse(r['acceptance'])
        candidate['weapons'][0]['econ_identity']['item_definition_index']=519;self.assertFalse(a.compare_control(control,candidate)[0]['qualified_control'])
    def test_schedule_requires_explicit_mapping_and_no_tick_shift(self):
        with tempfile.TemporaryDirectory(dir=m.simple.SCRATCH) as td:
            p=Path(td)/'mapping.json';p.write_text('{"cpu_fixture":true}');r={'schema':'named-weapon-attachment-schedule.14188.v1','observer_control_index':421,'mapping_proof':{'path':str(p),'sha256':m.sha(p)},'samples':[{'label':'wpn','seek':1547,'steps':[1548,1549],'tick':1549,'target_index':421,'pawn_model':'fixture','active_rtti':'.?AVC_Knife@@','item_definition_index':516,'subclass_id':4269888884}]};self.assertEqual(m.validate_schedule(r),r['samples'])
            r['samples'][0]['steps']=[1549]
            with self.assertRaisesRegex(ValueError,'ordinary1'):m.validate_schedule(r)
            r['samples'][0]['steps']=[1548,1549];r['mapping_proof']['sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'proof changed'):m.validate_schedule(r)
    def test_closure_verbatim_frozen_source_and_no_forcekill(self):
        parent=Path(m.parent.__file__).read_text();current=Path(m.__file__).read_text();start="        if attempted and (out/'session.json').exists():";end='    if failure:raise failure';old=parent[parent.index(start):parent.index(end,parent.index(start))].replace("pose-validation-receipt.json","attachment-validation-receipt.json");new=current[current.index(start):current.index(end,current.index(start))];self.assertEqual(old,new)
        self.assertNotIn('TerminateProcess',current);self.assertNotIn('taskkill',current)
    def run_flow(self,move=False,missing_api=False,loss=False,finish_fail=False):
        with tempfile.TemporaryDirectory(prefix='attachment-cpu-',dir=m.simple.SCRATCH) as td:
            td=Path(td);out=td/'out';demo=td/'x.dem';demo.write_bytes(b'CPU only');md=a.models();body=next(x for x in md if 'tm_phoenix' in x['model']);wp=next(x for x in md if 'knife_push' in x['model']);count=0;tick=1549;events=[];data={'cs2_pid':1,'expected_process_start_utc_ticks':2,'owner_token':'cpu_fixture'}
            sample={'label':'direct1549','seek':1549,'steps':[],'tick':1549,'target_index':298,'pawn_model':body['model'],'active_rtti':'.?AVC_Knife@@','item_definition_index':516,'subclass_id':4269888884};plan={'output':str(out),'candidate':str(demo),'candidate_sha256':m.sha(demo),'schedule':str(td/'schedule.json'),'kind':'genuine','proof':str(td/'proof.json'),'proof_sha256':'0'*64,'pins':{},'samples':[sample],'observer_control_index':298};pp=td/'plan.json';m.write(pp,plan)
            pawn={'index':298,'handle':33066,'entity':'0x100000','rtti':{'name':'.?AVC_CSPlayerPawn@@'}};presentation={'scene':'0x200000','scene_owner':'0x100000','scene_model_name':body['model'],'mesh_group_mask':1};wi={'index':332,'handle':33100,'entity':'0x300000','rtti':{'name':'.?AVC_Knife@@'}};w={'identity':wi,'presentation':{'scene':'0x400000','scene_owner':'0x300000','scene_model_name':wp['model'],'owner':{'handle':33066}},'econ_identity':{'item_definition_index':516,'subclass_id':4269888884}};actor={'pawn':pawn,'presentation':presentation}
            def clock():return {'pointer':1234,'client_frame':count+1,'client_tick':100000+tick,'client_time':tick/64}
            def world():return {'comparison':{'verified':True},'target':{'pawn_full_handle':33066,'active':w,'inactive_same_owner':[],'HUD_match_measured':True},'after':{'player_pawns':[actor]},'raw_clock_bracket':[clock()],'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':3,'target':{'status':'qualified_full_handle','handle':33066,'identity':{'handle':33066}}}}},'observer_target_is_census_target':True,'render_object_observations':[],'raw_components':[],'desired_target_identity':pawn}
            class Net:
                def connect(self):pass
                def close(self):events.append('netclose')
                def stable_tick(self,*args):return tick
                def command(self,c,timeout=5):
                    events.append(c)
                    if c[0].startswith('mirv_script_load'):
                        code=Path(c[0].split('"')[1]).read_text();token=re.search('ATTACHMENT_V1_([a-f0-9]+)',code)[1];r={'pawn_full_handle':33066,'active_full_handle':33100,'attachments':{n:{'position':[0,0,0],'quaternion_wxyz':[1,0,0,0]} for n in a.NAMES}}
                        if missing_api:r['attachments']['weapon']=None
                        return 'ATTACHMENT_V1_'+token+' '+json.dumps(r)+'\n'
                    return 'CPU'
            net=Net()
            class Session:
                def __init__(self,*args):self.data=data
                def assert_owned(self):events.append('owned')
            hook=td/'hook.jsonl';log=td/'hook.log';helper=types.SimpleNamespace(Session=Session,NetCon=lambda *args:net,seek_paused_tick=lambda n,t:events.append(('seek',t)),HOOK_OUTPUT=hook,HOOK_LOG=log,RECIPE_IMPORT_OUTPUT=td/'import.jsonl',base=types.SimpleNamespace(game_processes=lambda:[]))
            def run(argv,**kwargs):
                nonlocal count
                events.append(argv);stdout='';rc=0
                if '-Output' in argv:m.write(Path(argv[argv.index('-Output')+1]),{'occupancy_and_known_baselines_clear':True})
                elif '--output' in argv:
                    dest=Path(argv[argv.index('--output')+1]);r=world()
                    if move and dest.stem.endswith('r0-after'):r['raw_clock_bracket'][0]['client_tick']+=1
                    m.write(dest,r)
                elif 'launch' in argv:m.write(out/'session.json',data)
                elif 'inject' in argv:log.write_text('CPU')
                elif 'snapshot' in argv:
                    count+=1;h=int(argv[argv.index('--target-handle')+1]);rows,_,_=fixture.fixture();start,p,end=rows;model=body if h==33066 else wp;identity=pawn if h==33066 else wi;pres=presentation if h==33066 else w['presentation'];cl=clock()
                    for r in rows:r['capture_id']=count
                    for r in [start,end]:r['target_full_handle']=f'0x{h:08x}';r['stop_after_server_tick']=cl['client_tick']
                    p.update(entity_handle=h,entity_handle_hex=f'0x{h:08x}',entity_index=h&0x7fff,entity_serial=h>>15,entity_ptr=identity['entity'],scene=pres['scene'],server_tick=cl['client_tick'],demo_time_f32_bits=f"0x{struct.unpack('<I',struct.pack('<f',cl['client_time']))[0]:08x}",frame_id=count,bone_count=len(model['names']),output_count=len(model['names']),transforms=[I.copy() for _ in model['names']],valid_mask=[0xffffffff]*((len(model['names'])+31)//32),bone_order_sha256=model['bone_order_sha256'])
                    if loss:end['write_errors']=1
                    hook.write_bytes(fixture.encode(rows));stdout=json.dumps({'demo_tick':tick,'target_full_handle':h,'capture_id':count})
                elif 'finish' in argv:data.update(cs2_pid=None,lookat_restored=True);rc=1 if finish_fail else 0
                return types.SimpleNamespace(returncode=rc,stdout=stdout,stderr='')
            with patch.object(m,'prepare',return_value=plan),patch.object(m.pose,'load_helper',return_value=helper),patch.object(m.subprocess,'run',side_effect=run),patch.object(m.C,'WinDLL',return_value=kernel.Kernel()):
                error=None
                try:m.execute(pp,m.sha(pp))
                except BaseException as ex:error=ex
            r=json.loads((out/'attachment-validation-receipt.json').read_text());return r,events,error
    def test_actual_flow_two_repeats_named_api_exactweapon_and_normalclosure(self):
        r,e,ex=self.run_flow();self.assertIsNone(ex,repr(ex));self.assertEqual(len(r['measurements']),2);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(r['owned_exit_code'],0);self.assertEqual(len([x for x in e if type(x) is list and 'snapshot' in x]),6);self.assertFalse(r['measurements'][0]['physical_attachment_acceptance'])
    def test_actual_flow_held_cursor_failure_retained_and_closes(self):
        r,e,ex=self.run_flow(move=True);self.assertIsInstance(ex,ValueError);self.assertIn('cursor changed',r['failure']['message']);self.assertTrue(r['closed'])
    def test_actual_api_null_refuses_not_dummyfallback(self):
        r,e,ex=self.run_flow(missing_api=True);self.assertIsInstance(ex,ValueError);self.assertIn('unavailable',r['failure']['message']);self.assertTrue(r['closed'])
    def test_actual_callback_loss_refuses_and_closes(self):
        r,e,ex=self.run_flow(loss=True);self.assertIsInstance(ex,ValueError);self.assertIn('loss/invalid',r['failure']['message']);self.assertTrue(r['closed'])
    def test_actual_first_finish_failure_preserves_exit_and_closedfalse(self):
        r,e,ex=self.run_flow(finish_fail=True);self.assertIsInstance(ex,ValueError);self.assertEqual(r['owned_exit_code'],0);self.assertFalse(r['closed']);self.assertIn('separate exact-absence',r['cleanup_failure']['message'])
if __name__=='__main__':unittest.main(verbosity=2)
