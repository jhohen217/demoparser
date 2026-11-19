"""Run one declared numeric-only reference batch, then all source-aware audits.

Each batch owns a fresh CS2 capture and closes it before CPU auditing. Existing
outputs are never resumed or overwritten implicitly. The caller coordinates
the shared lane before each invocation; the capture host rechecks admission.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .source_sampled_validation_plan_v1 import validate_window_labels
from .capture_equivalence_2000946_v2 import check_capture


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--schedule', type=Path, required=True)
    parser.add_argument('--batch-index', type=int, required=True)
    args = parser.parse_args(argv)
    schedule_ref, schedule = io.document(args.schedule)
    io.require(schedule['schema'] == 'source-sampled-seam-training-schedule.2000946.v1' and
               0 <= args.batch_index < len(schedule['batches']), 'One declared source calibration batch required')
    io.require(all(io.pin(ref['path']) == ref for ref in schedule['producers']), 'Frozen source policy changed')
    batch = schedule['batches'][args.batch_index]
    root = Path(__file__).parent
    io.require(io.pin(__file__) in schedule['producers'], 'Frozen numeric batch runner required')
    base = Path(batch['output_prefix'])
    io.require(base.is_absolute() and base.is_relative_to(io.SCRATCH) and not base.exists() and
               not Path(str(base)+'.batch-result.json').exists(), 'Fresh declared Dockcase batch required')
    io.ordinary_path(base.parent, (io.SCRATCH,))
    io.require(io.pin(batch['capture_plan']['path']) == batch['capture_plan'] and
               io.pin(batch['control_recording']['path']) == batch['control_recording'], 'Declared source recording/plan changed')
    receipt = dict(schema='source-sampled-reference-batch.v1', producer=io.pin(__file__), schedule=schedule_ref,
        batch_index=args.batch_index, source=batch['source'], state='starting', stages=[], native_execution=True,
        frames_saved=0, conversion_qualified=False, promoted=False)
    result_path = Path(str(base)+'.batch-result.json')
    def save():
        with result_path.open('w', encoding='utf8', newline='') as stream:
            json.dump(receipt, stream, indent=2)
            stream.write('\n')
    def run(module, arguments):
        io.require(all(io.pin(ref['path']) == ref for ref in schedule['producers']), 'Batch source policy changed')
        command = [sys.executable, '-B', '-m', 'tools.upgrader.'+module, *[str(v) for v in arguments]]
        completed = subprocess.run(command, text=True, capture_output=True, timeout=600)
        receipt['stages'].append(dict(module=module, command=command, exit_code=completed.returncode,
                                     stdout=completed.stdout[-5000:], stderr=completed.stderr[-5000:]))
        save()
        if completed.returncode:
            raise ValueError('Declared batch stage failed: '+module+'\n'+completed.stderr[-2000:])
    observation = base/'result.json'
    plan = Path(batch['capture_plan']['path'])
    paths = {name: Path(str(base)+'.'+name+'.json') for name in
             ('epochs', 'components', 'motion', 'body', 'eye', 'scene', 'phase')}
    try:
        save()
        run('current_capture_2000939.capture_readonly_pose_2000946_v33',
            ['--control-recording', batch['control_recording']['path'], '--follow-player', 'NotJimmy',
             '--ticks', *batch['starts'], '--skip-owner-inventory', '--fast', '--exact-seek',
             '--observer-preroll-ticks', 2, '--seek-timescale', .125, '--fps-limit', 30,
             '--run-seconds', 4, '--run-timescale', .125, '--run-sample-limit', 1500,
             '--label-boundaries', '--demo-predict', 0, '--out', base])
        nr, native = document(observation)
        check_capture(native, [schedule['capture_wrapper']])
        validate_window_labels(native)
        receipt['observation'] = nr
        run('audit_native_recipe_epochs_v3', ['--observation', observation, '--out', paths['epochs']])
        run('audit_component_state_epochs_v3', ['--observation', observation, '--recipe-epochs', paths['epochs'], '--out', paths['components']])
        run('audit_running_pose_components_v7', [observation, '--recipe-epochs', paths['epochs'], '--component-state', paths['components'],
            '--motion-fields', '--kinematic-fields', '--out', paths['motion']])
        common = ['--observation', observation, '--plan', plan, '--source-motion-audit', paths['motion']]
        run('audit_body_pose_history_v7', [*common, '--recipe-epochs', paths['epochs'], '--components', paths['components'], '--out', paths['body']])
        run('audit_qangle_history_v8', [*common, '--recipe-epochs', paths['epochs'], '--design', schedule['angle_design']['path'], '--out', paths['eye']])
        run('audit_scene_rotation_history_v4', [*common, '--body-audit', paths['body'], '--eye-audit', paths['eye'], '--out', paths['scene']])
        run('audit_combined_pose_phase_v4', [*common, '--body-audit', paths['body'], '--eye-audit', paths['eye'],
                                          '--scene-audit', paths['scene'], '--out', paths['phase']])
        from .component_seam_dataset_v6 import load_audit
        _, motion, _ = load_audit(paths['motion'], paths['phase'])
        receipt.update(state='reference_batch_checked', accepted_frames=motion['accepted_frames'],
                       reports={name: io.pin(path) for name, path in paths.items()})
    except BaseException as error:
        receipt.update(state='failed', error=str(error))
        save()
        raise
    save()
    print(json.dumps(dict(receipt=io.pin(result_path), state=receipt['state'], accepted_frames=receipt['accepted_frames'])))


if __name__ == '__main__':
    main()
