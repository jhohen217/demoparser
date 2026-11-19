"""Run one predeclared genuine diagnostic batch and all its cold checks.

The caller coordinates the shared chat before invoking this command. Native
ownership/port/cleanup guards remain in the existing capture wrapper. Never
retry or overwrite a prior capture; an observation timeout is not a retry.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from .current_capture_2000938 import destination_dockcase_v1 as io


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('schedule','ground-history','calibration'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--batch',type=int,choices=range(3),required=True)
    args=parser.parse_args(argv);sr,schedule=io.document(args.schedule);gr=io.pin(args.ground_history);cr=io.pin(args.calibration)
    io.require(schedule['schema']=='braking-source-supported-native-schedule.v1'and len(schedule['selected'])==6
        and len(schedule['batches'])==3 and schedule['all6selected_native_windows_required']and not schedule['source_pose_outcomes_used'],
        'Complete pre-native six-window source-only declaration required')
    batch=schedule['batches'][args.batch];prefix=Path(batch['out']);path=prefix.with_name(prefix.name+'.execution.json')
    io.require(not path.exists()and not prefix.exists()and io.pin(batch['plan']['path'])==batch['plan'],
        'Fresh exact declared batch required; no automatic retry')
    result=dict(schema='braking-source-supported-native-batch.v1',producer=io.pin(__file__),schedule=sr,ground_history=gr,calibration=cr,
        batch=args.batch,state='starting',started_unix_ns=time.time_ns(),stages=[],frames_saved=0,conversion_qualified=False,promoted=False)
    def save():path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8',newline='')
    def stage(name,command):
        process=subprocess.run(command,capture_output=True,text=True,timeout=600)
        result['stages'].append(dict(stage=name,command=command,exit_code=process.returncode,stdout=process.stdout[-4500:],stderr=process.stderr[-3000:]));save()
        io.require(process.returncode==0,name+' failed: '+process.stderr[-2500:])
    try:
        save();stage('native',batch['command']);result['state']='native_closed';save()
        stage('all_seven_history_audits',[sys.executable,'-B','-m','upgrader.audit_history_control_2000947_v3',
            '--observation',str(prefix/'result.json'),'--plan',batch['plan']['path'],'--angle-design',schedule['angle_design']['path'],'--out-prefix',str(prefix)])
        stage('source_origin_and_unchanged_gate_applicability',[sys.executable,'-B','-m','upgrader.inspect_braking_native_diagnostics_v1',
            '--schedule',str(args.schedule),'--batch',str(args.batch),'--ground-history',str(args.ground_history),'--calibration',str(args.calibration),
            '--out',str(prefix)+'.applicability.json'])
        io.require(all(io.pin(ref['path'])==ref for ref in(sr,gr,cr,batch['plan'])),'Frozen diagnostic input changed')
        result.update(state='complete_diagnostic_checked',completed_unix_ns=time.time_ns(),applicability=io.pin(Path(str(prefix)+'.applicability.json')));save()
    except BaseException as error:
        result.update(state='failed',error=str(error));save();raise
    print(json.dumps(dict(receipt=io.pin(path),state=result['state'],batch=args.batch)),flush=True)


if __name__=='__main__':main()
