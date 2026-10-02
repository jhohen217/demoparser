"""Fresh-owned passive named-attachment diagnostic. Prepare only by default.

Diagnostic named-bone measurements. No HLAE APIs, frames, recipe writes, new hooks,
nearest-anchor rules, arbitrary tolerances or GPU visibility claims.
"""
import argparse,ctypes as C,hashlib,json,subprocess,sys,time,traceback,uuid
from ctypes import wintypes as W
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
def load(p,name):
    import importlib.util
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
parent=load(HERE/'run_corrected_combined_exact_pose_14188_v17.py','attachment_pose17_api')
PASSIVE_QUERY_SHA='BCD77161BF03433DA05A38815489D49616514024C3BD99D5808034C84B10E4B2'
simple=parent.simple;pose=parent.pose;audit=parent.audit
RECOVERY_ADMISSION_PATH=Path('C:/demoparser/DemoWriter/tools/weapon_zoo/admit_clean_recovery_context_14188_v1.py')
RECOVERY_ADMISSION_SHA='5FF1822FBE2091A904FA81500B58B8C9F5DD99EB02FEB01E14CC5A4408105B27'
RECOVERY_CENSUS=Path('H:/ag2-parity/native-finalization-20260930/clean-cs2-recovery-control-v2/collect_conversion_lane_census_14188_v3_event76274.ps1')
RECOVERY_CENSUS_SHA='5BAEF2C268B1C79C1761D626DE990E558AD4F36E920248E28B9D9525F5F98489'
recovery_admission=load(RECOVERY_ADMISSION_PATH,'recovery_context_admission')
simple.CENSUS=RECOVERY_CENSUS
metric=load(HERE/'audit_named_weapon_attachment_14188_v3.py','attachment_metric_api')
require=simple.require;sha=simple.sha;write=simple.write
OWNED=Path(pose.__file__);READER=HERE/'read_owned_world_14188_v7.py';PORT=31402
MODEL=HERE/'attachment-model-orders-14188-awp-defaultct-v1.json'
STATIC=HERE/'hlae-named-attachment-static-v1.json'
NAMED_SELECTOR=load(HERE/'select_reciprocal_named_chase_14188_v3.py','attachment12_named_selector_api')
READER_SHA='3EB6BCC78026E4D19C6D6CEC1F095E113B0C3AA7470530E6EE6657F8AB3E213A'
SELECTOR_SHA='9645E3CFE2C81A55E24F8BADF7D40D8B4B944B3CD24F5CF420550567697CD024'
CLOCK_OBSERVER=HERE/'observe_exact_pose_clock_14188_v2.py'
CLOCK_OBSERVER_SHA='592763F4878889D3C4801A14A83A8522D65F57AF119B93D0C6DB535D925B8128'
clock_observer=load(CLOCK_OBSERVER,'attachment13_clock_observer')
REFERENCE_ADMISSION=simple.ROOT/'tools/weapon_zoo/admit_awp_sas_attachment_reference_14188_v1.py'
reference_admission=load(REFERENCE_ADMISSION,'attachment16_genuine_reference_admission')
SNAPSHOT_STDOUT= simple.ROOT/'tools/weapon_zoo/parse_passive_snapshot_stdout_14188_v1.py'
SNAPSHOT_STDOUT_SHA='DF29ED0E1616FCEA5122F53C56BC18C5FD0F844C4EF3C905805994E5DB00A79E'
snapshot_stdout=load(SNAPSHOT_STDOUT,'attachment16_snapshot_stdout_parser')
SNAPSHOT_PROTOCOL_FIXTURE=simple.ROOT/'.scratch/final-14188-awp-attachment15-root/Awp326Direct1549-r0-body-before-invocation.json'
SNAPSHOT_PROTOCOL_FIXTURE_SHA='331337B2154A2CD7E92DAF9B35F44D99B654B34CED5BC02595351080F3CD3340'
CONTROL=HERE/'admit_current_control_capture_14188_v2.py'
control_admission=load(CONTROL,'current_control_admission')
BONE_METRIC=HERE/'audit_named_bone_weapon_14188_v1.py'
BONE_METRIC_SHA='FC35592975533005F247632EA0BC6DE3F0A1D2A047F8905D6AC776DE917F9FB0'
bone_metric=load(BONE_METRIC,'attachment15_named_bone_metric')
CUTOFF_ADMISSION=HERE/'admit_snapshot_cutoff_14188_v1.py'
CUTOFF_ADMISSION_SHA='101B4C0CAB330DF2687628D7EBEF85E7C23BEC3BF16CC0503F2E4A11A4130E04'
cutoff_admission=load(CUTOFF_ADMISSION,'attachment15_original_snapshot_cutoff')
def validate_schedule(contract,source_kind='standard'):
    expected_schema='named-weapon-attachment-schedule.14188.v5' if source_kind=='genuine_recording_diagnostic' else 'named-weapon-attachment-schedule.14188.v3'
    require(contract.get('schema')==expected_schema,'Wrong explicit scheduling contract')
    rows=contract.get('samples');require(type(rows) is list and 1<=len(rows)<=8,'Samples bounded1..8')
    require(type(contract.get('backward_anchor_tick')) is int and 0<contract['backward_anchor_tick']<=10000000 and all(contract['backward_anchor_tick']>r['seek'] for r in rows),'Explicit backward anchor beyond sample seeks required')
    require(type(contract.get('observer_control_index')) is int and 0<contract['observer_control_index']<32768,'Explicit current observer control pawn index required')
    require(type(contract.get('mapping_proof')) is dict and set(contract['mapping_proof'])=={'path','sha256'},'Public/source/native clock and roster mapping proof required')
    require(sha(contract['mapping_proof']['path'])==contract['mapping_proof']['sha256'],'Clock/roster mapping proof changed')
    for r in rows:
        expected_fields={'label','seek','steps','tick','target_index','pawn_model','active_rtti','item_definition_index','subclass_id','geometry_key','weapon_model'}
        if source_kind=='genuine_recording_diagnostic':expected_fields.add('inactive_weapon')
        require(set(r)==expected_fields,'Sample fields differ')
        require(type(r['geometry_key']) is str and r['geometry_key'].isalnum() and 1<=len(r['geometry_key'])<=40,'Unsafe geometry key')
        require(type(r['weapon_model']) is str and r['weapon_model'].startswith('weapons/models/'),'Explicit current weapon model required')
        if source_kind=='genuine_recording_diagnostic':
            require(r['label']=='awp_sas_ref1300','Reference schedule label differs')
            require(r['weapon_model']=='weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl',
                    'Reference active CT knife model differs')
        else:require(type(r['label']) is str and r['label'].isalnum() and len(r['label'])<=40,'Unsafe sample label')
        require(all(type(r[k]) is int and r[k]>=0 for k in ['seek','tick','target_index','item_definition_index','subclass_id']) and 0<r['target_index']<32768,'Invalid sample integers')
        require(type(r['steps']) is list and len(r['steps'])<=3 and all(type(x) is int for x in r['steps']),'Ordinary steps bounded0..3')
        require(r['steps']==list(range(r['seek']+2,r['tick']+1,2)) and r['tick']>=r['seek'] and (r['tick']-r['seek'])%2==0,'Only exact +2 ordinary cadence/direct paused seek')
        require(type(r['pawn_model']) is str and type(r['active_rtti']) is str and r['active_rtti'].startswith('.?AV'),'Exact model/current RTTI required')
        if source_kind=='genuine_recording_diagnostic':
            iw=r['inactive_weapon'];require(type(iw) is dict and set(iw)=={'rtti','item_definition_index','subclass_id','weapon_model','owner_must_match_fresh_pawn_full_handle'}
                    and iw['rtti']=='.?AVC_WeaponAWP@@' and iw['item_definition_index']==9 and iw['subclass_id']==2473296462
                    and iw['weapon_model']=='weapons/models/awp/weapon_snip_awp.vmdl' and iw['owner_must_match_fresh_pawn_full_handle'] is True,
                    'Exact inactive owned AWP readback requirement differs')
    require(len({r['label'] for r in rows})==len(rows),'Duplicate sample label')
    if source_kind=='genuine_recording_diagnostic':
        require(len(rows)==1 and rows[0]['label']=='awp_sas_ref1300' and rows[0]['seek']==rows[0]['tick']==1300
                and rows[0]['steps']==[] and rows[0]['target_index']==contract['observer_control_index']==421
                and contract['backward_anchor_tick']==2200,'Diagnostic reference schedule must remain the single direct public-tick sample')
    return rows
