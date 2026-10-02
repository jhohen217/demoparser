"""Compare measured named matrices from a genuine SAS/AWP control and candidate.

This is descriptive only. It compares recorded world matrices and the audit's
already-computed body-anchor-relative matrices; it never infers local pose,
hand attachment, visibility, or acceptance.
"""
import argparse, hashlib, json, math
from pathlib import Path

BODY_NAMES = ('root_motion', 'wpn', 'jiggle_primary')
AWP_MODEL = 'weapons/models/awp/weapon_snip_awp.vmdl'
BODY_MODEL = 'agents/models/ctm_sas/ctm_sas.vmdl'

def _unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError('Duplicate JSON key: '+k)
        out[k]=v
    return out

def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=_unique,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError('Non-finite JSON constant '+x)))

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok: raise ValueError(msg)

def matrix(value,label):
    require(type(value) is list and len(value)==3 and all(type(row) is list and len(row)==4 for row in value),label+' must be 3x4')
    require(all(type(x) in (int,float) and math.isfinite(float(x)) for row in value for x in row),label+' contains a non-finite/non-number value')
    return [[float(x) for x in row] for row in value]

def delta(a,b): return [[b[r][c]-a[r][c] for c in range(4)] for r in range(3)]

def select_group(receipt,plan, label, tick, actor_index):
    require(receipt.get('closed') is True and receipt.get('measurement_complete') is True,
            'Both graceful closure and complete measurements are required')
    require(receipt.get('acceptance') is False and receipt.get('strict_pose_phase_qualified') is not True,
            'Input must remain a non-acceptance diagnostic')
    require(not receipt.get('failure') and not receipt.get('cleanup_failure'), 'Run contains failure/cleanup failure')
    require(receipt.get('candidate_sha256','').upper()==plan.get('candidate_sha256','').upper(), 'Receipt/plan DEM hash differs')
    rows=[x for x in receipt.get('measurements',[]) if x.get('label')==label and x.get('public_tick')==tick and x.get('target_index')==actor_index]
    require(len(rows)==2 and sorted(x.get('repeat') for x in rows)==[0,1], 'Expected exactly two held repeats for the requested actor/tick')
    for g in rows:
        require(g.get('body_model')==BODY_MODEL,'Expected current SAS body model')
        require(set(g.get('named_body_bones',[]))==set(BODY_NAMES),'Body anchor set differs')
        require(g.get('physical_attachment_acceptance') is False and g.get('GPU_visibility')=='unproven',
                'Input overstates physical/GPU qualification')
        for k in BODY_NAMES:
            matrix(g['named_body_bone_world_before'][k], 'body before '+k)
            matrix(g['named_body_bone_world_after'][k], 'body after '+k)
        awps=[w for w in g.get('weapons',[]) if w.get('econ_identity',{}).get('item_definition_index')==9]
        require(len(awps)==1,'Expected one recorded item-9 AWP row in the measurement group')
        w=awps[0]
        require(w.get('model')==AWP_MODEL and w.get('named_root')=='weapon','AWP model or named root differs')
        require(w.get('econ_identity',{}).get('subclass_id')==2473296462,'AWP subclass differs')
        require(type(w.get('full_handle')) is int and type(w['full_handle']) is not bool,'AWP handle missing/untyped')
        matrix(w.get('root_world_3x4'),'AWP weapon-root world transform')
        for scope in ('relative_to_named_body_bone_before','relative_to_named_body_bone_after'):
            for k in BODY_NAMES: matrix(w.get(scope,{}).get(k),scope+' '+k)
        require(w.get('classification')=='numeric named-bone relation only; no hand/holster correctness claim',
                'AWP row classification is broader than numeric measurement')
    return sorted(rows,key=lambda x:x['repeat'])

