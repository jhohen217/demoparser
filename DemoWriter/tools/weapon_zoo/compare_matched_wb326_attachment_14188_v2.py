"""Closed-run matched matrix comparison V2; explicit candidate/reference cleanup addenda. No tolerance, nearest anchor or draw claim."""
from pathlib import Path
import argparse,copy,hashlib,importlib.util,json,math,sys
ROOT=Path('C:/demoparser/DemoWriter');HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
METRIC=HERE/'audit_named_weapon_root_only_14188_v1.py';METRIC_SHA='4ADD0B96732825ECD5E327204042A4AE3A793499D9CAC40015C28E30D38E0639'
MODEL=HERE/'attachment-model-orders-14188-awp-defaultct-v1.json'
MODEL_SHA='310F26CCDEFF97880DC06310F57D58E2ADD58D1497A2C87C41ABA158CA622513'
SAS='agents/models/ctm_sas/ctm_sas.vmdl';ANCHORS=('root_motion','wpn','jiggle_primary','hand_R','wpnPivot')
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(Path(p).resolve()),'sha256':sha(p)}
require(sha(METRIC)==METRIC_SHA,'Qualified root metric changed')
require(sha(MODEL)==MODEL_SHA,'Qualified model orders changed')
spec=importlib.util.spec_from_file_location('matched_matrix_metric',METRIC);metric=importlib.util.module_from_spec(spec);sys.modules[spec.name]=metric;spec.loader.exec_module(metric)
PARENT=Path(__file__).with_name('compare_matched_wb326_attachment_14188_v1.py')
require(sha(PARENT)=='7B15D1FCD6F9F515B48F2DD7A1E7DF66BD73640BA2978D1ED6375349280CFA97','Frozen comparator V1 changed')
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def summaries(values,names=None):
    require(values and all(type(v) in (float,int) and math.isfinite(v) for v in values),'Finite residuals required')
    ordered=sorted(values);return {'count':len(values),'rms':math.sqrt(sum(v*v for v in values)/len(values)),'p95_nearest_rank':ordered[math.ceil(.95*len(ordered))-1],'max':ordered[-1],'max_name':names[values.index(max(values))] if names else None}
def body_residual(a,b,names):
    require(len(a)==len(b)==len(names)==94,'Exact94 normalized bones required')
    delta=[metric.metric.delta(x,y) for x,y in zip(a,b)]
    return {'translation':summaries([d['translation_distance'] for d in delta],names),'linear3x3':summaries([d['linear3x3_frobenius'] for d in delta],names),'per_bone':{n:d for n,d in zip(names,delta)}}
def weapon_key(w):return (w['model'],w['bone_order_sha256'],w['identity']['rtti']['name'],w['econ_identity']['item_definition_index'],w['econ_identity']['subclass_id'],w['active'])

def observation(directory,stem,pins):
    path=directory/(stem+'-clock-observation.json');raw=directory/(stem+'.jsonl');p=read(path)
    require(sha(raw)==p['raw_sha256'].upper(),'Raw callback stream changed')
    samples=[x for x in [json.loads(line) for line in raw.read_text(encoding='utf-8').splitlines() if line.strip()] if x.get('kind')=='pose']
    require(len(samples)==1 and samples[0]==p['row'],'Observation differs from actual single raw callback')
    require(p.get('physical_acceptance') is False and p.get('continuity_acceptance') is False,'Observation scope differs')
    pins.extend([pin(path),pin(raw)]);return p

def safe_output(path):
    path=Path(path);resolved=path.resolve();require(not path.exists() and resolved.is_relative_to(ROOT/'.scratch'),'Create-new C scratch output required')
    for parent in (path.parent,*path.parents):
        if parent.exists():
            require(not parent.is_symlink() and not (getattr(parent.stat(),'st_file_attributes',0)&0x400),'Reparse output ancestor forbidden')
    require(path.parent.is_dir(),'Existing output parent required');return path

