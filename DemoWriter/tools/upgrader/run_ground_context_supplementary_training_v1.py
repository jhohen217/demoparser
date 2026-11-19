"""Collect every declared landing batch once, then cold-audit every native row.

Failure stops the cohort and remains recorded. This runner never retries,
skips failed windows, overwrites captures, or claims whole-converter success.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import ground_context_seam_dataset_v1 as dataset
from .capture_equivalence_2000947_v2 import check_capture
from .ground_context_validation_plan_v1 import validate_window_labels
from .run_ground_conditioned_training_v1 import frozen as original_frozen


def frozen(schedule_ref, schedule):
    io.require(io.pin(schedule_ref['path']) == schedule_ref, 'Declared training schedule changed')
    for ref in schedule['producers']+schedule['original_producers']:
        io.require(io.pin(ref['path']) == ref, 'Frozen original/current training dependency changed')
    previous_ref, previous = io.document(schedule['preserved_schedule']['path'])
    io.require(previous_ref == schedule['preserved_schedule'], 'All prior100 training inputs must remain pinned')
    original_frozen(previous_ref, previous)
    io.require(sum(len(b['starts']) for b in schedule['batches']) == 10
               and schedule['required_original_windows'] == 100
               and schedule['required_additional_windows'] == 10,
               'All prior100 windows plus ten supplemental native windows required')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--schedule', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    sr, schedule = io.document(args.schedule)
    io.require(schedule['schema'] == 'ground-context-supplementary-training-schedule.v1',
               'Exact predeclared training schedule required')
    frozen(sr, schedule)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase training cohort receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    report = dict(schema='ground-context-supplementary-native-training-cohort.v1', producer=io.pin(__file__),
                  schedule=sr, state='starting', stages=[], batches=[], completed_windows=0,
                  frames_saved=0, conversion_qualified=False, promoted=False)

    def save():
        with args.out.open('w', encoding='utf8', newline='') as stream:
            json.dump(report, stream, indent=2)
            stream.write('\n')

    def stage(batch, kind, command):
        result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        report['stages'].append(dict(batch=batch['name'], stage=kind, command=command,
                                    exit_code=result.returncode, stdout=result.stdout[-10000:],
                                    stderr=result.stderr[-10000:]))
        save()
        io.require(result.returncode == 0, f'{kind} failed for {batch["name"]}: '+result.stderr[-3000:])

    try:
        save()
        for batch in schedule['batches']:
            frozen(sr, schedule)
            prefix = Path(batch['output_prefix'])
            io.require(not prefix.exists() and io.pin(batch['capture_plan']['path']) == batch['capture_plan'],
                       'Fresh planned native batch required; no implicit retry or overwrite')
            io.require(shutil.disk_usage(io.SCRATCH).free >= 4*1024**3,
                       'Four GiB free Dockcase capture headroom required')
            command = [sys.executable, '-B', '-m',
                       'tools.upgrader.current_capture_2000939.capture_readonly_pose_2000947_v5',
                       '--control-recording', batch['control_recording']['path'],
                       '--follow-player', batch['follow_player'], '--ticks', *map(str, batch['starts']),
                       '--skip-owner-inventory', '--fast', '--exact-seek', '--observer-preroll-ticks', '2',
                       '--seek-timescale', '.125', '--fps-limit', '30', '--run-seconds', '4',
                       '--run-timescale', '.125', '--run-sample-limit', '1500', '--label-boundaries',
                       '--demo-predict', '0', '--out', str(prefix)]
            stage(batch, 'native', command)
            command = [sys.executable, '-B', '-m', 'tools.upgrader.audit_history_control_2000947_v3',
                       '--observation', str(prefix/'result.json'), '--plan', batch['capture_plan']['path'],
                       '--angle-design', schedule['angle_design']['path'], '--out-prefix', str(prefix)]
            stage(batch, 'all_seven_source_history_audits', command)
            ar, audit, native = dataset.load_audit(Path(str(prefix)+'.motion.json'),
                Path(str(prefix)+'.phase.json'), batch['ground_history'], schedule['ground_context_profile'])
            validate_window_labels(native)
            check_capture(native, [schedule['capture_wrapper']])
            io.require([w['requested_tick'] for w in native['running_windows']] == batch['starts']
                       and all(len(w['rows']) >= 64 for w in native['running_windows']),
                       'Every declared window,all32labels and64samples per window required')
            report['batches'].append(dict(name=batch['name'], audit=ar,
                phase_audit=io.pin(Path(str(prefix)+'.phase.json')), observation=audit['observation'],
                ground_history=batch['ground_history'], source_ground_proof=audit['source_ground_proof'],
                starts=batch['starts'], accepted_frames=audit['accepted_frames'],
                all_requested_labels_present=True, all_source_phase_rows_cold_recomputed=True))
            report['completed_windows'] += len(batch['starts'])
            report['state'] = 'collecting'
            save()
            print(json.dumps(dict(batch=batch['name'], completed_windows=report['completed_windows'],
                                  accepted_frames=audit['accepted_frames'])), flush=True)
        frozen(sr, schedule)
        io.require(report['completed_windows'] == 10, 'Full ten-window supplementary landing cohort required')
        report['state'] = 'all_supplementary10_windows_cold_checked'
        save()
    except BaseException as error:
        report.update(state='failed', error=str(error))
        save()
        raise
    print(json.dumps(io.pin(args.out)), flush=True)


if __name__ == '__main__':
    main()
