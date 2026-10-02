"""Create a CPU-only checkpoint; never prepares or runs a native plan."""
import argparse,difflib,hashlib,json,re,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def write(p,v):
    with p.open('x',encoding='utf-8') as f:json.dump(v,f,indent=2);f.write('\n')
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir()
    tests=[ROOT/'tools/weapon_zoo/test_read_owned_controller_names_14188_v1.py',ROOT/'tools/test_read_observer_camera_state_14188_v2.py',*[HERE/n for n in ['test_weapon_holster_cache_14188_v1.py','test_two_tick_geometry_contract_14188_v1.py','test_two_tick_pose_flow_14188_v15.py','test_two_tick_attachment_flow_14188_v9.py','test_read_owned_world_14188_v4.py']]]
    rows=[]
    for t in tests:
        result=subprocess.run([sys.executable,str(t)],capture_output=True,text=True)
        (a.out/(t.stem+'.stdout.txt')).write_text(result.stdout);(a.out/(t.stem+'.stderr.txt')).write_text(result.stderr)
        count=re.search(r'Ran (\d+) tests?',result.stderr)
        rows.append({'path':str(t),'sha256':sha(t),'returncode':result.returncode,'tests':int(count[1]) if count else None})
        if result.returncode:raise ValueError('Focused CPU suite failed: '+str(t))
    pairs=[('run_corrected_combined_exact_pose_14188_v14.py','run_corrected_combined_exact_pose_14188_v15.py'),('run_named_weapon_attachment_14188_v8.py','run_named_weapon_attachment_14188_v9.py')]
    spec={'schema':'two-tick-geometry-source-reproduction.v2','files':[]}
    for old,new in pairs:
        old,new=HERE/old,HERE/new;aa=old.read_bytes().decode('utf-8').splitlines(keepends=True);bb=new.read_bytes().decode('utf-8').splitlines(keepends=True)
        edits=[{'start':i1,'end':i2,'replacement':bb[j1:j2]} for tag,i1,i2,j1,j2 in difflib.SequenceMatcher(None,aa,bb,autojunk=False).get_opcodes() if tag!='equal']
        spec['files'].append({'parent':str(old),'parent_sha256':sha(old),'successor':str(new),'successor_sha256':sha(new),'edits':edits})
    write(a.out/'source-reproduction-v2.json',spec)
    reproduction=HERE/'reproduce_two_tick_geometry_successors_14188_v2.py'
    result=subprocess.run([sys.executable,str(reproduction),'--spec',str(a.out/'source-reproduction-v2.json')],capture_output=True,text=True)
    (a.out/'reproduction.stdout.txt').write_text(result.stdout);(a.out/'reproduction.stderr.txt').write_text(result.stderr)
    if result.returncode:raise ValueError('Exact source reproduction failed')
    names=['run_corrected_combined_exact_pose_14188_v15.py','run_named_weapon_attachment_14188_v9.py','two_tick_geometry_contract_14188_v1.py','select_reciprocal_named_chase_14188_v1.py','read_weapon_holster_cache_14188_v1.py','read_owned_world_14188_v4.py','attachment-model-orders-14188-awp-defaultct-v1.json','reproduce_two_tick_geometry_successors_14188_v2.py','seal_two_tick_geometry_cpu_checkpoint_v1.py']
    files=[*[HERE/n for n in names],ROOT/'tools/read_observer_camera_state_14188_v2.py',ROOT/'tools/weapon_zoo/read_owned_controller_names_14188_v1.py',HERE.parent/'current14188-awp-holster-static-root-v1.json',ROOT/'.scratch/current14188-default-ct-knife-rig-cpu-v1/proof.json',*[HERE/x for pair in pairs for x in pair],*tests,a.out/'source-reproduction-v2.json']
    report={'schema':'two-tick-geometry-cpu-checkpoint.14188.v1','pass':True,'tests':rows,'test_total':sum(r['tests'] for r in rows),'exact_parent_reproduction_passed':True,'files':{str(f):sha(f) for f in dict.fromkeys(files)},'native_execution':False,'native_admission':False,'images':0,'acceptance':False,'scope':['Pose15: 30 finite post-original poses at actual public ticks1547/1549/1551; literal1 dispatched once per observed2-tick transition','Attachment9: exact fresh reciprocal controller-name selection; active and all same-owner inactive weapons cap16; named matrices and raw holster observations','World4: exact current65-byte holster reads; byte/identity/status equality excludes render frames; original stable body comparison remains unchanged'],'limitations':['No new native measurement; current Material viewer owns the lane','V4 diagnostic partial row retains its selector failure and is not full-Noimage acceptance','Three earlier context traces explicitly omitted; no recipe-consumption acceptance claim','AWP calibration requires a current live same-SAS control; F2 partial evidence does not satisfy the strict genuine-control admission','Existing3-tick C4/Push/Ursus control proofs require schedule coverage expansion before a3-sample two-tick calibration run','Raw65-byte cache words have no inferred quaternion/matrix layout or attachment ordinal convention','Owned-weapon census does not prove completeness of null/stale-owner proxies, physical hand classification, or GPU visibility'],'initial_builder_status':'build_two_tick_geometry_successors_14188_v1.py is historical draft only; exact final reproduction uses v2 spec/helper'}
    write(a.out/'review.json',report);print(json.dumps({'report':str(a.out/'review.json'),'sha256':sha(a.out/'review.json'),'tests':report['test_total'],'native_execution':False}))
if __name__=='__main__':main()