def prepare(out,demo,pin,schedule,kind,proof,proof_sha,source_kind='standard'):
    require(kind=='diagnostic','Named-bone-only backend is diagnostic only')
    require(source_kind in ('standard','genuine_recording_diagnostic'),'Unknown source admission scope')
    require(source_kind=='standard' or kind=='diagnostic','Genuine reference admission is diagnostic only')
    previous14=HERE/'run_named_weapon_attachment_14188_v14.py'
    require(sha(previous14)=='792C9A991C16F6FEC653D22B65A0B2E6228684EF7E75A5FACB9A6669DA0C7BC4','Frozen Attachment14 changed')
    require(sha(CUTOFF_ADMISSION)==CUTOFF_ADMISSION_SHA,'Original snapshot cutoff admission changed')
    require(sha(BONE_METRIC)==BONE_METRIC_SHA,'Named-bone metric changed')
    previous13=HERE/'run_named_weapon_attachment_14188_v13.py'
    require(sha(previous13)=='B321F9C23E57DC19D7F735AE8E95BC6AA44BCF1C78E4A5BB008D2598A0D827D7','Frozen Attachment13 changed')
    require(sha(READER)==READER_SHA and sha(Path(NAMED_SELECTOR.__file__))==SELECTOR_SHA,'Engine-pause reader/selector source changed')
    previous11=HERE/'run_named_weapon_attachment_14188_v11.py'
    require(sha(previous11)=='35D4292932D4D6A93175A5E5DCA048F814D80BE157F1E8DB600DDDB7AE109977','Frozen Attachment11 source changed')
    require(sha(CLOCK_OBSERVER)==CLOCK_OBSERVER_SHA,'Diagnostic clock observer source changed')
    previous12=HERE/'run_named_weapon_attachment_14188_v12.py'
    require(sha(previous12)=='0879695127AD692B2140802575EC1D63492DB894E2D8ACB0936B8FEAA3C2FD3E','Frozen Attachment12 changed')
    frozen_pose17=HERE/'run_corrected_combined_exact_pose_14188_v17.py';require(sha(frozen_pose17)=='88E4D5AAE683829DA6D8010DBC6759DFD6700F3210C6D0C5A060F18F0CF930AA','Frozen Pose17 source changed')
    previous_v9=HERE/'run_named_weapon_attachment_14188_v9.py';require(sha(previous_v9)=='7A0CCDCC0D039EE36B85674E7E6F090D719C4C1E891F792D8920A68235CB9AC7','Frozen Attachment9 source changed')
    require(not out.exists() and out.resolve()==out and out.parent==simple.ROOT/'.scratch','Fresh direct-child C scratch output required')
    require(sha(Path(parent.__file__))=='88E4D5AAE683829DA6D8010DBC6759DFD6700F3210C6D0C5A060F18F0CF930AA' and sha(Path(simple.__file__))=='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841','Frozen pose/noimage parent source changed')
    original=HERE/'run_named_weapon_attachment_14188_v1.py';require(sha(original)=='5AF747AF869E9160C6950CE4CA4B947E7F131646D9E40F20745988D2662B8D28','Frozen attachmentV1 changed')
    require(sha(CONTROL)=='5DFB1C86491FE1771C0DFA1FFFC1DEE9E75F807C93A432E0775B2ED233BC1477','Frozen current control helper changed')
    pose.verify_static();pose.admit_candidate(demo,pin);metric.models(MODEL);contract=json.loads(schedule.read_text());samples=validate_schedule(contract,source_kind)
    require(sha(Path(parent.passive_query.__file__))==PASSIVE_QUERY_SHA,'Direct-passive query adapter changed')
    require(sha(SNAPSHOT_STDOUT)==SNAPSHOT_STDOUT_SHA and sha(SNAPSHOT_PROTOCOL_FIXTURE)==SNAPSHOT_PROTOCOL_FIXTURE_SHA,
            'Retained real snapshot-output protocol fixture or parser changed')
    actual_helper=pose.load_helper(demo,pin);direct_query_qualification=parent.passive_query.qualify(actual_helper)
    reference_admission_result=None
    if source_kind=='genuine_recording_diagnostic':
        reference_admission_result=reference_admission.verify(demo,pin,proof,proof_sha,schedule,sha(schedule))
        ref_actor=json.loads(Path(proof).read_text())['recorded_source_actor']
        require(all(r['target_index']==ref_actor['entity_index'] and r['pawn_model']==ref_actor['source_model_path']
                    and r['tick']==1300 and r['subclass_id']==294910436 and r['item_definition_index']==42
                    and r['inactive_weapon']['item_definition_index']==9 for r in samples),
                'Attachment16 sample does not match fresh-source diagnostic reference')
    elif kind=='genuine':
        q=control_admission.admit(proof,proof_sha,demo,pin)
        require(all(r['target_index']==q['recorded_actor']['index'] and r['pawn_model']==q['recorded_actor']['model'] and r['tick'] in q['active_control']['public_ticks'] and r['subclass_id']==q['active_control']['subclass_id'] and r['item_definition_index'] in q['active_control']['allowed_live_item_definitions'] and r['weapon_model']==q['active_control']['weapon_model'] for r in samples),'Control schedule differs from exact recorded actor/geometry')
    else:
        require(kind in ('candidate','diagnostic'),'Unknown stage');parent.admit_binding(proof,proof_sha,demo,pin)
        if kind=='candidate':
            c=contract.get('genuine_control_receipt');require(type(c) is dict and sha(c['path'])==c['sha256'],'Closed genuine attachment control receipt required')
            r=json.loads(Path(c['path']).read_text());require(r.get('schema')=='named-weapon-attachment-run.14188.v15' and r.get('kind')=='genuine' and r.get('closed') is True and r.get('post_host_clear') is True and r.get('measurement_complete') is True and 'failure' not in r,'Genuine attachment control not qualified/closed')
            for p,h in r['pins'].items():require(sha(p)==h,'Control stage source changed')
    static=json.loads(STATIC.read_text());require(static['client_sha256']=='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D' and sha(static['client']['snapshot'])==static['client_sha256'],'Current HLAE anchor client differs')
    reader=load(READER,'attachment_current_reader_sources')
    reader_sources=[Path(reader.build.__file__),Path(reader.owned.__file__),Path(reader.census.__file__),Path(sys.modules[reader.census.identity.__module__].__file__),reader.SCHEMA,reader.SCHEMA_PROOF,reader.READINESS,reader.HISTORY,reader.RENDER_OBJECTS,Path(audit.__file__),simple.CENSUS]
    pins={str(p):sha(p) for p in [Path(__file__),Path(parent.__file__),Path(metric.__file__),OWNED,READER,MODEL,STATIC,CONTROL,schedule,proof,demo,Path(simple.__file__),pose.INPUTS,*reader_sources]}
    pins[str(frozen_pose17)]=sha(frozen_pose17);pins[str(previous_v9)]=sha(previous_v9)
    for f in [Path(parent.passive_query.__file__),Path(actual_helper.__file__),Path(actual_helper.base.__file__)]:pins[str(f)]=sha(f)
    pins.update(direct_query_qualification['source_pins'])
    pins[str(original)]=sha(original)
    previous_v7=HERE/'run_named_weapon_attachment_14188_v7.py';require(sha(previous_v7)=='5D09B06B17FE09EA309E633712D133E77AECF9A5E559528DC22818564E5E8516','Frozen Attachment7 changed');pins[str(previous_v7)]=sha(previous_v7)
    if kind in ('candidate','diagnostic') and source_kind=='standard':pins.update(parent.admit_query_worker(proof,json.loads(Path(proof).read_text())))
    pins[str(SNAPSHOT_STDOUT)]=SNAPSHOT_STDOUT_SHA
    pins[str(SNAPSHOT_PROTOCOL_FIXTURE)]=SNAPSHOT_PROTOCOL_FIXTURE_SHA
    if source_kind=='genuine_recording_diagnostic':pins[str(REFERENCE_ADMISSION)]=sha(REFERENCE_ADMISSION)
    pins[str(Path(parent.cadence.__file__))]=sha(parent.cadence.__file__)
    require(sha(NAMED_SELECTOR.NAMES)==NAMED_SELECTOR.NAMES_SHA,'Reciprocal name sampler changed');pins[str(Path(NAMED_SELECTOR.__file__))]=sha(NAMED_SELECTOR.__file__);pins[str(NAMED_SELECTOR.NAMES)]=NAMED_SELECTOR.NAMES_SHA
    pins.update(reader.cache.verify())
    pins[str(Path(reader.observer.__file__))]=sha(reader.observer.__file__)
    pins[str(Path(reader.observer.old.__file__))]=reader.observer.OLD_SHA
    pins[str(reader.ANCESTRY)]=reader.ANCESTRY_SHA
    pins[str(reader.BASE_V3)]=reader.BASE_V3_SHA; pins[str(reader.BASE_V4)]=reader.BASE_V4_SHA
    pins.update(reader.pause_two_pass.verify()); pins[str(previous11)]=sha(previous11)
    pins[str(reader.BASE_V5)]=reader.BASE_V5_SHA
    pins[str(previous12)]=sha(previous12);pins[str(CLOCK_OBSERVER)]=CLOCK_OBSERVER_SHA
    pins[str(previous13)]=sha(previous13);pins[str(BONE_METRIC)]=BONE_METRIC_SHA
    pins[str(previous14)]=sha(previous14);pins[str(CUTOFF_ADMISSION)]=CUTOFF_ADMISSION_SHA
    previous_v6=HERE/'run_named_weapon_attachment_14188_v6.py';require(sha(previous_v6)=='520538A6F352D1487296ED73734A16FA29B2320550615F21AAA2A81DAA6985B6','Frozen Attachment6 changed');pins[str(previous_v6)]=sha(previous_v6)
    previous_admission=HERE/'run_named_weapon_attachment_14188_v5.py';require(sha(previous_admission)=='62C4E1C88BF6A903ED1DCFDB98A77086EFF471804E0C6790E694AA0138ED32D8','Frozen Attachment5 changed');pins[str(previous_admission)]=sha(previous_admission)
    previous_calibration=HERE/'run_named_weapon_attachment_14188_v4.py';require(sha(previous_calibration)=='FAA45955AAB35A2CDB96B66D9643D56CCCBDB7745EB06B38A50442A829685420','Frozen Attachment4 changed');pins[str(previous_calibration)]=sha(previous_calibration)
    previous=HERE/'run_named_weapon_attachment_14188_v3.py';require(sha(previous)=='7CB7038E8C62C56355E2B7B4A3DB6617DC2940C5A252C1A96D0EC56F9A2EC720','Frozen attachment V3 changed');pins[str(previous)]=sha(previous)
    pins[str(Path(metric.old.__file__))]=sha(metric.old.__file__)
    pins.update(reader.build.verify_inputs());reader.owned.observer.verify_inputs()
    pins.update(json.loads(MODEL.read_text())['pins']);pins.update(pose.verify_static()['files'])
    for r in static['hlae_source_files']:require(sha(r['path'])==r['sha256'],'Named API source changed');pins[r['path']]=r['sha256']
    for p in [Path('B:/advancedfx-capture-timing/misc/mirv-script/src/types/math.d.ts'),Path('B:/advancedfx-capture-timing/AfxHookSource2/AfxHookSource2Rs.cpp')]:pins[str(p)]=sha(p)
    pins[str(Path(contract['mapping_proof']['path']))]=contract['mapping_proof']['sha256']
    if kind=='candidate':pins[str(Path(contract['genuine_control_receipt']['path']))]=contract['genuine_control_receipt']['sha256']
    return {'schema':'named-weapon-attachment-plan.14188.v20','output':str(out),'candidate':str(demo),'candidate_sha256':pin.upper(),'schedule':str(schedule),'kind':kind,'source_kind':source_kind,'proof':str(proof),'proof_sha256':proof_sha.upper(),'pins':pins,'direct_passive_query_qualification':direct_query_qualification,'samples':samples,'observer_control_index':contract['observer_control_index'],'backward_anchor_tick':contract['backward_anchor_tick'],'genuine_control_receipt':contract.get('genuine_control_receipt'),'reference_source_admission':reference_admission_result,'weapon_capture_cap':16,'repeats_per_sample':2,'routine_timeout_seconds':900,'images_requested':False,'engine_pause_sampled_state_contract':True,'strict_callback_time_bits_guard_preserved':True,'diagnostic_clock_observation_only':kind=='diagnostic','measurement_backend':'native_named_bone_matrices','HLAE_API_called':False,'external_client_clock_identity_diagnostic_only':True,'snapshot_native_cutoff_provenance_required':True,'acceptance':False}
