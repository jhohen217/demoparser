"""Additive V6 source-wire14: original30 exact poses plus3 passive pre-step context traces.
No current recorder ABI, recipe bytes, or source clock is modified.

Prepare-only default. Requires successful closed binding validator evidence for
same final candidate. Original 842C producer/signatures/ABI remain unchanged.
"""
import argparse,ctypes as C,hashlib,json,subprocess,sys,time,traceback,os
from ctypes import wintypes as W
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))

def load(p,name):
    import importlib.util
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
simple=load(HERE/'run_corrected_combined_noimage_14188_v14.py','binding_v14_api')
pose=load(HERE/'owned_passive_pose_helper_14188_v2.py','new_candidate_passive_api')
audit=load(HERE/'audit_exact_pose_seam_14188_v1.py','exact_pose_audit_api')
context=load(HERE/'owned_context_pose_helper_14188_v1.py','context_pose_flag_api')
context_audit=load(HERE/'audit_context_pose_14188_v2.py','context_pose_audit_api')
context_step=load(HERE/'capture_context_step_14188_v1.py','context_pose_step_api')
recipes=load(HERE/'context_recipe_inputs_14188_v4.py','context_recipe_inputs_api')
require=simple.require;sha=simple.sha;write=simple.write
OWNED=Path(pose.__file__);READER=simple.READER;PORT=31402

def admit_query_worker(binding,r):
    require(r['pins'].get(str(simple.FAST_GUARD))==simple.FAST_GUARD_SHA and r['pins'].get(str(simple.WORKER_EXE))==sha(simple.WORKER_EXE),'Binding exact query backend inputs absent')
    files=[Path(binding).parent/'ownership-query-worker-installed.json',Path(binding).parent/'ownership-query-worker-exit.json']
    require(all(p.is_file() for p in files),'Binding worker installation/exit evidence absent')
    installed,closed=[json.loads(p.read_text()) for p in files]
    require(installed.get('adapter')=='fast-owned-session-guard.14188.v3' and installed.get('outer_natural_exit_wrapper_preserved') is True and installed.get('inner_original_guard_preserved') is True and installed.get('original_guard_globals_resolved_from')=='Session.assert_owned._v4_original_assert.__globals__' and installed.get('session_assert_owned_body_replaced') is False and installed.get('one_fixed_cim_query_only') is True and installed.get('owner_checks_weakened') is False,'Binding original owner checks replaced or weakened')
    require(installed.get('powershell5_worker_path')==str(simple.WORKER_EXE.resolve()) and installed.get('worker_executable_sha256')==sha(simple.WORKER_EXE) and installed.get('adapter_sha256')==simple.FAST_GUARD_SHA,'Binding worker source/executable differs')
    pid=installed.get('powershell_worker_pid');require(type(pid) is int and pid>0 and type(closed.get('pid')) is int and closed['pid']==pid,'Binding worker exit identity differs')
    require(closed.get('backend_identity_verified') is True and closed.get('inherited_queries_restored') is True and closed.get('session_guard_method_unchanged') is True,'Binding owner-query restoration failed')
    require('socket_close_error' in closed and type(closed.get('exit_code')) is int and closed['exit_code']==0 and closed.get('normal_stdin_eof') is True and closed.get('socket_close_error') is None and not any(k.endswith('_error') and v is not None for k,v in closed.items()),'Binding query worker did not retire normally')
    return {str(p):sha(p) for p in files}


