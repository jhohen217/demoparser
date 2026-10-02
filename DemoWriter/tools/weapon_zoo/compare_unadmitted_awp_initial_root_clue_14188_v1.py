"""Compare an unadmitted initial AWP cache root with a qualified candidate root.

This is a numeric lead only.  The reference side's full-cache read failed its
fresh pointer/count/mask check, so this tool never grants cache or weapon
qualification.  It performs no fitting or renderer correction.
"""
from __future__ import annotations
import argparse, hashlib, json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / '.scratch/paired-evaluated-pose-cache-v4/reference-b3fe/full-five-cache.json.failure.json'
CANDIDATE = ROOT / '.scratch/paired-evaluated-pose-cache-v4/candidate-6b61/full-five-cache.json'
MANIFEST = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/attachment-model-orders-14188-awp-defaultct-v1.json'
PLAN = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/paired-evaluated-pose-cache-v4-plan.json'
RESULT = ROOT / '.scratch/paired-evaluated-pose-cache-v4/result.json'
REFERENCE_CONTRACT = ROOT / '.scratch/paired-evaluated-pose-cache-v4/reference-b3fe-cache-contract.json'
CANDIDATE_CONTRACT = ROOT / '.scratch/paired-evaluated-pose-cache-v4/candidate-6b61-cache-contract.json'
EXPECTED = {
    str(REFERENCE): 'E83B3FB43B8F343EF01F74B28ACD048A4E4F837BA22354ED70376AF1B5662387',
    str(CANDIDATE): '6C2F189CAC8DB2ED9C61EDABE0747BFA37FAE4DEB827211DDA07CE89648C373D',
    str(MANIFEST): '310F26CCDEFF97880DC06310F57D58E2ADD58D1497A2C87C41ABA158CA622513',
    str(PLAN): '0632D6867E379A1A66995364466E90EA0E85F40C9AD3DFB342F1125CE511916F',
    str(RESULT): '73AD969183885721DC652A0291A88618E402642927BE12962FC5DE72847724E3',
    str(REFERENCE_CONTRACT): 'A8661FBEAE2CDC629CE90ED00CD86F188948C97B54BBA3410B7571F5EC9F0461',
    str(CANDIDATE_CONTRACT): 'CB5B0D260662531D3EA6908C3AB87170B33377E81B67331F104DDBF303AAE2D4',
}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def matrix_ok(m):
    return type(m) is list and len(m) == 12 and all(type(v) in (int, float) and math.isfinite(v) for v in m)

def affine_inverse(m):
    require(matrix_ok(m), 'Malformed/nonfinite 3x4 affine matrix')
    a,b,c,tx,d,e,f,ty,g,h,i,tz=m
    det=a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g)
    require(math.isfinite(det) and abs(det)>1e-15, 'Singular affine linear part')
    q=1.0/det
    r00=(e*i-f*h)*q; r01=(c*h-b*i)*q; r02=(b*f-c*e)*q
    r10=(f*g-d*i)*q; r11=(a*i-c*g)*q; r12=(c*d-a*f)*q
    r20=(d*h-e*g)*q; r21=(b*g-a*h)*q; r22=(a*e-b*d)*q
    return [r00,r01,r02,-(r00*tx+r01*ty+r02*tz),
            r10,r11,r12,-(r10*tx+r11*ty+r12*tz),
            r20,r21,r22,-(r20*tx+r21*ty+r22*tz)]

def multiply(a,b):
    require(matrix_ok(a) and matrix_ok(b), 'Malformed matrix in affine composition')
    out=[]
    for row in range(3):
        for col in range(3):
            out.append(sum(a[row*4+k]*b[k*4+col] for k in range(3)))
        out.append(sum(a[row*4+k]*b[k*4+3] for k in range(3))+a[row*4+3])
    return out

def metrics(a,b):
    linear=(0,1,2,4,5,6,8,9,10); pos=(3,7,11)
    return {'translation_delta':math.dist([a[i] for i in pos],[b[i] for i in pos]),
            'linear_frobenius_delta':math.sqrt(sum((a[i]-b[i])**2 for i in linear)),
            'max_component_delta':max(abs(x-y) for x,y in zip(a,b))}

