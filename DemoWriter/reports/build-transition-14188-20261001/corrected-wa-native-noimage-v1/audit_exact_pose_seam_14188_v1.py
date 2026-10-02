"""Pure exact-target passive pose join and seam measurements; no native APIs."""
import hashlib,json,math,struct
from pathlib import Path
ROSTER=[95,143,152,177,211,213,298,302,326,381]
STAGE='post_original_post_bonehook_pre_renderer_consumer'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def number(v):return type(v) in (int,float) and math.isfinite(v)
def ptr(v):
    p=int(v,0) if isinstance(v,str) else v
    require(type(p) is int and 0x10000<=p<0x7fffffffffff,'Invalid pose pointer');return p

def admit_stream(raw,capture_id,pawn,clock):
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
    require(type(r.get('server_tick')) is int and r['server_tick']==clock['client_tick']==a.get('stop_after_server_tick')==b.get('stop_after_server_tick'),'Actual callback native cursor/cutoff differs')
    bits=struct.unpack('<I',struct.pack('<f',clock['client_time']))[0];require(r.get('demo_time_f32_bits')==f'0x{bits:08x}','Callback native time bits differ')
    require(type(r.get('frame_id')) is int and r['frame_id']>=0,'Callback frame unavailable')
    n=r.get('bone_count');require(type(n) is int and 0<n<=256 and type(r.get('output_count')) is int and r.get('output_count')==n and r.get('incomplete') is False,'Bone/output/incomplete fields differ')
    mats=r.get('transforms');mask=r.get('valid_mask');require(type(mats) is list and len(mats)==n and type(mask) is list and len(mask)==(n+31)//32,'Bone arrays differ')
    require(all(type(x) is int and 0<=x<=0xffffffff for x in mask),'Bad validity words')
    require(all(type(x) is list and len(x)==12 and all(number(v) for v in x) for x in mats),'Bad/nonfinite transform')
    valid=[i for i in range(n) if mask[i//32]&(1<<(i%32))]
    return {'raw_sha256':hashlib.sha256(raw).hexdigest().upper(),'capture_id':capture_id,'row':r,'valid_bones':valid,'all_bones_valid':len(valid)==n,'full_handle':handle,'scope':'exact target post-original/pre-renderer matrix row only','GPU_visibility':'unproven'}

def seam_pair(a,b):
    x,y=a['row'],b['row'];require(x['entity_handle']==y['entity_handle'] and x['scene']==y['scene'] and x['model']==y['model'] and x['bone_order_sha256']==y['bone_order_sha256'] and x['bone_count']==y['bone_count'],'Seam entity/scene/model/bone order changed')
    shared=sorted(set(a['valid_bones'])&set(b['valid_bones']));require(shared,'No shared valid bones')
    distances=[];linear=[]
    for i in shared:
        p,q=x['transforms'][i],y['transforms'][i];distances.append(math.sqrt(sum((p[j]-q[j])**2 for j in (3,7,11))));linear.append(math.sqrt(sum((p[j]-q[j])**2 for j in (0,1,2,4,5,6,8,9,10))))
    return {'shared_valid_bones':shared,'translation_distance_per_bone':distances,'translation_max':max(distances),'translation_rms':math.sqrt(sum(v*v for v in distances)/len(distances)),'linear3x3_frobenius_delta_per_bone':linear,'callback_frames':[x['frame_id'],y['frame_id']],'native_ticks':[x['server_tick'],y['server_tick']],'partial_validity_mask_preserved':True,'rotation_angle_claim':False,'continuity_acceptance':False,'limit':'Measured adjacent native callback deltas; no arbitrary continuity threshold or simultaneous ten-actor/GPU claim.'}