def admit_binding(path,pin,candidate,candidate_sha):
    require(sha(Path(simple.__file__))=='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841','Frozen NoimageV14 source changed')
    require(sha(path)==pin.upper(),'Binding receipt SHA differs');r=json.loads(Path(path).read_text())
    require(r.get('schema')=='corrected-combined-noimage-run.14188.v14','Binding receipt is not the explicit V14 contract')
    require('failure' not in r and 'cleanup_failure' not in r and 'post_host_failure' not in r,'Binding contains retained execution or closure failure')
    require(r.get('pins',{}).get(str(Path(simple.__file__)))==sha(Path(simple.__file__)),'Binding V14 source pin differs')
    for file,pinned in r['pins'].items():require(sha(file)==pinned,'Binding declared input changed: '+file)
    admit_query_worker(path,r)
    first=r.get('first_load_resume',{})
    require(first.get('first_load_resume') is True and first.get('resume_dispatches')==1 and first.get('playdemo_dispatches')==0 and first.get('fresh_resume_marker_count')==1,'Binding lacks exact first-owned-load resume proof')
    step=first.get('startup_bounded_step',{})
    require(first.get('startup_bounded_step_applied') is True and type(step.get('commands')) is list and len(step['commands'])==2 and step['commands'][0]=='demo_step_tick 1' and type(step.get('fresh_marker')) is str and step['fresh_marker'].startswith('NOIMAGE_STARTUP_STEP_') and len(step['fresh_marker'])==45 and all(x in '0123456789abcdef' for x in step['fresh_marker'][-24:]) and step['commands'][1]=='echo '+step['fresh_marker'] and type(step.get('bounded_step_dispatches')) is int and step['bounded_step_dispatches']==1 and type(step.get('playdemo_dispatches')) is int and step['playdemo_dispatches']==0 and type(step.get('fresh_marker_count')) is int and step['fresh_marker_count']==1,'Binding startup bounded step absent/repeated or wrong marker')
    require(type(step.get('initial_reply')) is str and type(step.get('drain_reply')) is str and (step['initial_reply']+step['drain_reply']).count(step['fresh_marker'])==1,'Binding bounded-step raw acknowledgement absent or duplicated')
    t=first.get('actual_initial_tick');require(type(t) is int and 0<=t<=600 and first.get('helper_claimed_paused_tick')==0 and first.get('startup_settle_seconds')==20 and first.get('startup_stable_reads')==3,'Binding startup admission differs')
    require(first.get('stable_initial_cursor',{}).get('demo_tick_reads')==[t,t] and first.get('stable_cursor_after_fresh_ack',{}).get('demo_tick_reads')==[t,t],'Binding fresh startup cursor brackets differ')
    require(r.get('closed') is True and r.get('post_host_clear') is True,'Binding run has no normal closed/full host-clear proof')
    require(r.get('owned_exit_code')==0 and r.get('full_playback',{}).get('pass') is True,'Binding full endpoint or owned normal exit failed')
    require(r.get('pins',{}).get(str(candidate))==candidate_sha.upper(),'Binding receipt belongs to another candidate')
    require([x.get('tick') for x in r.get('snapshots',[])]==[145,146,1315,1316,1317,1549,1548,1549,1550] and all(x.get('checks',{}).get('pass') is True for x in r['snapshots']),'Binding nine diagnostic snapshots failed/incomplete')
    require([x.get('readbacks') for x in r.get('checkpoints',[])]==[[t,t] for t in [600,2000,5200,3900,7750]],'Binding five checkpoint seeks failed')
    require([x.get('tick') for x in r.get('extra_wf2_snapshots',[])]==simple.WF2_TICKS and all(x.get('checks',{}).get('pass') is True for x in r['extra_wf2_snapshots']),'Binding WF2 six snapshots failed/incomplete')
    require([x.get('tick') for x in r.get('extra_he_snapshots',[])]==simple.HE_TICKS and all(x.get('target')==326 and x.get('checks',{}).get('pass') is True for x in r['extra_he_snapshots']),'Binding eight selected326 HE snapshots failed/incomplete')
    knife=r.get('selected_knife_snapshot',{});require(knife.get('tick')==1549 and knife.get('target')==381 and knife.get('checks',{}).get('pass') is True,'Binding selected Ursus snapshot failed')
    verdict=simple.presentation_verdict(r);require(verdict==r.get('presentation_verdict') and verdict['pass'] is True,'Binding presentation verdict failed or changed')
    for row in [*r['snapshots'],*r['extra_wf2_snapshots'],knife,*r['extra_he_snapshots']]:
        raw=Path(row['path']);require(sha(raw)==row['sha256'],'Binding snapshot raw input changed')
        observed=json.loads(raw.read_text());expected=simple.expected_at(row['tick'])
        checks=simple.numeric_checks(observed,expected);checks['presentation_prerequisites']=simple.load(simple.AUDITOR,'pose_binding_reaudit').audit(observed)
        require(checks==row['checks'],'Binding raw snapshot no longer reproduces its checks')
        require(observed['target']['pawn_full_handle']&0x7fff==row['target'] and observed['observer_target_is_census_target'] is True and observed['observer_camera']['local_current_pawn']['observer'].get('mode_u8')==3,'Binding selected target differs')
    return r