def run(output):
    for path,digest in EXPECTED.items():
        require(Path(path).is_file() and sha(path)==digest, 'Pinned input changed: '+path)
    source=load(REFERENCE); candidate=load(CANDIDATE); manifest=load(MANIFEST)
    pair=load(RESULT); plan=load(PLAN)
    ref_contract=load(REFERENCE_CONTRACT); cand_contract=load(CANDIDATE_CONTRACT)
    require(pair.get('schema')=='owned-paired-evaluated-pose-cache-run.14188.v1'
            and pair.get('acceptance') is False and pair.get('physical_acceptance') is False
            and pair.get('plan_sha256')==EXPECTED[str(PLAN)], 'Pair result/plan lineage differs')
    ref_case, cand_case=pair.get('cases',[])
    require(ref_case['case']['label']=='reference-b3fe' and ref_case['case']['public_tick']==6988
            and ref_case['full_cache_status']=='rejected'
            and ref_case['full_cache_failure']['path']==str(REFERENCE.resolve())
            and cand_case['case']['label']=='candidate-6b61' and cand_case['case']['public_tick']==1549
            and cand_case['full_cache_status']=='passed-diagnostic'
            and cand_case['full_cache']['path']==str(CANDIDATE.resolve()),
            'Source failure/candidate cache are not the exact paired result artifacts')
    require(plan.get('schema')=='owned-paired-evaluated-pose-cache-plan.14188.v1'
            and len(plan.get('cases',[]))==2, 'Pinned pair plan shape differs')
    require(ref_contract.get('phase')==cand_contract.get('phase')=='evaluated-cache-pre-render-correction'
            and ref_contract.get('public_tick')==6988 and cand_contract.get('public_tick')==1549,
            'Case contracts do not establish the same pre-render cache phase at the paired ticks')
    require(source.get('schema')=='owned-evaluated-pose-cache-failure.14188.v1'
            and source.get('measurement_unadmitted') is True and source.get('acceptance') is False,
            'Reference is not the retained unadmitted cache failure')
    require(source.get('error')=={'type':'ValueError','message':'Cache pointer/count/mask changed'},
            'Reference failure cause differs')
    ev=source.get('evaluated_cache_evidence',{})
    require(ev.get('count')==7 and ev.get('required_indices')==[0]
            and type(ev.get('transforms')) is dict and matrix_ok(ev['transforms'].get('0')),
            'Unadmitted reference initial AWP root is absent')
    require(ev.get('valid_mask_raw_hex')=='3f000000', 'Reference root-validity bits differ')
    body_ev=source['evaluated_pose_cache_evidence']['body_cache']
    require(body_ev.get('count')==94 and body_ev.get('all_bones_valid') is True,
            'Same-failure-pass body cache is not a complete initial 94-bone sample')
    case=candidate.get('engine_pause_two_pass',{})
    require(candidate.get('schema')=='owned-evaluated-pose-cache.14188.v1'
            and candidate.get('phase')=='evaluated-cache-pre-render-correction'
            and candidate.get('two_pass_equal') is True and candidate.get('acceptance') is False,
            'Candidate is not the retained strict two-pass diagnostic')
    before=case.get('before',{}); after=case.get('after',{})
    src_awp=source['evaluated_pose_cache_evidence']['weapons'][0]
    require(src_awp['expected']['item_definition_index']==9
            and src_awp['expected']['model']=='weapons/models/awp/weapon_snip_awp.vmdl',
            'Reference failure is not the expected AWP root')
    ca=[w for w in before.get('weapons',[]) if w.get('expected',{}).get('item_definition_index')==9]
    cb=[w for w in after.get('weapons',[]) if w.get('expected',{}).get('item_definition_index')==9]
    require(len(ca)==len(cb)==1, 'Candidate AWP root missing or ambiguous')
    require(ca[0]['expected']==cb[0]['expected'] and ca[0]['before']==ca[0]['after']
            and cb[0]['before']==cb[0]['after'], 'Candidate AWP identity changed around cache reads')
    require(ca[0]['expected']['model']==src_awp['expected']['model']
            and ca[0]['expected']['item_definition_index']==9
            and ca[0]['expected']['subclass_id']==src_awp['expected']['subclass_id'],
            'Candidate and reference AWP model/item/subclass differ')
    cand_root=ca[0]['cache']['transforms'].get('0')
    require(matrix_ok(cand_root), 'Candidate full-cache AWP root is absent')
    ref_root=ev['transforms']['0']
    source_body=body_ev['transforms']
    cand_body=before.get('body_cache',{}).get('transforms',{})
    require(len(source_body)==len(cand_body)==94, 'A 94-entry same-case body sample is required')
    sas=next((x for x in manifest['models'] if x['model']=='agents/models/ctm_sas/ctm_sas.vmdl'),None)
    require(sas is not None and len(sas['names'])==94 and sas['names'][0]=='root_motion',
            'Pinned SAS bone-order manifest missing')
    jiggle=[i for i,n in enumerate(sas['names']) if n=='jiggle_primary']
    require(len(jiggle)==1, 'SAS jiggle_primary index absent/ambiguous')
    j=str(jiggle[0]); require(j in source_body and j in cand_body, 'Same-pass jiggle_primary matrix missing')
    ref_local=multiply(affine_inverse(source_body[j]),ref_root)
    cand_local=multiply(affine_inverse(cand_body[j]),cand_root)
    out=Path(output)
    require(out.is_absolute() and not out.exists(), 'Output must be a new absolute path')
    out.parent.mkdir(parents=True,exist_ok=True)
    report={'schema':'unadmitted-awp-root-clue.14188.v1','measurement_unadmitted':True,
        'acceptance':False,'weapons_qualified':False,'physical_visibility':False,
        'interpretation':'Numeric diagnostic only. Reference is the initial AWP cache entry from a failed full-cache attempt; its fresh pointer/count/mask check failed. The candidate root is from a strict two-pass full-cache result. No parity/fix/acceptance inference follows.',
        'phase':'evaluated-cache-pre-render-correction','public_ticks':[6988,1549],
        'case_contracts':[{'path':str(REFERENCE_CONTRACT.resolve()),'sha256':sha(REFERENCE_CONTRACT)},
            {'path':str(CANDIDATE_CONTRACT.resolve()),'sha256':sha(CANDIDATE_CONTRACT)}],
        'source_reference':{'path':str(REFERENCE.resolve()),'sha256':sha(REFERENCE),
            'cache_attempt_error':source['error'],'root_valid_bit':True,
            'initial_valid_mask_hex':ev['valid_mask_raw_hex'],'fresh_pointer_count_mask_check_passed':False},
        'candidate':{'path':str(CANDIDATE.resolve()),'sha256':sha(CANDIDATE),
            'two_pass_equal':True,'acceptance':False},
        'body_bone_manifest':{'path':str(MANIFEST.resolve()),'sha256':sha(MANIFEST),
            'model':sas['model'],'bone_order_sha256':sas['bone_order_sha256'],
            'jiggle_primary_index':jiggle[0]},
        'awp_identity':{'item_definition_index':9,'subclass_id':src_awp['expected']['subclass_id'],
            'model':src_awp['expected']['model'],'source_native_handle':src_awp['expected']['full_handle'],
            'candidate_native_handle':ca[0]['expected']['full_handle'],
            'handles_are_case_local_and_not_equated':True},
        'absolute_world_root':{'unadmitted_reference_initial':ref_root,'candidate_two_pass':cand_root,
            'candidate_minus_reference_translation':[cand_root[i]-ref_root[i] for i in (3,7,11)],
            'error_metrics':metrics(ref_root,cand_root)},
        'root_relative_to_jiggle_primary':{'formula':'inverse(body jiggle_primary 3x4) * weapon-root 3x4; row-major affine matrices; no alignment/fitting',
            'unadmitted_reference_initial':ref_local,'candidate_two_pass':cand_local,
            'candidate_minus_reference_translation':[cand_local[i]-ref_local[i] for i in (3,7,11)],
            'error_metrics':metrics(ref_local,cand_local)},
        'inputs':{p:d for p,d in EXPECTED.items()},
        'scope_note':'The source body transforms come from the same failed reference pass and were complete/valid in that pass, but the reference weapon cache as a whole remains unadmitted. This is not a valid post-operands read or a weapon qualification.'}
    with out.open('x',encoding='utf-8') as f: json.dump(report,f,indent=2,allow_nan=False); f.write('\n')
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    r=run(p.parse_args().out)
    print(json.dumps({'schema':r['schema'],'measurement_unadmitted':True,
        'absolute_error':r['absolute_world_root']['error_metrics'],
        'root_relative_error':r['root_relative_to_jiggle_primary']['error_metrics']},indent=2))

if __name__=='__main__': main()
