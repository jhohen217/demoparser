"""Pure named attachment/recorded weapon-root measurements. No proximity classifier."""
import hashlib,json,math
from pathlib import Path
HERE=Path(__file__).resolve().parent
NAMES=['weapon','weapon_hand_r','primary','pistol','knife']
def require(ok,message):
    if not ok:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def finite(x):return type(x) in (int,float) and math.isfinite(x)
def matrix(values):
    require(type(values) is list and len(values)==12 and all(finite(x) for x in values),'Nonfinite or malformed matrix');return values
def attachment_matrix(row):
    require(type(row) is dict and type(row.get('position')) is list and len(row['position'])==3 and type(row.get('quaternion_wxyz')) is list and len(row['quaternion_wxyz'])==4,'Malformed named attachment')
    require(all(finite(x) for x in row['position']+row['quaternion_wxyz']),'Nonfinite named attachment')
    w,x,y,z=row['quaternion_wxyz'];n=math.sqrt(w*w+x*x+y*y+z*z);require(n>0,'Zero quaternion');w,x,y,z=[v/n for v in [w,x,y,z]];p=row['position']
    return [1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),p[0],2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),p[1],2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y),p[2]]
def relative(a,b):
    a,b=matrix(a),matrix(b);v=[a[i] for i in (0,1,2,4,5,6,8,9,10)];x,y,z,u,vv,w,p,q,r=v
    det=x*(vv*r-w*q)-y*(u*r-w*p)+z*(u*q-vv*p);require(math.isfinite(det) and det!=0,'Singular anchor matrix')
    inv=[(vv*r-w*q)/det,(z*q-y*r)/det,(y*w-z*vv)/det,(w*p-u*r)/det,(x*r-z*p)/det,(z*u-x*w)/det,(u*q-vv*p)/det,(y*p-x*q)/det,(x*vv-y*u)/det]
    out=[]
    for i in range(3):
        out.extend(sum(inv[i*3+k]*b[k*4+j] for k in range(3)) for j in range(3))
        out.append(sum(inv[i*3+k]*(b[k*4+3]-a[k*4+3]) for k in range(3)))
    return matrix(out)
def delta(a,b):
    matrix(a);matrix(b)
    return {'translation_distance':math.sqrt(sum((a[i]-b[i])**2 for i in [3,7,11])),'linear3x3_frobenius':math.sqrt(sum((a[i]-b[i])**2 for i in [0,1,2,4,5,6,8,9,10]))}
def models(path=HERE/'attachment-model-orders-14188-v2.json'):
    r=json.loads(Path(path).read_text());require(r['schema']=='attachment-model-orders.14188.v1','Wrong model proof')
    for p,h in r['pins'].items():require(sha(p)==h,'Asset source changed: '+p)
    report=json.loads(next(Path(p).read_text() for p in r['pins'] if Path(p).name=='report.json'))
    require(sha(report['inputs']['vpk']['path'])==report['inputs']['vpk']['sha256'],'Installed current asset directory changed')
    return r['models']