def recovered_closure(directory,receipt,receipt_sha,addendum_path,addendum_sha,pins):
    require(addendum_path is not None and addendum_sha is not None,'Explicit closure addendum/path hash required')
    addendum_path=Path(addendum_path);require(addendum_path.resolve().parent==directory.resolve(),'Closure addendum must belong to original run')
    require(sha(addendum_path)==addendum_sha.upper(),'Closure addendum changed');a=read(addendum_path)
    require(a.get('schema')=='attachment-owned-closure-addendum.v1' and a.get('original_receipt_sha256')==receipt_sha and a.get('original_receipt_preserved') is True and a.get('original_closed') is False and a.get('original_cleanup_failed') is True and a.get('recovered_closed') is True,'Exact original failed-cleanup ancestry required')
    require(receipt.get('closed') is False and receipt.get('failure') is None and receipt.get('finish_first_returncode')==1 and receipt.get('cleanup_failure')=={'type':'ValueError','message':'Original graceful passive helper finish failed; retained exit status preserved, separate exact-absence finish required'},'Only original graceful-finish failure may be recovered')
    owner=receipt['owner'];require(type(a.get('original_owned_exit_code')) is int and a['original_owned_exit_code']==receipt['owned_exit_code']==0,'Normal original owned exit required')
    require(a['owned_pid']==owner['cs2_pid'] and a['expected_process_start_utc_ticks']==owner['expected_process_start_utc_ticks'] and a['configuration_restored'] is True and a['finish_method']['method']=='already_absent' and a['finish_method']['pid']==owner['cs2_pid'],'Exact owned absence/configuration recovery differs')
    sp=directory/'session.json';require(sha(sp)==a['session_sha256'],'Recovered session changed');s=read(sp)
    require(s.get('cs2_pid') is None and s.get('cs2_exited') is True and s.get('lookat_restored') is True and s.get('pid_released')==owner['cs2_pid'] and s['owner_token']==owner['owner_token'] and s['expected_process_start_utc_ticks']==owner['expected_process_start_utc_ticks'] and s['finish_attempt']['method']=='already_absent' and s['finish_attempt']['pid']==owner['cs2_pid'],'Recovered original session ownership differs')
    cp=Path(a['post_host_census_path']);require(cp.resolve().parent==directory.resolve() and sha(cp)==a['post_host_census_sha256'],'Recovered full census changed');c=read(cp)
    require(c['schema']=='conversion-lane-read-only-census.14188.v2' and c['apps']==[] and c['ports']==[] and c['occupancy_and_known_baselines_clear'] is True and c['owner_cleanup_proved'] is False and c['latest_all_nvidia_provider_event']['record_id']==a['latest_driver_event']==76277 and c['port_scope']=='Local OR Remote ports 31339/31341/31402, ALL returned TCP states','Full unchanged current-event host clear required')
    require(len(c['baselines'])==3 and all(x['matches'] is True and x['observed_sha256']==x['expected_sha256'] for x in c['baselines']),'Exact configuration baselines required')
    pins.extend([pin(addendum_path),pin(sp),pin(cp)])
    require(len(a['protocol_archives'])==2,'Exact private protocol archives required')
    for archive in a['protocol_archives']:
        ap=Path(archive['destination']);require(ap.resolve().parent==directory.resolve() and sha(ap)==archive['sha256'] and ap.stat().st_size==archive['length'],'Private archived protocol changed');pins.append(pin(ap))
    return {'original_closed':False,'recovered_closed':True,'original_failure_retained':receipt['cleanup_failure'],'addendum':pin(addendum_path),'scope':'Exact owned normal-exit/configuration recovery only; original receipt unchanged.'}
