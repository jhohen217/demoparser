"""Independently check the completed source-motion diagnostic and its scope.

No captures, changes to historical evidence, cleanup or qualification occur.
The query inventory is a proposed retirement list, not deletion authority.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import numeric_evidence_destination_2000947_v1 as numeric
from .numeric_report_io_v3 import document


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--directory',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--query-retirement',type=Path)
    args=parser.parse_args(argv);root=args.directory
    er,execution=document(root/'execution.json');pr,policy=document(root/'policy.json');sr,summary=document(root/'summary.json');cr,cal=document(root/'calibration.json')
    io.require(execution['state']=='complete_retrospective_diagnostic'and len(execution['references'])==68 and
        execution['policy']==summary['policy']==cal['policy']==pr and execution['summary']==sr and execution['calibration']==cr,
        'One complete unchanged full-scope diagnostic required')
    for ref in policy['sources']+[policy['channel']['client'],policy['original_design'],policy['original_calibration']]+list(policy['retained_comparisons'].values()):
        io.require(io.pin(ref['path'])==ref,'Diagnostic source or original policy changed')
    counts=collections.Counter();queries=[];native_parents={};physical_z=collections.Counter();exact_failures=[]
    origin_refs=[e['origin_audit']for e in execution['references']]
    for mode in ('settled-control','landing-control','candidate'):
        rr,current=document(root/(mode+'.comparison.json'));old_ref,old=document(current['original_comparison']['path'])
        io.require(old_ref==current['original_comparison']and len(current['rows'])==len(old['rows']),'Complete historical comparison required')
        for a,b in zip(current['rows'],old['rows'],strict=True):
            for key in ('metrics','observer_time','exclusion','source_motion','source_kinematics','source_ground_context'):
                io.require(a.get(key)==b.get(key),'Historical metric, time, exclusion or source fact changed: '+key)
        origin_refs.append(current['origin_audit'])
    for ref in origin_refs:
        rr,origin=document(ref['path'])
        io.require(rr==ref and origin['source_origin_channel_qualified']and origin['source_motion_conditioning_qualified'],
            'Each full-window source/cache proof required')
        c=origin['counts']
        io.require(c['snapshot_checks']==c['snapshot_exact']and c['cache_checks']==c['cache_exact']and
            c['physical_xy_absolute_floor_compatible']==len(origin['rows'])==c['physical_root_checks'],
            'Every snapshot, cache and native-floor comparison required')
        counts.update(c);queries.extend(origin['catalog_proof']['temporary_queries']);native_parents[origin['observation']['sha256']]=origin['observation']
        for residual in origin['physical_xyz_mismatches']:physical_z[residual['difference'][2]]+=1
        for failure in origin['applied_planar_exact_refusals']:exact_failures.append(dict(origin_audit=ref,**failure))
    for ref in native_parents.values():io.require(numeric.pin(ref['path'])==ref,'Canonical native parent changed')
    failures=[]
    for version in (1,2):
        directory=io.SCRATCH/f'sampled-motion-full130-backtest-2000947-v{version}'
        _,policy_before=document(directory/'policy.json');_,run_before=document(directory/'execution.json')
        io.require(run_before['state']=='failed','Original failure must remain a failure')
        driver=directory/('driver-at-xyz-seal.py'if version==1 else'driver-at-planar-exact-seal.py')
        io.require(io.pin(driver)['sha256']==policy_before['producer']['sha256'],'Exact sealed historical driver required')
        expected,=[s for s in policy_before['sources']if s['path'].endswith('sampled_motion_seam_dataset_v1.py')]
        io.require(io.pin(directory/'dataset-at-seal.py')['sha256']==expected['sha256'],'Exact sealed historical dataset required')
        failures.append(dict(policy=io.pin(directory/'policy.json'),execution=io.pin(directory/'execution.json'),driver=io.pin(driver),dataset=io.pin(directory/'dataset-at-seal.py')))
        for path in directory.glob('*.origins.json'):
            _,origin=document(path);queries.extend(origin['catalog_proof']['temporary_queries'])
    initial=io.SCRATCH/'source-scene-origin-c5-2000947-v1.json'
    if initial.exists():
        _,origin=document(initial);queries.extend(origin['catalog_proof']['temporary_queries'])
    unique={q['path']:q for q in queries}
    retirement_ref=None;retired={}
    if args.query_retirement is not None:
        retirement_ref,retirement=document(args.query_retirement)
        previous_ref,previous=document(retirement['consistency']['path'])
        io.require(previous_ref['sha256']==retirement['consistency']['sha256']and previous['execution']==er and previous['summary']==sr,
            'Retirement must bind the exact earlier complete consistency audit')
        retired={ref['path']:ref for ref in retirement['removed']}
        io.require(retired=={ref['path']:ref for ref in previous['queries_to_retire']}and retired==unique,
            'Only the exact checked temporary-query set may be retired')
    for ref in unique.values():
        if ref['path']in retired:io.require(not Path(ref['path']).exists(),'A retired query unexpectedly reappeared')
        else:io.require(io.pin(ref['path'])==ref,'Temporary query changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase check report required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='sampled-motion-full-scope-independent-consistency.v1',producer=io.pin(__file__),execution=er,summary=sr,policy=pr,calibration=cr,
        references=68,reference_windows=130,boundary_pairs=cal['total_boundary_pairs'],native_parents_verified=len(native_parents),counts=dict(counts),
        physical_z_residual_distribution=[dict(offset=k,observations=v)for k,v in sorted(physical_z.items())],exact_planar_failures=exact_failures,
        both_old_failures_and_exact_sources_retained=failures,original_all_metrics_exclusions_and_source_facts_exact=True,all_source_snapshot_and_cache_xyz_exact=True,
        physical_xy_only_native_floor_compatible=True,full_physical_xyz_qualified=False,setter_prior_state_replayed=False,native_secondary_reset_translation_qualified=False,
        queries_to_retire=list(unique.values()),query_bytes=sum(q['bytes']for q in unique.values()),query_retirement=retirement_ref,
        query_files_present=len(unique)-len(retired),conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),counts=dict(counts),native_parents=len(native_parents),queries=len(unique),query_files_present=result['query_files_present'],query_bytes=result['query_bytes'])))


if __name__=='__main__':main()
