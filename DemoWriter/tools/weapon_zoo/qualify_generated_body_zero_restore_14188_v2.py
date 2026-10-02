"""Add exact closed loaded-DEMs and original plan/session joins to frozen V1.

Only positive-zero native operand evidence is admitted. No DEM is changed;
resident recipient yaw Bits and any future candidate require separate proofs.
"""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.weapon_zoo import qualify_generated_body_zero_restore_14188_v1 as old

OLD_SHA='CC6F3975EACBD2FA43E1B4189C00B15ABF801564FAAB1D5BFE1F26A6F996D93B'
require=old.require
sha=old.sha

def validate_session(case,session,candidate_sha):
    owner=case['owner'];cleanup=case['cleanup']
    require(case.get('diagnostic_error') is None,'Boundary diagnostic error prevents admission')
    require(owner.get('owner_token_verified') is True
            and type(owner.get('cs2_pid')) is int and owner['cs2_pid']>0
            and type(owner.get('expected_process_start_utc_ticks')) is int
            and owner['expected_process_start_utc_ticks']>0
            and type(owner.get('owner_token')) is str and owner['owner_token'].startswith('n14185_owner_')
            and owner.get('demo_sha256_pin','').upper()==candidate_sha,
            'Original owned loaded candidate/birth/token differs')
    require(session.get('cs2_exited') is True and session.get('cs2_pid') is None
            and session.get('lookat_restored') is True
            and type(session.get('pid_released')) is int
            and session['pid_released']==owner['cs2_pid']==cleanup['owned_pid_released']
            and session.get('demo_sha256_pin','').upper()==candidate_sha
            and session.get('expected_process_start_utc_ticks')==owner['expected_process_start_utc_ticks']
            and session.get('owner_token')==owner['owner_token'],
            'Closed session exact loaded candidate/config/PID/birth/token differs')

def qualify(result_path,result_sha,plan_path,plan_sha,contract_path,contract_sha):
    require(sha(old.__file__)==OLD_SHA,'Frozen V1 zero qualifier changed')
    for path,digest in ((result_path,result_sha),(plan_path,plan_sha),(contract_path,contract_sha)):
        require(sha(path)==digest.upper(),'Qualification input pin differs')
    result=json.loads(Path(result_path).read_text());plan=json.loads(Path(plan_path).read_text())
    contract=json.loads(Path(contract_path).read_text())
    require(Path(result['plan_path']).resolve()==Path(plan_path).resolve()
            and result['plan_sha256']==plan_sha.upper(),'Actual run original plan path/hash differs')
    require([c['case'] for c in result['cases']]==plan['cases'],'Actual/planned exact boundary cases differ')
    require(len(result['cases'])==2,'Exactly two closed cases required')
    for case in result['cases']:
        cleanup=case['cleanup'];require(sha(cleanup['session_path'])==cleanup['session_sha256'],'Closed session pin changed')
        session=json.loads(Path(cleanup['session_path']).read_text())
        validate_session(case,session,contract['candidate_sha256'])
    admitted=old.qualify(result_path,result_sha,plan_path,plan_sha,contract_path,contract_sha)
    admitted['schema']='generated-body-native-positive-zero-qualification.14188.v2'
    admitted['loaded_candidate_and_closed_session_joined']=True
    admitted['qualification_sources']={str(Path(__file__).resolve()):sha(__file__),str(Path(old.__file__).resolve()):OLD_SHA}
    return admitted

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('result','plan','contract'):
        p.add_argument('--'+name,type=Path,required=True);p.add_argument('--'+name+'-sha256',required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    old.reader.helper.raw.safe.safe_output(a.output)
    result=qualify(a.result,a.result_sha256,a.plan,a.plan_sha256,a.contract,a.contract_sha256)
    with a.output.open('x') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'acceptance':False}))

if __name__=='__main__':main()