def prepare(out,candidate,pin,binding,binding_sha,recipe_inputs):
    parent_v6=HERE/'run_corrected_combined_exact_pose_14188_v6.py';require(sha(parent_v6)=='7A4D84B7F47A6AAD7DF1957AA42E51DE628DBD05E705A6636385FFA9D9ACAE6A','Frozen PoseV6 source changed')
    p=simple.prepare(out,candidate,pin);candidate=Path(candidate);admit_binding(binding,binding_sha,candidate,pin)
    pose.verify_static();context.verify_static();rp,_,recipe_pins=recipes.admit(recipe_inputs,candidate,pin);helper=pose.load_helper(candidate,pin);helper.read_profile_source();helper.verify_recipe_import_candidate()
    p.update(schema='corrected-combined-context-pose-plan.14188.v14',recipe_inputs=str(recipe_inputs),recipe_inputs_sha256=sha(recipe_inputs),context_groups=[{'target':298,'seek':144,'endpoint':145},{'target':143,'seek':1314,'endpoint':1315},{'target':298,'seek':1548,'endpoint':1549}],context_flags=list(context.FLAGS),total_context_steps=3,binding_receipt=str(binding),binding_receipt_sha256=binding_sha.upper(),groups=[{'seek':1547,'steps':[1548,1549,1550],'target':298}],snapshots_per_tick=10,total_target_snapshots=30,images_requested=False,routine_timeout_seconds=1020,stage_order=['fresh_owned_launch','typed_chase_admission','unmodified_passive_injection','ordinary1548_1549_1550_each10target_captures','three_selected_prestep_forwarded_recipe_traces','normal_owned_exit_and_restoration','full_host_clear'],acceptance=False)
    old_recipe=Path(recipes.previous.old.__file__);require(sha(old_recipe)=='A87B977E54AAF8B154E4EA1378E8916F5094FB1BD21DE6E950407E7047B70B02','Frozen recipe v1 import changed');p['pins'][str(old_recipe)]=sha(old_recipe)
    previous_recipe=Path(recipes.previous.__file__);require(sha(previous_recipe)=='8704FA0CCE674772B0E3D72CD3BB22BA2DF50A811BAB69046ECB4CA27C381EB3','Frozen recipe v2 import changed');p['pins'][str(previous_recipe)]=sha(previous_recipe);p['pins'][str(Path(recipes.wire.__file__))]=sha(Path(recipes.wire.__file__))
    parent_v5b=HERE/'run_corrected_combined_exact_pose_14188_v5b.py';require(sha(parent_v5b)=='5B0223DB2E8DF48A6881F4FDCD893CE1E7785F4F634764DE3DD6C4EF7B1E2EE1','Preserved PoseV5b source changed');p['pins'][str(parent_v5b)]=sha(parent_v5b)
    parent_v5=HERE/'run_corrected_combined_exact_pose_14188_v5.py';require(sha(parent_v5)=='F20FEC87CD190E9A6A3954DDFDFD67BCA38FD060BA3F3D2DD4373116D7A46904','Preserved PoseV5 source changed');p['pins'][str(parent_v5)]=sha(parent_v5)
    parent=HERE/'run_corrected_combined_exact_pose_14188_v4.py';require(sha(parent)=='A4C447107E8E9F74A064406261CAE18333163C9EE48E65917A1E23B493BA3672','Preserved PoseV4 lineage changed');p['pins'][str(parent)]=sha(parent)
    for f in [Path(__file__),OWNED,Path(audit.__file__),pose.INPUTS,Path(binding),Path(context.__file__),Path(context_step.__file__),Path(context_audit.__file__),Path(recipes.__file__),Path(context_audit.matcher.__file__)]:p['pins'][str(f)]=sha(f)
    p['pins'][str(parent_v6)]=sha(parent_v6)
    parent_v12=HERE/'run_corrected_combined_exact_pose_14188_v12.py';require(sha(parent_v12)=='DA5ED9C83B194D7C8D84920D32DE73E4D6B97EA39A3F9B0519074D93D8EDD3C9','Frozen PoseV12 changed');p['pins'][str(parent_v12)]=sha(parent_v12)
    p['pins'].update(admit_query_worker(binding,json.loads(Path(binding).read_text())))
    parent_v11=HERE/'run_corrected_combined_exact_pose_14188_v11.py';require(sha(parent_v11)=='7FF432FCBEEFD9D9CEA4EAE41E49E33B49704AB8FCCFA382E5A5926DEA6FFDBE','Frozen PoseV11 changed');p['pins'][str(parent_v11)]=sha(parent_v11)
    parent_v10=HERE/'run_corrected_combined_exact_pose_14188_v10.py';require(sha(parent_v10)=='BD296CD40D1A790EF1F3C182B723D1AE69119A84C9969D913DDA7437D099D79F','Frozen PoseV10 changed');p['pins'][str(parent_v10)]=sha(parent_v10)
    parent_v9=HERE/'run_corrected_combined_exact_pose_14188_v9.py';require(sha(parent_v9)=='EBA551AB39DE6F142D21BC0CE2B179D3FF696B755EC70FD8AFFD1E1B9007A556','Frozen PoseV9 changed');p['pins'][str(parent_v9)]=sha(parent_v9)
    p['pins'].update(recipe_pins)
    for name,h in context.PINS.items():p['pins'][str(context.SOURCE_ROOT/name)]=h
    return p