def load_run(directory,plan_path,receipt_sha,expected_tick,expected_actor,manifest,closure_addendum=None,closure_sha=None):
    directory=Path(directory);plan=read(plan_path);receipt_path=directory/'attachment-validation-receipt.json';r=read(receipt_path)
    require(sha(receipt_path)==receipt_sha,'Closed receipt changed')
    require(Path(plan['output']).resolve()==directory.resolve() and r['plan_sha256']==sha(plan_path),'Run/plan binding differs')
    require(r.get('measurement_complete') is True and type(r.get('owned_exit_code')) is int and r['owned_exit_code']==0 and r.get('failure') is None,'Normal owned exit and complete diagnostic required')
    pins=[pin(receipt_path),pin(plan_path)]
    if closure_addendum is None:
        require(r.get('closed') is True and r.get('post_host_clear') is True,'Normally closed complete diagnostic required')
        closure={'original_closed':True,'recovered_closed':False}
    else:closure=recovered_closure(directory,r,receipt_sha,closure_addendum,closure_sha,pins)
    require(r['pins']==plan['pins'] and all(sha(p)==h for p,h in r['pins'].items()),'Closed run source/input pins changed')
    require(plan['kind']=='diagnostic' and plan['images_requested'] is False and plan['acceptance'] is False,'Diagnostic/no-image scope required')
    groups=r['measurements'];require(len(groups)==2 and {g['repeat'] for g in groups}=={0,1},'Exactly two held repeats required')
    body=next(m for m in manifest if m['model']==SAS);require(len(body['names'])==94,'Exact current SAS94 order required')
    out=[]
    for g in sorted(groups,key=lambda x:x['repeat']):
        require(g['public_tick']==expected_tick and g['target_index']==expected_actor and g['body_model']==SAS and g['body_bone_order_sha256']==body['bone_order_sha256'],'Exact run cursor/actor/body identity differs')
        label=g['label'];require(type(label) is str and label.isalnum() and len(label)<=40,'Unsafe measurement label')
        stem=label+'-r'+str(g['repeat']);gp=directory/(stem+'-measurements.json');require(read(gp)==g,'Stored metric and terminal receipt differ');pins.append(pin(gp))
        poses=[];normalized=[];anchors=[]
        for side in ('before','after'):
            p=observation(directory,stem+'-body-'+side,pins);row=p['row']
            require(p['all_bones_valid'] is True and row['bone_count']==94 and row['output_count']==94 and row['bone_order_sha256']==body['bone_order_sha256'],'Full94 body observation required')
            require(row['server_tick']==g['callback_native_tick'] and row['demo_time_f32_bits']==g['callback_time_f32_bits'],'Body callback group clock differs')
            for i in range(94):require(row['valid_mask'][i//32]&(1<<(i%32)),'Invalid required body bone');metric.metric.matrix(row['transforms'][i])
            root=metric.metric.named_bone(row,SAS,'root_motion',manifest)
            normalized.append([metric.metric.relative(root,x) for x in row['transforms']])
            anchors.append({name:metric.metric.named_bone(row,SAS,name,manifest) for name in ANCHORS});poses.append(row)
        require(poses[0]['entity_index']==expected_actor and poses[1]['entity_index']==expected_actor,'Body callback actor differs')
        require(poses[0]['entity_handle']==poses[1]['entity_handle'],'Body full generation changed across bracket')
        weapons={};original_weapons=[]
        for weapon_index,w in enumerate(g['weapons']):
            observed=observation(directory,stem+'-weapon-'+str(weapon_index),pins)
            metric.qualify_capture(observed,{'presentation':{'scene_model_name':w['model']}},manifest)
            original_weapons.append({'pose':observed,'identity':w['identity'],'econ_identity':w['econ_identity'],'model':w['model']})
            key=weapon_key(w);require(key not in weapons,'Duplicate weapon geometry/active role')
            root=metric.metric.matrix(w['root_world_3x4']);order=next(m for m in manifest if m['model']==w['model']);idx=order['names'].index('weapon')
            require(w['bone_order_sha256']==order['bone_order_sha256'] and w['valid_mask_words_u32'][idx//32]&(1<<(idx%32)),'Required exact named weapon root is invalid')
            weapons[key]={'relative':[{n:metric.metric.relative(anchor,root) for n,anchor in a.items()} for a in anchors],
                'full_handle':w['full_handle'],'all_bones_valid_original':w['all_bones_valid_original'],'valid_mask_words_u32':w['valid_mask_words_u32'],'bone_count':w['bone_count'],'invalid_bone_indices':w['invalid_bone_indices'],'invalid_bone_names':w['invalid_bone_names']}
        require(len(weapons)==5 and sum(k[-1] for k in weapons)==1,'Five distinct owned geometries/one active required')
        body_observations=[observation(directory,stem+'-body-'+side,[]) for side in ('before','after')]
        active=next(w['full_handle'] for w in g['weapons'] if w['active'])
        reproduced=metric.audit_group(*body_observations,SAS,original_weapons,active,manifest)
        require(all(g.get(k)==v for k,v in reproduced.items()),'Original root-only group reproduction differs')
        out.append({'repeat':g['repeat'],'public_tick':g['public_tick'],'callback_tick':g['callback_native_tick'],'callback_time_bits':g['callback_time_f32_bits'],'body_normalized':normalized,'weapons':weapons})
    return out,body['names'],pins,closure
def compare(left,right,names):
    pairs=[]
    for a in left:
        for b in right:
            require(set(a['weapons'])==set(b['weapons']),'Matched inventory/model/rig/subclass/active roles differ')
            body=[body_residual(x,y,names) for x in a['body_normalized'] for y in b['body_normalized']]
            weapons=[]
            for key in sorted(a['weapons']):
                x=a['weapons'][key];y=b['weapons'][key]
                weapons.append({'geometry':list(key),'left_full_handle':x['full_handle'],'right_full_handle':y['full_handle'],
                    'named_anchor_residuals':{n:[metric.metric.delta(p[n],q[n]) for p in x['relative'] for q in y['relative']] for n in ANCHORS},
                    'left_incomplete_weapon_skeleton':not x['all_bones_valid_original'],'right_incomplete_weapon_skeleton':not y['all_bones_valid_original'],
                    'left_valid_mask_words_u32':x['valid_mask_words_u32'],'right_valid_mask_words_u32':y['valid_mask_words_u32'],
                    'left_bone_count':x['bone_count'],'right_bone_count':y['bone_count'],
                    'left_invalid_bone_indices':x['invalid_bone_indices'],'right_invalid_bone_indices':y['invalid_bone_indices']})
            pairs.append({'left_repeat':a['repeat'],'right_repeat':b['repeat'],'body94_root_normalized_residuals':body,'weapons':weapons})
    return pairs
def main():
    p=argparse.ArgumentParser()
    for role in ('candidate','reference','baseline'):
        p.add_argument('--'+role+'-run',type=Path,required=True);p.add_argument('--'+role+'-plan',type=Path,required=True);p.add_argument('--'+role+'-receipt-sha256',required=True)
    for role in ('candidate','reference'):
        p.add_argument('--'+role+'-closure-addendum',type=Path);p.add_argument('--'+role+'-closure-addendum-sha256')
    p.add_argument('--out',type=Path,required=True);a=p.parse_args();safe_output(a.out)
    for role in ('candidate','reference'):
        require((getattr(a,role+'_closure_addendum') is None)==(getattr(a,role+'_closure_addendum_sha256') is None),'Closure addendum path/hash must be paired')
    manifest=metric.models(MODEL);runs={};closures={};pins=[pin(MODEL),pin(METRIC),pin(__file__),pin(PARENT)]
    for role,tick,actor in (('candidate',1549,326),('reference',6988,165),('baseline',1549,326)):
        rows,names,operands,closure=load_run(getattr(a,role+'_run'),getattr(a,role+'_plan'),getattr(a,role+'_receipt_sha256').upper(),tick,actor,manifest,getattr(a,role+'_closure_addendum') if role in ('candidate','reference') else None,getattr(a,role+'_closure_addendum_sha256') if role in ('candidate','reference') else None);runs[role]=rows;pins.extend(operands);closures[role]=closure
    result={'schema':'matched-wb326-numeric-comparison.14188.v2','source_pins':pins,'closure_proofs':closures,'candidate_vs_matched_reference':compare(runs['candidate'],runs['reference'],names),'baseline_vs_matched_reference':compare(runs['baseline'],runs['reference'],names),'candidate_vs_baseline':compare(runs['candidate'],runs['baseline'],names),
        'held_repeat_comparisons':{role:compare([v[0]],[v[1]],names) for role,v in runs.items()},'clock_domains':{role:[{'public_tick':r['public_tick'],'callback_tick':r['callback_tick'],'callback_time_bits':r['callback_time_bits']} for r in rows] for role,rows in runs.items()},
        'physical_acceptance':False,'GPU_visibility':'unproven','closest_anchor_classifier':False,'tolerance_applied':False,'scope':'Matched-state numeric residuals with exact five-weapon geometry identity and all94 body matrices; no universal tolerance, animation phase equivalence or draw visibility conclusion.'}
    with a.out.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps({'report':pin(a.out),'physical_acceptance':False}))
if __name__=='__main__':main()