PLAN_SCHEMA='named-weapon-attachment-plan.14188.v20'

_base_prepare_for_recovery=prepare
def prepare(*args,**kwargs):
    contract=_base_prepare_for_recovery(*args,**kwargs)
    admitted=recovery_admission.verify()
    require(sha(RECOVERY_ADMISSION_PATH)==RECOVERY_ADMISSION_SHA and sha(RECOVERY_CENSUS)==RECOVERY_CENSUS_SHA,'Recovery gate/source changed')
    contract['pins'][str(RECOVERY_ADMISSION_PATH.resolve())]=RECOVERY_ADMISSION_SHA
    contract['pins'][str(RECOVERY_CENSUS.resolve())]=RECOVERY_CENSUS_SHA
    contract['recovery_context_admission']=admitted
    contract['requested_launch_contract']={'fps_max':30,'windowed':True,'width':1280,'height':720,'source':'recovered owned helper launch args'}
    contract['schema']=PLAN_SCHEMA
    return contract

def exact_bracket(before,after):
    # Simulation pause and entity stability are separate from observed CurTime.
    require(before['comparison']['verified'] and after['comparison']['verified'],'Typed two-pass census failed')
    require(before['after']==after['after'],'Full entity state changed across matrix group')
    require(before['target']==after['target'] and before['observer_camera']==after['observer_camera'],'Target/owner/model/econ/observer changed across matrix group')
    require(before['process']==after['process'],'Exact owner changed across matrix group')
    helper=NAMED_SELECTOR.pause_api();states=[];contexts=[]
    for result in (before,after):
        for key in ('engine_pause_two_pass','observer_engine_pause_two_pass'):
            proof=result[key]
            require(proof['schema']=='qualified-engine-pause-two-pass-identity-diagnostic.14188.v2' and proof['diagnostic_only'] is True and proof['source_pins']==helper.verify() and proof['engine_pause_qualified'] is True
                    and proof['sampled_state_equal'] is True and proof['two_pass_equal'] is True
                    and proof['before']==proof['after'],'Matrix group pause/state proof differs')
            checked=helper.validate_observations(proof['observations'])
            require(proof['strict_client_cursor_equal']==checked['strict_client_cursor_equal'],
                    'Matrix group strict-clock diagnostic differs')
            states.extend(row['engine'] for row in proof['observations'])
            contexts.extend(row['context'] for row in proof['observations'])
    require(all(context==contexts[0] for context in contexts),'Exact owner/module/entity-system context changed across matrix group')
    require(all(state==states[0] for state in states),'Engine pause/tick/fraction changed across matrix group')
    cs=before['raw_clock_bracket']+after['raw_clock_bracket']
    require(all(c['pointer']==cs[0]['pointer'] for c in cs),'Client pointer changed across matrix group')
    world_api=load(READER,'attachment15_external_clock_diagnostic')
    external_diagnostic=world_api.validate_external_clocks(cs)
    return {'engine_pause_qualified':True,'full_sampled_state_equal':True,
            'strict_client_cursor_equal':all((c['pointer'],c['client_time'],c['client_tick'])==
                (cs[0]['pointer'],cs[0]['client_time'],cs[0]['client_tick']) for c in cs),
            'raw_clock_bracket':cs,'external_clock_guard_observation':external_diagnostic,'external_clock_phase_qualified':False,'acceptance':False,
            'scope':'Same engine pause fields and exact sampled entity state before/after; callback time-bit guard remains strict.'}

