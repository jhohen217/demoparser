import copy,importlib.util,json,struct,sys,tempfile,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
import audit_context_pose_14188_v2 as m
import capture_context_step_14188_v1 as step
spec=importlib.util.spec_from_file_location('pose_base_fixture',HERE/'test_audit_exact_pose_seam_14188_v1.py');f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
def fixture(events=True):
    r,p,c=f.fixture();a,x,b=r;h=p['pawn']['handle'];p['pawn']['index']=298;p['active_weapon']={'handle':40001}
    before={'after':{'player_pawns':[p]},'raw_clock_bracket':[dict(c,client_frame=10)]}
    after=copy.deepcopy(before);after['raw_clock_bracket'][0]['client_tick']+=1;after['raw_clock_bracket'][0]['client_time']+=1/64
    a.update(active_weapon_snapshot=True,resident_ag2_requested=True,resident_ag2_profile_supported=True,stop_after_server_tick=c['client_tick']+1)
    x.update(sample_id=1,demo_time=c['client_time'],active_weapon={'status':'resolved','handle':40001,'handle_hex':f'0x{40001:08x}','class_name':'weapon_knife'})
    raw=b'\x00'*32;top=b'\xaa';res={'status':'stable_resident_bracket','evaluated_recipe_proven':False,'pawn':p['pawn']['entity'],'body':'0x400000','controller':'0x500000','slot_count':1,'active_slot':0,'version':1,'header_u32':0,'dynamic_len':32,'topology_len':1,'dynamic_hex':raw.hex(),'topology_hex':top.hex()};x['resident_ag2']=res
    y=copy.deepcopy(x);y.update(sample_id=2,server_tick=after['raw_clock_bracket'][0]['client_tick'],demo_time=after['raw_clock_bracket'][0]['client_time'],frame_id=43,demo_time_f32_bits=m.clock_key(after['raw_clock_bracket'][0])[1])
    b.update(stop_after_server_tick=c['client_tick']+1,queued_samples=2,written_samples=2,target_samples_queued=2,resident_ag2_requested=True,resident_ag2_stable_samples=2,resident_ag2_unknown_samples=0,resident_ag2_complete=True,unresolved_entities=0)
    poses=[a,x,y,b]
    start={'kind':'capture_start','schema':'ag2.recipe_import_observation.v6','capture_id':1,'target_handle':f'0x{h:08x}','profile_client_sha256':m.CLIENT,'abi_receipt_sha256':m.ABI,'max_records_per_capture':64,'payload_cap_bytes_combined':4096}
    event={'schema':'ag2.recipe_import_observation.v6','capture_id':1,'scope_id':1,'target_handle':f'0x{h:08x}','pawn':p['pawn']['entity'],'scene':p['presentation']['scene'],'model':'0x300000','bone_count':2,'body':'0x400000','controller':'0x500000','consumer_return_observed':True,'consumer_return_al':1,'clock_before':{'frame':43,'server_tick':y['server_tick'],'time_bits':y['demo_time_f32_bits']},'clock_after':{'frame':43,'server_tick':y['server_tick'],'time_bits':y['demo_time_f32_bits']},'wrapper_calls':[],'parser_calls':[{'payload':{'dynamic_before_hex':raw[4:].hex(),'topology_before_hex':top.hex()},'dynamic_len_i32':28,'topology_len_i32':1,'matches_resident_active_input':True,'completion_return_observed':True,'semantic_acceptance':'unknown_after_parser_return'}],'resident_active_slot_before':0,'status':'parser_entry_and_return_observed_semantic_acceptance_unknown'}
    end={'kind':'capture_end','capture_id':1,'observer_stream_sealed':True,'observer_complete':True,'pose_capture_complete':True,'dropped_events':0,'budget_skipped_exact_target':0,'budget_records':int(events)}
    side=[start]+([event] if events else [])+[end];indexes={'candidate_source_graft':{(raw,top,0):[145]},'original_source':{(raw,top,0):[145]}}
    return poses,side,before,after,indexes
