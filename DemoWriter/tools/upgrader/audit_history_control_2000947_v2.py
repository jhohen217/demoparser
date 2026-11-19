"""Run all current-build history/source audits and the complete dataset join.

No native launch, capture restart, output overwrite or omitted stage. Failed
stages remain explicit in the compact receipt and stop subsequent work.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from .current_capture_2000938 import destination_dockcase_v1 as io


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--observation',type=Path,required=True)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--angle-design',type=Path,required=True)
    parser.add_argument('--out-prefix',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out_prefix.is_absolute() and args.out_prefix.is_relative_to(io.SCRATCH),'Dockcase audit prefix required')
    io.ordinary_path(args.out_prefix.parent,(io.SCRATCH,))
    outputs={name:Path(str(args.out_prefix)+'.'+name+'.json') for name in ('epochs','components','motion','body','eye','scene','phase')}
    receipt_path=Path(str(args.out_prefix)+'.audit-result.json')
    io.require(not receipt_path.exists() and all(not path.exists() for path in outputs.values()),'Fresh complete audit outputs required')
    receipt=dict(schema='complete-history-control-audits.2000947.v1',producer=io.pin(__file__),
        observation=io.pin(args.observation),plan=io.pin(args.plan),angle_design=io.pin(args.angle_design),
        state='starting',stages=[],native_execution=False,conversion_qualified=False,promoted=False)
    def save():
        with receipt_path.open('w',encoding='utf8',newline='') as stream:
            json.dump(receipt,stream,indent=2)
            stream.write('\n')
    def stage(module,arguments):
        command=[sys.executable,'-B','-m','tools.upgrader.'+module,*map(str,arguments)]
        result=subprocess.run(command,text=True,capture_output=True,timeout=240)
        receipt['stages'].append(dict(command=command,exit_code=result.returncode,stdout=result.stdout[-5000:],stderr=result.stderr[-5000:]))
        save()
        io.require(result.returncode==0,'History audit stage failed: '+module+'\n'+result.stderr[-3000:])
    obs=args.observation
    try:
        save()
        stage('audit_native_recipe_epochs_v4',['--observation',obs,'--out',outputs['epochs']])
        stage('audit_component_state_epochs_v4',['--observation',obs,'--recipe-epochs',outputs['epochs'],'--out',outputs['components']])
        stage('audit_running_pose_components_v9',[obs,'--recipe-epochs',outputs['epochs'],'--component-state',outputs['components'],
                                                '--motion-fields','--kinematic-fields','--out',outputs['motion']])
        common=['--observation',obs,'--plan',args.plan,'--source-motion-audit',outputs['motion']]
        stage('audit_body_pose_history_v9',[*common,'--recipe-epochs',outputs['epochs'],'--components',outputs['components'],'--out',outputs['body']])
        stage('audit_qangle_history_v10',[*common,'--recipe-epochs',outputs['epochs'],'--design',args.angle_design,'--out',outputs['eye']])
        stage('audit_scene_rotation_history_v6',[*common,'--body-audit',outputs['body'],'--eye-audit',outputs['eye'],'--out',outputs['scene']])
        stage('audit_combined_pose_phase_v6',[*common,'--body-audit',outputs['body'],'--eye-audit',outputs['eye'],
                                             '--scene-audit',outputs['scene'],'--out',outputs['phase']])
        from .component_seam_dataset_current_admission_2000947_v1 import load_audit
        from .source_sampled_validation_plan_v1 import validate_window_labels
        _,motion,native=load_audit(outputs['motion'],outputs['phase'])
        validate_window_labels(native)
        receipt.update(state='complete_diagnostic_checked',reports={name:io.pin(path) for name,path in outputs.items()},
                       accepted_frames=motion['accepted_frames'],all_requested_labels_present=True,
                       all_source_phase_rows_cold_recomputed=True)
    except BaseException as error:
        receipt.update(state='failed',error=str(error))
        save()
        raise
    save()
    print(json.dumps(dict(report=io.pin(receipt_path),state=receipt['state'],accepted_frames=receipt['accepted_frames'])))


if __name__=='__main__':
    main()