def named_bone(pose,model_name,name,manifest):
    matches=[m for m in manifest if m['model']==model_name];require(len(matches)==1,'Model not in current exact asset proof')
    m=matches[0];require(pose['bone_order_sha256'].lower()==m['bone_order_sha256'] and pose['bone_count']==len(m['names']),'Live model bone order differs from exact asset')
    require(m['names'].count(name)==1,'Named bone is not unique');i=m['names'].index(name)
    require(pose['valid_mask'][i//32]&(1<<(i%32)),'Named bone invalid');return matrix(pose['transforms'][i])
def parse_named_reply(text,token,handle,active):
    prefix='ATTACHMENT_V1_'+token+' '
    rows=[line[line.index(prefix)+len(prefix):] for line in text.splitlines() if prefix in line]
    require(len(rows)==1,'Named attachment reply missing/duplicated');r=json.loads(rows[0]);require(type(r) is dict and r.get('pawn_full_handle')==handle and r.get('active_full_handle')==active,'Named attachment pawn/active identity differs')
    require(set(r.get('attachments',{}))==set(NAMES),'Named attachment set differs')
    require(r['attachments']['weapon'] is not None,'Animated weapon attachment unavailable')
    for n,v in r['attachments'].items():
        if v is not None:attachment_matrix(v)
    return r
def script(index,handle,active,token):
    require(all(type(v) is int and 0<v<=0xffffffff for v in [handle,active]) and type(index) is int and handle&0x7fff==index,'Unsafe native identity')
    require(len(token)==32 and all(c in '0123456789abcdef' for c in token),'Unsafe marker')
    # Read-only calls only; no onFrame registration, camera change or entity write.
    return '(function(){"use strict"; const e=mirv.getEntityFromIndex('+str(index)+'); if(!e||!e.isValid()) throw Error("pawn unavailable"); const ch=e.getPlayerControllerHandle()>>>0; if(ch===0||ch>=4294967294) throw Error("controller unavailable"); const c=mirv.getEntityFromIndex(mirv.getHandleEntryIndex(ch)); if(!c||!c.isValid()) throw Error("controller unavailable"); const r={pawn_full_handle:c.getPlayerPawnHandle()>>>0,controller_full_handle_observed:ch,active_full_handle:e.getActiveWeaponHandle()>>>0,class_name:e.getClassName(),attachments:{}}; if(r.pawn_full_handle!=='+str(handle)+'||r.active_full_handle!=='+str(active)+') throw Error("identity changed"); for(const n of '+json.dumps(NAMES)+'){const a=e.getAttachment(n); r.attachments[n]=a?{position:[a.position.x,a.position.y,a.position.z],quaternion_wxyz:[a.angles.w,a.angles.x,a.angles.y,a.angles.z]}:null;} mirv.message('+json.dumps('ATTACHMENT_V1_'+token+' ')+'+JSON.stringify(r)+"\\n");})();\n'
def audit_group(body_before,body_after,body_model,weapons,named_before,named_after,manifest):
    b0,b1=body_before['row'],body_after['row'];require(b0['entity_handle']==b1['entity_handle'] and b0['model']==b1['model'] and b0['server_tick']==b1['server_tick'] and b0['demo_time_f32_bits']==b1['demo_time_f32_bits'],'Body matrix bracket changed identity/model/cursor')
    require(named_before['pawn_full_handle']==named_after['pawn_full_handle']==b0['entity_handle'] and named_before['active_full_handle']==named_after['active_full_handle'],'Named API identity bracket changed')
    anchors0={n:attachment_matrix(v) for n,v in named_before['attachments'].items() if v is not None};anchors1={n:attachment_matrix(v) for n,v in named_after['attachments'].items() if v is not None}
    require(set(anchors0)==set(anchors1),'Named attachment availability changed')
    wpn0=named_bone(b0,body_model,'wpn',manifest);wpn1=named_bone(b1,body_model,'wpn',manifest)
    rows=[]
    for w in weapons:
        p=w['pose']['row'];require(p['server_tick']==b0['server_tick'] and p['demo_time_f32_bits']==b0['demo_time_f32_bits'],'Weapon callback cursor differs')
        row={'full_handle':p['entity_handle'],'active':p['entity_handle']==named_before['active_full_handle'],'model':w['model'],'identity':w['identity'],'econ_identity':w['econ_identity'],'callback_frame':p['frame_id'],'classification':'unqualified','GPU_visibility':'unproven'}
        try:
            root=named_bone(p,w['model'],'weapon',manifest)
        except ValueError as ex:row['unqualified_reason']=str(ex)
        else:
            row.update(named_root='weapon',root_world_3x4=root,relative_to_named_body_attachment={n:relative(a,root) for n,a in anchors0.items()},world_residual_to_each_named_attachment={n:delta(a,root) for n,a in anchors0.items()},relative_to_recorded_body_wpn=relative(wpn0,root),classification='exact named root measured; active/holster correctness needs same-model genuine control')
        rows.append(row)
    require(sum(r['active'] for r in rows)==1,'Exact active weapon capture missing or duplicated')
    return {'schema':'named-weapon-attachment-measurements.14188.v1','weapons':rows,'body_wpn_vs_named_weapon_API_before':delta(wpn0,anchors0['weapon']),'body_wpn_vs_named_weapon_API_after':delta(wpn1,anchors1['weapon']),'body_pose_bracket_delta':delta(wpn0,wpn1),'named_attachment_bracket_deltas':{n:delta(anchors0[n],anchors1[n]) for n in anchors0},'callback_frames':[b0['frame_id'],*[w['pose']['row']['frame_id'] for w in weapons],b1['frame_id']],'same_callback_frame':False,'closest_point_classifier':False,'physical_attachment_acceptance':False,'GPU_visibility':'unproven'}
def compare_control(control,candidate):
    result=[]
    for row in candidate['weapons']:
        refs=[r for r in control['weapons'] if r['model']==row['model'] and r['active']==row['active'] and r['econ_identity']==row['econ_identity'] and 'relative_to_named_body_attachment' in r]
        if not refs or 'relative_to_named_body_attachment' not in row:
            result.append({'full_handle':row['full_handle'],'qualified_control':False,'reason':'No exact model/econ/active-state control root'});continue
        result.append({'full_handle':row['full_handle'],'qualified_control':True,'relative_matrix_deltas_per_control':[ {n:delta(ref['relative_to_named_body_attachment'][n],m) for n,m in row['relative_to_named_body_attachment'].items() if n in ref['relative_to_named_body_attachment']} for ref in refs],'acceptance':False,'limit':'Numeric residuals only; no borrowed historical threshold or nearest-anchor choice.'})
    return result