def encode(r):return (''.join(json.dumps(x)+'\n' for x in r)).encode()
def audit(args):
    p,s,b,a,ix=args;return m.audit(encode(p),encode(s),encode(p[:1]),encode(s[:1]),b,a,298,ix)
class AuditTests(unittest.TestCase):
    def test_current_schema_paired_stream_exactactive_and_forwarded_bytes(self):
        r=audit(fixture());self.assertTrue(r['samecallback_active_fullhandle_verified']);self.assertTrue(r['parser_forwarding_measured']);self.assertFalse(r['semantic_acceptance_proven']);self.assertEqual(r['semantic_acceptance'],'unknown');self.assertFalse(r['forwarded_payloads'][0]['matches']['candidate_source_graft']['header_compared'])
    def test_zero_consumer_calls_remains_measurement_not_successclaim(self):
        r=audit(fixture(False));self.assertEqual(r['import_events'],0);self.assertFalse(r['parser_forwarding_measured']);self.assertFalse(r['original_return_observed'])
    def test_exactbytes_ambiguity_retained_without_phase_fit(self):
        args=fixture();key=next(iter(args[-1]['candidate_source_graft']));args[-1]['candidate_source_graft'][key]=[144,145]
        r=audit(args);self.assertEqual(r['resident_observations'][0]['matches']['candidate_source_graft']['status'],'ambiguous')
    def test_wrongactive_samecallback_rejects(self):
        p,s,b,a,ix=fixture();p[1]['active_weapon']['handle']+=1
        with self.assertRaisesRegex(ValueError,'Same-callback'):audit((p,s,b,a,ix))
    def test_wrongphase_nativeclock_rejects(self):
        p,s,b,a,ix=fixture();s[1]['clock_before']['server_tick']+=10
        with self.assertRaisesRegex(ValueError,'clock outside'):audit((p,s,b,a,ix))
    def test_loss_or_profile_or_owner_or_flags_refuse(self):
        for mode in ('loss','profile','owner','flags','mixed','count','tail'):
            p,s,b,a,ix=fixture()
            if mode=='loss':s[-1]['budget_skipped_exact_target']=1
            if mode=='profile':s[0]['abi_receipt_sha256']='0'*64
            if mode=='owner':p[1]['entity_ptr']='0x900000'
            if mode=='flags':p[0]['bonehook_pose_writer']='on'
            if mode=='mixed':s[1]['capture_id']=2
            if mode=='count':s[-1]['budget_records']=0
            with self.subTest(mode=mode),self.assertRaises(ValueError):
                if mode=='tail':m.audit(encode(p)[:-1],encode(s),encode(p[:1]),encode(s[:1]),b,a,298,ix)
                else:audit((p,s,b,a,ix))
    def test_unknown_resident_is_explicit_not_fabricated_source_match(self):
        p,s,b,a,ix=fixture();p[1]['resident_ag2']={'status':'unknown','reason':'changed_during_pose_copy','evaluated_recipe_proven':False};p[-1].update(resident_ag2_stable_samples=1,resident_ag2_unknown_samples=1,resident_ag2_complete=False)
        r=audit((p,s,b,a,ix));self.assertEqual(r['resident_observations'][0]['matches'],{})
    def test_parser_wrong_length_or_claim_refused(self):
        for mode in ('length','claim','notmatched'):
            p,s,b,a,ix=fixture();call=s[1]['parser_calls'][0]
            if mode=='length':call['dynamic_len_i32']=32
            if mode=='claim':call['semantic_acceptance']='accepted'
            if mode=='notmatched':call['matches_resident_active_input']=False
            with self.subTest(mode=mode),self.assertRaises(ValueError):audit((p,s,b,a,ix))