def compare(reference_path,reference_plan_path,candidate_path,candidate_plan_path):
    ref=load_json(reference_path);rplan=load_json(reference_plan_path)
    cand=load_json(candidate_path);cplan=load_json(candidate_plan_path)
    require(rplan.get('source_kind')=='genuine_recording_diagnostic' and rplan.get('kind')=='diagnostic',
            'Reference plan is not the genuine-recording diagnostic scope')
    require(cplan.get('source_kind')=='standard' and cplan.get('kind')=='diagnostic',
            'Candidate plan is not standard diagnostic scope')
    rr=select_group(ref,rplan,'AwpSasRef1300',1300,421)
    cr=select_group(cand,cplan,'Awp326Direct1549',1549,326)
    result=[]
    for a,b in zip(rr,cr):
        awp_a=next(w for w in a['weapons'] if w['econ_identity']['item_definition_index']==9)
        awp_b=next(w for w in b['weapons'] if w['econ_identity']['item_definition_index']==9)
        item={'repeat':a['repeat'],'reference':{'public_tick':1300,'target_index':421,'full_handle':awp_a['full_handle']},
              'candidate':{'public_tick':1549,'target_index':326,'full_handle':awp_b['full_handle']},
              'body_world':{},'awp_weapon_root_world':{},'awp_root_relative_to_body_anchor':{},
              'identity_namespace_note':'Full handles are recorded per run and are not compared across runs.'}
        for bone in BODY_NAMES:
            refb=matrix(a['named_body_bone_world_after'][bone],'reference body '+bone)
            candb=matrix(b['named_body_bone_world_after'][bone],'candidate body '+bone)
            item['body_world'][bone]={'reference_3x4':refb,'candidate_3x4':candb,'candidate_minus_reference_3x4':delta(refb,candb)}
            for stage in ('before','after'):
                key='relative_to_named_body_bone_'+stage
                ra=matrix(awp_a[key][bone],'reference AWP relative '+stage+' '+bone)
                cb=matrix(awp_b[key][bone],'candidate AWP relative '+stage+' '+bone)
                item['awp_root_relative_to_body_anchor'].setdefault(bone,{})[stage]={
                    'reference_3x4':ra,'candidate_3x4':cb,'candidate_minus_reference_3x4':delta(ra,cb)}
        wa=matrix(awp_a['root_world_3x4'],'reference AWP root')
        wb=matrix(awp_b['root_world_3x4'],'candidate AWP root')
        item['awp_weapon_root_world']={'reference_3x4':wa,'candidate_3x4':wb,'candidate_minus_reference_3x4':delta(wa,wb)}
        item['limits']='World transforms and body-anchor-relative root transforms are reported separately. This is not a local skeleton-pose comparison.'
        result.append(item)
    return {'schema':'named-awp-control-candidate-matrix-comparison.14188.v1',
      'inputs':{'reference_receipt':str(Path(reference_path).resolve()),'reference_receipt_sha256':sha(reference_path),
        'reference_plan':str(Path(reference_plan_path).resolve()),'reference_plan_sha256':sha(reference_plan_path),
        'candidate_receipt':str(Path(candidate_path).resolve()),'candidate_receipt_sha256':sha(candidate_path),
        'candidate_plan':str(Path(candidate_plan_path).resolve()),'candidate_plan_sha256':sha(candidate_plan_path)},
      'comparisons':result,'local_skeleton_pose_compared':False,'physical_attachment_acceptance':False,
      'GPU_visibility':'unproven','acceptance':False,
      'scope':'Descriptive CPU comparison of measured native post-original matrices; no timing equivalence, local-pose, hand/holster, or visibility claim.'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--reference-receipt',type=Path,required=True);p.add_argument('--reference-plan',type=Path,required=True)
    p.add_argument('--candidate-receipt',type=Path,required=True);p.add_argument('--candidate-plan',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    result=compare(a.reference_receipt,a.reference_plan,a.candidate_receipt,a.candidate_plan)
    payload=json.dumps(result,indent=2,allow_nan=False)+'\n'
    if a.output.exists():raise FileExistsError('Refusing to overwrite comparison report')
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(payload,encoding='utf-8')
    print(json.dumps({'output':str(a.output.resolve()),'sha256':sha(a.output),'acceptance':False}))
if __name__=='__main__':main()