def admit_observer(r):
    require(r.get('observer_target_is_census_target') is True and r['observer_camera']['local_current_pawn']['observer'].get('mode_u8')==3 and r['target']['HUD_match_measured'] is True,'Exact typed chase target/HUD changed')

def join_readbacks(before,after):
    admit_observer(before);admit_observer(after)
    require(before['observer_camera']==after['observer_camera'],'Typed observer changed during target batch')
    require(before['comparison']['verified'] is True and after['comparison']['verified'] is True,'Typed body census bracket failed')
    def actors(r):return {x['pawn']['index']:x for x in r['after']['player_pawns'] if x['pawn']['index'] in simple.ROSTER}
    a,b=actors(before),actors(after);require(set(a)==set(b)==set(simple.ROSTER),'All10 typed actor census absent')
    require(a==b,'Body identity/model/active/presentation changed during target batch')
    clocks=before['raw_clock_bracket']+after['raw_clock_bracket'];cursor=lambda x:{k:v for k,v in x.items() if k!='client_frame'}
    require(all(cursor(c)==cursor(clocks[0]) for c in clocks),'Held native cursor changed across target batch')
    return a,clocks[0]

def execute(path,pin):
    require(sha(path)==pin.upper(),'Explicit optional plan SHA differs');plan=json.loads(Path(path).read_text());demo=Path(plan['candidate']);out=Path(plan['output'])
    require(prepare(out,demo,plan['candidate_sha256'],Path(plan['binding_receipt']),plan['binding_receipt_sha256'],Path(plan['recipe_inputs']))==plan,'Optional prepared contract changed')
    out.mkdir();helper=pose.load_helper(demo,plan['candidate_sha256']);base=[sys.executable,str(OWNED),'--out',str(out),'--demo',str(demo),'--demo-sha256',plan['candidate_sha256'],'--port',str(PORT)]
    receipt={'schema':'corrected-combined-context-pose-run.14188.v14','plan_sha256':pin,'pins':plan['pins'],'candidate':str(demo),'candidate_sha256':plan['candidate_sha256'],'acceptance':False,'images':0,'closed':False,'captures':[]}
    deadline=time.monotonic()+1020;attempted=False;handle=None;failure=None
    def remaining():require(time.monotonic()<deadline,'Optional pose routine deadline')
    def call(argv,label,success=True):
        remaining();r=subprocess.run(argv,capture_output=True,text=True);write(out/(label+'-invocation.json'),{'argv':argv,'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr})
        if success:require(r.returncode==0,label+' failed')
        return r
    def read(label,observer_only=False,target=298):
        path=out/(label+'.json');args=[sys.executable,str(READER),'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),'--owner-token',sess.data['owner_token'],'--target-index',str(target),'--output',str(path)]
        if observer_only:args.append('--observer-only')
        call(args,label);return json.loads(path.read_text())
    try:
        call([str(simple.PW),'-NoProfile','-File',str(simple.CENSUS),'-Output',str(out/'before-host.json')],'before-host')
        call(base+['preflight'],'preflight');attempted=True;call(base+['launch','--fps-max','60'],'launch')
        sess=helper.Session(out,PORT);sess.assert_owned();receipt['owner']=dict(sess.data)
        kernel=C.WinDLL('kernel32',use_last_error=True);kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];kernel.OpenProcess.restype=W.HANDLE;kernel.GetExitCodeProcess.argtypes=[W.HANDLE,C.POINTER(W.DWORD)];kernel.CloseHandle.argtypes=[W.HANDLE]
        handle=kernel.OpenProcess(0x1000|0x100000,False,sess.data['cs2_pid']);require(bool(handle),'Owned process exit handle unavailable')
        nc=helper.NetCon(sess)
        try:
            nc.connect()
            simple.record_console_commands(nc,out,sess.assert_owned)
            helper.seek_paused_tick(nc,1547);receipt['selector']=simple.select_chase(nc,1547,298,sess.assert_owned,lambda l:read('selector-'+l,True))
            # Exact fresh owner + typed observer/body before injecting the same
            # passive producer; no live MetaMod session receipt is adapted.
            receipt['pre_injection_body']=read('pre-injection-body');admit_observer(receipt['pre_injection_body'])
            call(base+['inject'],'inject');sess.assert_owned()
            admitted=[]
            for tick in [1548,1549,1550]:
                receipt.setdefault('ordinary_steps',[]).append(simple.ordinary_step(nc,tick,sess.assert_owned))
                before=read('before-'+str(tick));admit_observer(before);require(simple.numeric_checks(before,plan['source_expected'][str(tick)])['pass'],'Native binding changed before pose capture')
                actors={r['pawn']['index']:r for r in before['after']['player_pawns'] if r['pawn']['index'] in simple.ROSTER};require(set(actors)==set(simple.ROSTER),'Pose target roster incomplete')
                rows=[]
                for index in simple.ROSTER:
                    remaining();simple.exact_tick(nc,tick);sess.assert_owned();h=actors[index]['pawn']['handle']
                    result=call(base+['--target-handle',str(h),'snapshot','--tick',str(tick),'--already-paused'],'pose-'+str(tick)+'-'+str(index));summary=json.loads(result.stdout)
                    require(summary.get('demo_tick')==tick and summary.get('target_full_handle')==h,'Native snapshot summary target/public tick differs')
                    raw=helper.HOOK_OUTPUT.read_bytes();saved=out/('pose-'+str(tick)+'-'+str(index)+'.jsonl')
                    with saved.open('xb') as f:f.write(raw)
                    measured=audit.admit_stream(raw,summary['capture_id'],actors[index],before['raw_clock_bracket'][0]);rows.append((index,measured));receipt['captures'].append({'source_pawn':index,'demo_tick':tick,'path':str(saved),'sha256':sha(saved),'summary':summary,'all_bones_valid':measured['all_bones_valid']})
                after=read('after-'+str(tick));join_readbacks(before,after);simple.exact_tick(nc,tick);admitted.append((tick,dict(rows)))
            require(len(receipt['captures'])==30,'Exact30 target captures incomplete')
            comparisons=[]
            for (ta,a),(tb,b) in zip(admitted,admitted[1:]):
                for index in simple.ROSTER:comparisons.append({'source_pawn':index,'demo_ticks':[ta,tb],'measurements':audit.seam_pair(a[index],b[index])})
            receipt['seam_measurements']=comparisons;receipt['all10_three_ticks_exact_pose_join']=True
            receipt['all30_rows_all_bones_valid']=all(r['all_bones_valid'] for r in receipt['captures'])
            _,recipe_indexes,_=recipes.admit(Path(plan['recipe_inputs']),demo,plan['candidate_sha256'])
            receipt['context_traces']=[]
            for group in plan['context_groups']:
                remaining();index=group['target'];endpoint=group['endpoint']
                helper.seek_paused_tick(nc,group['seek'])
                selector=simple.select_chase(nc,group['seek'],index,sess.assert_owned,lambda l:read('context-selector-'+str(endpoint)+'-'+l,True,index))
                before=read('context-before-'+str(endpoint),target=index);admit_observer(before)
                require(simple.numeric_checks(before,simple.expected_at(group['seek']))['pass'],'Pre-step binding changed')
                traced=context_step.capture(helper,sess,before,endpoint,index,out,lambda t:simple.ordinary_step(nc,t,sess.assert_owned))
                # Raw paired streams are already persisted by capture before any assertion.
                after=read('context-after-'+str(endpoint),target=index);admit_observer(after)
                require(simple.numeric_checks(after,simple.expected_at(endpoint))['pass'],'Post-step binding changed')
                simple.exact_tick(nc,endpoint)
                result=context_audit.audit(traced['pose_raw'],traced['side_raw'],traced['start_pose'],traced['start_side'],before,after,index,recipe_indexes[index])
                receipt['context_traces'].append({'source_pawn':index,'public_ticks':[group['seek'],endpoint],'selector':selector,'raw':traced['record'],'measurements':result})
                write(out/('context-'+str(index)+'-'+str(endpoint)+'-audit.json'),receipt['context_traces'][-1])
            require(len(receipt['context_traces'])==3,'Selected context steps incomplete')
            receipt['all3_context_streams_closed']=True
            receipt['limits']=['Post-original/pre-renderer snapshots; GPU visibility unproven.','Ten actor captures have different callback frames; no simultaneous same-frame group claim.','Numeric adjacent bone deltas have no invented pass threshold and no genuine-control comparison in this stage.']
        finally:nc.close()
    except BaseException as ex:failure=ex;receipt['failure']={'type':type(ex).__name__,'message':str(ex),'traceback':traceback.format_exc()}
    finally:
        if attempted and (out/'session.json').exists():
            try:
                # Original current source uses gentle NetCon quit, exact owner
                # polling, and restoration only after owner absence; no kill.
                r=subprocess.run(base+['finish'],capture_output=True,text=True);write(out/'finish-invocation.json',{'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr});receipt['finish_first_returncode']=r.returncode
                code=W.DWORD();require(handle is not None and kernel.GetExitCodeProcess(handle,C.byref(code)),'Owned exit status unavailable');receipt['owned_exit_code']=code.value;require(r.returncode==0,'Original graceful passive helper finish failed; retained exit status preserved, separate exact-absence finish required');require(code.value==0,'Owned abnormal exit')
                final=helper.Session(out,PORT);require(final.data.get('lookat_restored') is True and final.data.get('cs2_pid') is None and not helper.base.game_processes(),'Graceful absence/config restoration failed')
                receipt['closed']=True
                for raw in [helper.HOOK_LOG,helper.HOOK_OUTPUT,helper.RECIPE_IMPORT_OUTPUT]:
                    if raw.exists():
                        require(raw.is_file() and not raw.is_symlink() and not raw.stat().st_file_attributes&0x400 and not raw.parent.stat().st_file_attributes&0x400,'Private capture reparse path blocked')
                        dest=out/('archived-'+raw.name);require(not dest.exists(),'Capture archive exists');before_hash=sha(raw);raw.rename(dest);require(sha(dest)==before_hash,'Archived capture hash differs');receipt.setdefault('archived_protocol',[]).append({'path':str(dest),'sha256':before_hash})
            except BaseException as ex:receipt['cleanup_failure']={'type':type(ex).__name__,'message':str(ex)}
        if handle:kernel.CloseHandle(handle)
        if receipt['closed']:
            end=time.monotonic()+180;samples=[]
            try:
                while True:
                    path=out/('post-host-'+str(len(samples))+'.json');r=subprocess.run([str(simple.PW),'-NoProfile','-File',str(simple.CENSUS),'-Output',str(path)],capture_output=True,text=True);write(out/(path.stem+'-invocation.json'),{'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr});require(path.exists(),'Census query failed');state=json.loads(path.read_text(encoding='utf-8-sig'));samples.append({'path':str(path),'sha256':sha(path),'report':state});receipt['post_host_census_samples']=samples
                    if r.returncode==0 and state.get('occupancy_and_known_baselines_clear') is True:receipt['post_host_clear']=True;break
                    require(not state['apps'] and all(x['matches'] for x in state['baselines']) and state['latest_all_nvidia_provider_event']['id']==153 and state['latest_all_nvidia_provider_event']['record_id']==76139,'Host baseline/app/NV mismatch')
                    require(state['ports'] and all(type(x['OwningProcess']) is int and x['OwningProcess']==0 and (type(x['State']) is int and x['State']==11 or x['State']=='TimeWait') for x in state['ports']) and time.monotonic()<end,'Only inert TIME_WAIT may drain within180seconds');time.sleep(5)
            except BaseException as ex:receipt['post_host_failure']={'type':type(ex).__name__,'message':str(ex)}
        write(out/'pose-validation-receipt.json',receipt)
    if failure:raise failure
    require(receipt['closed'] and receipt.get('post_host_clear') is True and receipt.get('all10_three_ticks_exact_pose_join') is True and receipt.get('all3_context_streams_closed') is True,'Pose capture/normal cleanup/full host fence not established')
    return receipt

def main():
    p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path);p.add_argument('--candidate',type=Path);p.add_argument('--candidate-sha256');p.add_argument('--binding-receipt',type=Path);p.add_argument('--binding-receipt-sha256');p.add_argument('--execute',action='store_true');p.add_argument('--plan-sha256');p.add_argument('--recipe-inputs',type=Path);a=p.parse_args()
    if a.execute:require(bool(a.plan_sha256),'Execute requires reviewed exact planSHA');execute(a.plan,a.plan_sha256)
    else:
        require(a.out is not None and a.candidate is not None and a.candidate_sha256 and a.binding_receipt is not None and a.binding_receipt_sha256 and a.recipe_inputs,'Prepare requires final candidate and closed binding receipt pins');plan=prepare(a.out,a.candidate,a.candidate_sha256,a.binding_receipt,a.binding_receipt_sha256,a.recipe_inputs);write(a.plan,plan);print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False}))
if __name__=='__main__':main()