def sample_actor(r,sample):
    require(r['observer_target_is_census_target'] and r['observer_camera']['local_current_pawn']['observer']['mode_u8']==3,'Exact selected chase pawn required')
    require(r['target']['HUD_match_measured'],'Selected exact active HUD proxy unavailable')
    a=[x for x in r['after']['player_pawns'] if x['pawn']['index']==sample['target_index']];require(len(a)==1,'Target actor absent/duplicate');a=a[0]
    w=r['target']['active'];require(a['presentation']['scene_model_name']==sample['pawn_model'],'Pawn model differs')
    require(w['identity']['rtti']['name']==sample['active_rtti'] and w['econ_identity']['item_definition_index']==sample['item_definition_index'] and w['econ_identity']['subclass_id']==sample['subclass_id'],'Exact source-qualified active class/item/subclass differs')
    require(w['presentation']['scene_model_name']==sample['weapon_model'],'Exact active weapon model differs')
    owned=[w,*r['target']['inactive_same_owner']];require(1<=len(owned)<=16 and len({x['identity']['handle'] for x in owned})==len(owned),'Owned weapon list invalid/too large')
    for x in owned:require(x['presentation']['owner']['handle']==a['pawn']['handle'] and x['presentation']['scene_owner']==x['identity']['entity'],'Full weapon owner/scene backlink differs')
    for x in owned:
        if x['identity']['rtti']['name']=='.?AVC_WeaponAWP@@' and x['econ_identity']['item_definition_index']==9:
            require(x['presentation']['scene_model_name']=='weapons/models/awp/weapon_snip_awp.vmdl','Known inactive AWP model differs')
    if 'inactive_weapon' in sample:
        awps=[x for x in owned if x['identity']['rtti']['name']==sample['inactive_weapon']['rtti']
              and x['econ_identity']['item_definition_index']==sample['inactive_weapon']['item_definition_index']
              and x['econ_identity']['subclass_id']==sample['inactive_weapon']['subclass_id']]
        require(len(awps)==1 and awps[0]['identity']['handle']!=w['identity']['handle']
                and awps[0]['presentation']['owner']['handle']==a['pawn']['handle'],
                'Exact inactive same-owner AWP9 not uniquely resolved alongside active knife')
    return a,owned