class StepTests(unittest.TestCase):
    def run_step(self,bad=False,nostart=False,bodyfail=False):
        with tempfile.TemporaryDirectory(prefix='context-step-cpu-',dir=HERE.parents[2]/'.scratch') as tmp:
            tmp=Path(tmp);p,s,b,a,ix=fixture();events=[];po=tmp/'pose';so=tmp/'side';t=[0.0];state={'armed':False}
            def exact(tick,h):return f'mode off\nrecord_poses on\nrecord_stride tick\nrecord_pose_stop_after_server_tick {tick}\nrecord_pose_full_handle 0x{h:08x}\n'
            def config(session,text):
                events.append(('config',text))
                if 'record_poses on' in text:
                    state['armed']=True
                    if not nostart:
                        pp=copy.deepcopy(p[:2]);ss=copy.deepcopy(s[:1]);
                        if bad:ss[0]['target_handle']='0x00000002'
                        po.write_bytes(encode(pp));so.write_bytes(encode(ss))
                else:
                    state['armed']=False
                    if po.exists():po.write_bytes(encode(p));so.write_bytes(encode(s))
            def ordinary(endpoint):
                events.append(('step',endpoint));self.assertTrue((tmp/'context-298-145-pose-start.jsonl').exists());self.assertTrue((tmp/'context-298-145-import-start.jsonl').exists())
                if bodyfail:raise ValueError('original ordinary step mismatch')
                return {'readbacks':[endpoint,endpoint]}
            def sleep(v):t[0]+=v
            helper=types.SimpleNamespace(tick_config=exact,HOOK_OUTPUT=po,RECIPE_IMPORT_OUTPUT=so,SAFE_CONFIG='mode off\nrecord_poses off\nrecord_stride frame\n',write_config=config)
            session=types.SimpleNamespace(assert_owned=lambda:events.append(('owner',)))
            error=None;result=None
            try:result=step.capture(helper,session,b,145,298,tmp,ordinary,poll=sleep,monotonic=lambda:t[0])
            except Exception as ex:error=ex
            saved=list(tmp.glob('*attempt.jsonl'));return result,error,events,state,len(saved)
    def test_actual_function_paired_starts_before_one_step_then_safeoff_footer(self):
        r,e,ev,state,raw=self.run_step();self.assertIsNone(e);self.assertEqual([x for x in ev if x[0]=='step'],[('step',145)]);self.assertFalse(state['armed']);self.assertEqual(raw,2);self.assertEqual(r['record']['capture_id'],1)
    def test_wrong_marker_refuses_step_and_disarms_retainingraw(self):
        r,e,ev,state,raw=self.run_step(bad=True);self.assertIsInstance(e,ValueError);self.assertFalse(any(x[0]=='step' for x in ev));self.assertFalse(state['armed']);self.assertEqual(raw,2)
    def test_marker_timeout_never_dispatches_then_safeoff(self):
        r,e,ev,state,raw=self.run_step(nostart=True);self.assertIn('BEFORE',str(e));self.assertFalse(any(x[0]=='step' for x in ev));self.assertFalse(state['armed'])
    def test_actual_step_failure_not_retried_safeoff_keepsraw(self):
        r,e,ev,state,raw=self.run_step(bodyfail=True);self.assertIn('ordinary step mismatch',str(e));self.assertEqual(len([x for x in ev if x[0]=='step']),1);self.assertFalse(state['armed']);self.assertEqual(raw,2)
class OriginalAbsence(unittest.TestCase):
    def test_absent_original_cannot_fabricate_resident_or_forwarded_matches(self):
        args=fixture();args[-1]['original_source']=None;r=audit(args)
        for x in r['resident_observations']+r['forwarded_payloads']:
            self.assertEqual(x['matches']['original_source']['status'],'absent_original_AG2_namespace');self.assertEqual(x['matches']['original_source']['candidate_serialized_demo_ticks'],[]);self.assertEqual(x['matches']['candidate_source_graft']['status'],'unique')
        self.assertFalse(r['semantic_acceptance_proven'])
    def test_unmatched_candidate_is_not_replaced_by_absent_original(self):
        args=fixture();args[-1]['original_source']=None;args[-1]['candidate_source_graft']={};r=audit(args)
        self.assertEqual(r['resident_observations'][0]['matches']['candidate_source_graft']['status'],'unmatched')
if __name__=='__main__':unittest.main(verbosity=2)
