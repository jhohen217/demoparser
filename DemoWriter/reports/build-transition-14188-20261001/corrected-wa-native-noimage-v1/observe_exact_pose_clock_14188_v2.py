"""Diagnostic exact-target matrices using native snapshot cutoff, with raw external clocks.
No external callback-phase equivalence, tick mapping or physical acceptance.
The unchanged original strict validator is called and its exact refusal retained.
"""
import hashlib,importlib.util,json,math,struct
from pathlib import Path
ROSTER=[95,143,152,177,211,213,298,302,326,381]
STAGE='post_original_post_bonehook_pre_renderer_consumer'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def number(v):return type(v) in (int,float) and math.isfinite(v)
def ptr(v):
    p=int(v,0) if isinstance(v,str) else v
    require(type(p) is int and 0x10000<=p<0x7fffffffffff,'Invalid pose pointer');return p

def diagnostic_stream(raw,capture_id,pawn,clock,*,native_cutoff):
    """Keep the original strict result separate from bounded observations."""
    observed=observe_stream(raw,capture_id,pawn,clock,native_cutoff=native_cutoff)
    source=Path(__file__).with_name('audit_exact_pose_seam_14188_v1.py')
    spec=importlib.util.spec_from_file_location('pose_clock_original_strict_api',source)
    strict=importlib.util.module_from_spec(spec);spec.loader.exec_module(strict)
    try:
        strict.admit_stream(raw,capture_id,pawn,clock)
        observed['original_strict_admission']=True
        observed['original_strict_rejection']=None
    except ValueError as error:
        require(str(error) in ('Callback native time bits differ','Actual callback native cursor/cutoff differs'),'Unexpected original strict rejection: '+str(error))
        if str(error)=='Callback native time bits differ':
            require(observed['strict_external_time_match'] is False,'Original time rejection disagrees with observation')
        else:
            require(observed['strict_external_tick_match'] is False,'Original tick rejection disagrees with observation')
        observed['original_strict_admission']=False
        observed['original_strict_rejection']={'type':type(error).__name__,'message':str(error)}
    return observed