def execute(path,pin):
    require(sha(path)==pin.upper(),'Explicit plan hash differs');plan=json.loads(path.read_text());demo=Path(plan['candidate']);out=Path(plan['output'])
    require(prepare(out,demo,plan['candidate_sha256'],Path(plan['schedule']),plan['kind'],Path(plan['proof']),plan['proof_sha256'],plan.get('source_kind','standard'))==plan,'Reviewed plan/input changed')
    out.mkdir();helper=pose.load_helper(demo,plan['candidate_sha256']);base=[sys.executable,str(OWNED),'--out',str(out),'--demo',str(demo),'--demo-sha256',plan['candidate_sha256'],'--port',str(PORT)]
    receipt={'schema':'named-weapon-attachment-run.14188.v20','kind':plan['kind'],'plan_sha256':pin,'pins':plan['pins'],'candidate':str(demo),'candidate_sha256':plan['candidate_sha256'],'images':0,'acceptance':False,'closed':False,'measurements':[]}
    deadline=time.monotonic()+900;attempted=False;handle=None;failure=None
    def remaining():require(time.monotonic()<deadline,'Attachment routine deadline')
    def call(argv,label):
        remaining();r=subprocess.run(argv,capture_output=True,text=True);write(out/(label+'-invocation.json'),{'argv':argv,'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr});require(r.returncode==0,label+' failed');return r
    def read(label,sample,observer_only=False):
        p=out/(label+'.json');args=[sys.executable,str(READER),'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),'--owner-token',sess.data['owner_token'],'--target-index',str(sample['target_index']),'--observer-control-index',str(plan['observer_control_index']),'--output',str(p)]
        if observer_only:args.append('--observer-only')
        call(args,label);return json.loads(p.read_text())
    def select(sample):
        label=sample['label'];target=sample['target_index'];tick=sample['seek']
        def names():
            p=out/(label+'-reciprocal-controller-names.json');call([sys.executable,str(NAMED_SELECTOR.NAMES),'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),'--owner-token',sess.data['owner_token'],'--indices',str(target),'--output',str(p)],label+'-reciprocal-names');return json.loads(p.read_text())
        return NAMED_SELECTOR.select(nc,tick,target,sess,out,names,lambda l:read(label+'-selector-'+l,sample,True),simple.exact_tick,write,attempt_label=label)
    def capture(label,tick,row,clock):
        ident=row.get('pawn',row.get('identity'));h=ident['handle'];remaining();sess.assert_owned();simple.exact_tick(nc,tick)
        r=call(base+['--target-handle',str(h),'snapshot','--tick',str(tick),'--already-paused'],label)
        summary=snapshot_stdout.parse_snapshot_stdout(r.stdout,tick,h)
        require(summary['demo_tick']==tick and summary['target_full_handle']==h,'Capture public tick/full handle differs')
        raw=helper.HOOK_OUTPUT.read_bytes();p=out/(label+'.jsonl');p.write_bytes(raw)
        if plan['kind']=='diagnostic':
            cutoff_proof=cutoff_admission.admit(summary,raw,tick,h,out)
            write(out/(label+'-native-cutoff-provenance.json'),cutoff_proof)
            measured=clock_observer.diagnostic_stream(raw,summary['capture_id'],{'pawn':ident,'presentation':row['presentation']},clock,native_cutoff=cutoff_proof['native_cutoff'])
            measured['snapshot_native_cutoff_provenance']=cutoff_proof
            write(out/(label+'-clock-observation.json'),measured)
            receipt.setdefault('pose_clock_observations',[]).append({k:measured[k] for k in
                ('capture_id','full_handle','external_time_f32_bits','callback_time_f32_bits','strict_external_tick_match','snapshot_native_cutoff_provenance','original_strict_admission','original_strict_rejection','phase_qualification','physical_acceptance')})
        else:
            measured=audit.admit_stream(raw,summary['capture_id'],{'pawn':ident,'presentation':row['presentation']},clock)
        require(measured['all_bones_valid'],'Incomplete exact-target pose');return measured
    def named(label,sample,actor,active):
        token=uuid.uuid4().hex;file=out/(label+'.js');file.write_text(metric.script(sample['target_index'],actor['pawn']['handle'],active,token));sess.assert_owned();simple.exact_tick(nc,sample['tick'])
        reply=nc.command(['mirv_script_load "'+str(file).replace('\\','/')+'"'],timeout=3);write(out/(label+'-raw.json'),{'script':str(file),'script_sha256':sha(file),'reply':reply})
        return metric.parse_named_reply(reply,token,actor['pawn']['handle'],active)
    try:
        call([str(simple.PW),'-NoProfile','-File',str(simple.CENSUS),'-Output',str(out/'before-host.json')],'before-host');call(base+['preflight'],'preflight')
        attempted=True;call(base+['launch','--fps-max','30'],'launch');sess=helper.Session(out,PORT);sess.assert_owned();receipt['owner']=dict(sess.data)
        kernel=C.WinDLL('kernel32',use_last_error=True);kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];kernel.OpenProcess.restype=W.HANDLE;kernel.GetExitCodeProcess.argtypes=[W.HANDLE,C.POINTER(W.DWORD)];kernel.CloseHandle.argtypes=[W.HANDLE]
        handle=kernel.OpenProcess(0x1000|0x100000,False,sess.data['cs2_pid']);require(bool(handle),'Owned process exit handle unavailable')
        nc=helper.NetCon(sess)
        try:
            nc.connect()
            parent.passive_query.record_console_commands(helper,nc,out,sess.assert_owned)
            receipt['startup_pause']=parent.cadence.startup(nc,helper,demo,sess,out,load)
            injected=False;manifest=metric.models(MODEL)
            for sample in plan['samples']:
                label=sample['label'];receipt.setdefault('backward_anchors',[]).append(helper.seek_paused_tick(nc,plan['backward_anchor_tick']));simple.exact_tick(nc,plan['backward_anchor_tick']);helper.seek_paused_tick(nc,sample['seek']);receipt.setdefault('selectors',[]).append(select(sample))
                for tick in sample['steps']:receipt.setdefault('steps',[]).append(parent.cadence.step(nc,tick,sess.assert_owned,simple.exact_tick))
                before=read(label+'-admission',sample);actor,weapons=sample_actor(before,sample)
                if not injected:call(base+['inject'],'inject');injected=True;sess.assert_owned()
                for repeat in range(2):
                    tag=label+'-r'+str(repeat);before=read(tag+'-before',sample);actor,weapons=sample_actor(before,sample);clock=before['raw_clock_bracket'][0]
                    body0=capture(tag+'-body-before',sample['tick'],actor,clock);wp=[]
                    for i,w in enumerate(weapons):wp.append({'pose':capture(tag+'-weapon-'+str(i),sample['tick'],w,clock),'model':w['presentation']['scene_model_name'],'identity':w['identity'],'econ_identity':w['econ_identity']})
                    body1=capture(tag+'-body-after',sample['tick'],actor,clock);after=read(tag+'-after',sample);group_context=exact_bracket(before,after)
                    result=bone_metric.audit_group(body0,body1,sample['pawn_model'],wp,before['target']['active']['identity']['handle'],manifest);result.update(engine_pause_matrix_group=group_context,label=label,geometry_key=sample['geometry_key'],public_tick=sample['tick'],target_index=sample['target_index'],repeat=repeat,body_render_object_observations=after['render_object_observations'],raw_component_observations=after['raw_components'],holster_cache_observations=after['holster_cache_observations'])
                    # Preserve typed resource ownership and named asset group selection. Object+48 is raw consumer output; no object/resource class is invented.
                    bm=next(x for x in manifest if x['model']==sample['pawn_model']);mask=actor['presentation']['mesh_group_mask'];result['named_body_mesh_group_selection']={n:bool(mask&(1<<i)) for i,n in enumerate(bm['mesh_groups'])};result['render_object_resource_classification']='unproven; raw owner/list/visibility bytes retained'
                    if plan['kind']=='candidate':
                        control=json.loads(Path(plan['genuine_control_receipt']['path']).read_text());result['local_binding_comparison']=metric.assess(control['local_binding_calibration'],result)
                    write(out/(tag+'-measurements.json'),result);receipt['measurements'].append(result)
            if plan['kind']=='genuine':receipt['local_binding_calibration']=metric.calibrate(receipt['measurements'])
            receipt['strict_pose_phase_qualified']=all(x['original_strict_admission'] is True for x in receipt.get('pose_clock_observations',[])) if plan['kind']=='diagnostic' else True
            receipt['measurement_complete']=len(receipt['measurements'])==2*len(plan['samples']);receipt['limits']=['Different callback frames within held-cursor groups; raw body/API bracket deltas retained.','Exact model/bone-order names; no arbitrary numeric attachment index.','Inactive holsters may render; no closest-anchor classifier.','Local reference uses actual control dispersion+held bracket only; missing geometry controls are explicitly unmeasured, not accepted.']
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
        write(out/'attachment-validation-receipt.json',receipt)
    if failure:raise failure
    require(receipt['closed'] and receipt.get('post_host_clear') is True and receipt.get('measurement_complete') is True,'Attachment measurement/normal closure/full fence incomplete')
    return receipt
def main():
    p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path);p.add_argument('--demo',type=Path);p.add_argument('--demo-sha256');p.add_argument('--schedule',type=Path);p.add_argument('--kind',choices=['genuine','candidate','diagnostic']);p.add_argument('--source-kind',choices=['standard','genuine_recording_diagnostic'],default='standard');p.add_argument('--proof',type=Path);p.add_argument('--proof-sha256');p.add_argument('--execute',action='store_true');p.add_argument('--plan-sha256');a=p.parse_args()
    if a.execute:require(a.plan_sha256,'Reviewed plan pin required');execute(a.plan,a.plan_sha256)
    else:
        require(all([a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256]),'Explicit prepare inputs required');r=prepare(a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256,a.source_kind);write(a.plan,r);print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False}))
if __name__=='__main__':main()