def observe_stream(raw,capture_id,pawn,clock,*,native_cutoff):
    require(hashlib.sha256(Path(__file__).with_name('audit_exact_pose_seam_14188_v1.py').read_bytes()).hexdigest().upper()=='561601481F51060F706F7071160772036003F399135AC21214F8FD365F5B71BE','Pinned strict pose audit changed')
    require(type(capture_id) is int and capture_id>0,'Invalid capture ID');require(raw.endswith(b'\n'),'Incomplete JSONL tail')
    allrows=[json.loads(s) for s in raw.splitlines()];require(all(type(r) is dict for r in allrows),'Nonobject JSON row')
    rows=[r for r in allrows if type(r.get('capture_id')) is int and r.get('capture_id')==capture_id];starts=[r for r in rows if r.get('kind')=='capture_start'];ends=[r for r in rows if r.get('kind')=='capture_end'];poses=[r for r in rows if r.get('kind')=='pose']
    require(len(starts)==len(ends)==len(poses)==1 and rows[0] is starts[0] and rows[-1] is ends[0],'Exact tick-stride stream start/one pose/end required')
    a,b,r=starts[0],ends[0],poses[0];handle=pawn['pawn']['handle'];target=f'0x{handle:08x}'
    require(a.get('schema')=='bonehook.pose.v1' and a.get('matrix_layout')=='row_major_3x4' and a.get('record_stride')=='tick' and a.get('dedupe_key')=='entity_handle,server_tick' and a.get('sampling_policy')=='monotonic_max_server_tick_per_full_handle','Unexpected pose schema/layout/stride/dedupe')
    require(a.get('stage')==r.get('stage')==STAGE,'Wrong callback stage')
    require(a.get('target_full_handle')==b.get('target_full_handle')==target and a.get('target_filter_mode')==b.get('target_filter_mode')=='full_handle_exact','Exact target capture fields differ')
    require(a.get('target_scene_mapped_at_start') is True and b.get('target_scene_mapped_at_end') is True,'Target scene not mapped through capture')
    require(a.get('bonehook_pose_writer')==a.get('legacy_spin_writer')=='off','Pose writer enabled')
    require(a.get('active_weapon_snapshot') is False and a.get('resident_ag2_requested') is False and b.get('resident_ag2_requested') is False,'Ancillary unsafe recipe/weapon readback requested')
    require(b.get('complete') is True and all(type(b.get(k)) is int and b[k]==1 for k in ['queued_samples','written_samples','target_samples_queued']),'Stream incomplete or queue/write count differs')
    for k in ['dropped_samples','queue_contention_drops','queue_full_drops','target_unresolved_entities','target_invalid_samples','invalid_samples','write_errors']:require(type(b.get(k)) is int and b[k]==0,'Capture loss/invalid field '+k)
    require(r.get('entity_handle')==handle and r.get('entity_handle_hex')==target and r.get('entity_index')==(handle&0x7fff) and r.get('entity_serial')==handle>>15,'Native full identity split differs')
    require(r.get('identity_metadata_status')=='stable_before_after' and ptr(r.get('entity_ptr'))==ptr(pawn['pawn']['entity']) and ptr(r.get('scene'))==ptr(pawn['presentation']['scene']),'Callback identity/scene bracket differs')
    require(ptr(pawn['presentation']['scene_owner'])==ptr(pawn['pawn']['entity']),'Typed scene owner differs')
    ptr(r.get('model'));require(isinstance(r.get('bone_order_sha256'),str) and len(r['bone_order_sha256'])==64 and int(r['bone_order_sha256'],16)>=0,'Bone order digest absent')
    require(type(native_cutoff) is int and -2147483648<=native_cutoff<=2147483647,'Invalid independently returned snapshot cutoff')
    require(type(r.get('server_tick')) is int and r['server_tick']==native_cutoff==a.get('stop_after_server_tick')==b.get('stop_after_server_tick'),'Actual callback native cursor/cutoff differs')
    require(type(clock.get('client_tick')) is int and -2147483648<=clock['client_tick']<=2147483647,'Invalid external client integer tick')
    strict_tick_match=r['server_tick']==clock['client_tick']
    require(number(clock['client_time']),'Nonfinite external client time')
    bits=struct.unpack('<I',struct.pack('<f',clock['client_time']))[0]
    word=r.get('demo_time_f32_bits')
    require(type(word) is str and len(word)==10 and word[:2]=='0x' and
            all(c in '0123456789abcdef' for c in word[2:]),'Malformed callback time bits')
    callback_time=struct.unpack('<f',struct.pack('<I',int(word,16)))[0]
    require(math.isfinite(callback_time),'Nonfinite callback time')
    strict_time_match=word==f'0x{bits:08x}'
    require(type(r.get('frame_id')) is int and r['frame_id']>=0,'Callback frame unavailable')
    n=r.get('bone_count');require(type(n) is int and 0<n<=256 and type(r.get('output_count')) is int and r.get('output_count')==n and r.get('incomplete') is False,'Bone/output/incomplete fields differ')
    mats=r.get('transforms');mask=r.get('valid_mask');require(type(mats) is list and len(mats)==n and type(mask) is list and len(mask)==(n+31)//32,'Bone arrays differ')
    require(all(type(x) is int and 0<=x<=0xffffffff for x in mask),'Bad validity words')
    require(all(type(x) is list and len(x)==12 and all(number(v) for v in x) for x in mats),'Bad/nonfinite transform')
    valid=[i for i in range(n) if mask[i//32]&(1<<(i%32))]
    return {'schema':'exact-pose-clock-observation.14188.v2',
        'external_clock':dict(clock),'external_time_f32_bits':f'0x{bits:08x}',
        'callback_time_f32_bits':word,'callback_time_f32_decoded':callback_time,
        'strict_external_time_match':strict_time_match,'strict_external_tick_match':strict_tick_match,
        'snapshot_native_cutoff':native_cutoff,'external_tick_phase_qualified':False,'phase_qualification':False,
        'physical_acceptance':False,'continuity_acceptance':False,
        'raw_sha256':hashlib.sha256(raw).hexdigest().upper(),'capture_id':capture_id,'row':r,'valid_bones':valid,'all_bones_valid':len(valid)==n,'full_handle':handle,'scope':'exact target post-original/pre-renderer matrix row only','GPU_visibility':'unproven'}
