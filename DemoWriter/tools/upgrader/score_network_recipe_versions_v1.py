"""Score equivalent stock recipe dialects on the verified network-task path."""

import argparse
import csv
import json
import math
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_stock_recipe_version_ab_v1 import FIRST, POSITIVE_PHASE_SHIFT, project
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.capture_r22_recipe_branch_2000948_v1 import CANDIDATE_SHA
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .score_stock_recipe_prediction_ab_v1 import paused_state
from .score_stock_recipe_version_ab_v1 import compare, measure


def verify_tasks(active, topology, payload, context):
    recipe = decode(topology, payload, context)
    expected = {f['name']: f['raw'] for f in recipe['payload']['fields']}
    rows = active['tasks']
    io.require(len(rows) == len(recipe['tasks']) == active['count'] and
               [r['index'] for r in rows] == list(range(len(rows))) and
               all('type_name' in r for r in rows), 'Complete bound native task list required')
    samples = []
    for task, row in zip(recipe['tasks'], rows, strict=True):
        sample = task['type_id'] == 1
        io.require(sample == (row['type_name'] == '.?AVCNmSampleTask@@'), 'Decoded task kind differs at sampler slot')
        if sample:
            prefix = f"task{task['index']}.sample."
            index = expected[prefix + 'resource_index']
            phase = expected[prefix + 'normalized_time_raw16']
            io.require(row['resource_indices'] == [index] and
                       math.isclose(row['phase'], phase / 65535, abs_tol=2e-7, rel_tol=0),
                       'Active native sample resource or clock differs from recorded recipe')
            samples.append(dict(index=index, raw_phase=phase, phase=row['phase']))
    io.require(samples, 'An active sampler witness is required')
    return samples


def verify_r22(path, export):
    ref, run = document(path)
    io.require(run['demo'] == pin_demo(run['demo']['path']) and run['demo']['sha256'] == CANDIDATE_SHA and
               run['state'] == 'observations_collected' and not run['failures'] and
               run['modules']['client.dll']['sha256'] == CLIENT_SHA and run['demo_prediction_control']['actual'] == 1 and
               run['frames_saved'] == run['process_exit_code'] == run['process_memory_writes'] == 0 and
               not run['dll_injection'] and run['engine_function_calls'] == 0 and
               all(run[k] for k in ('owned_process_closed', 'demo_prediction_control_restored', 'alias_removed',
                                    'source_unchanged', 'runtime_unchanged', 'task_wire_state_source_unchanged')),
               'Owned default-prediction r22 receipt required')
    tools = Toolset()
    io.require(not export.exists(), 'Fresh bounded r22 input export required')
    subprocess.run([str(tools.tool('demo-writer')), 'pose', run['demo']['path'], '--entity', '143',
                    '--from', '6161', '--to', '6166', '--output', str(export)],
                   check=True, capture_output=True, timeout=90)
    with export.open(newline='', encoding='utf8') as file:
        source = {int(row['tick']): row for row in csv.DictReader(file)}
    io.require([s['requested_tick'] for s in run['samples']] == [6161, 6164, 6166], 'Exact r22 witness labels required')
    rows = []
    for sample in run['samples']:
        tick = sample['requested_tick']
        actor, = sample['actors']
        row = source[tick]
        context = actor['task_serialization_context']
        active = context['active_tasks']
        wire = actor['task_wire_state']
        payload = payload_bytes(row)
        io.require(sample['actual_paused_console_label'] == tick and sample['console_label_stable'] and
                   sample['observer_target_bracketed'] and actor['source_wire_handle'] == 13877391 and
                   actor['active_weapon_wire_handle'] == 14107372 and active['pawn_predictable'] == 0 and
                   active['two_pass_equal'] and context['recipe_version'] == wire['version'] == 2 and
                   context['resource_vector_candidate']['count'] == 976 and context['resource_index_bits'] == 10 and
                   context['mask_vector_candidate']['count'] == 12 and context['mask_index_bits'] == 4 and
                   wire['two_pass_equal'] and wire['candidate_dynamic_data_hex'] == payload.hex(),
                   'Exact network-path r22 recipe and context required')
        samples = verify_tasks(active, bytes.fromhex(row['topology_hex']), payload,
                               dict(recipe_version=2, resource_count=976, resource_index_bits=10,
                                    mask_count=12, mask_index_bits=4))
        rows.append(dict(tick=tick, bytes=len(payload), task_count=active['count'], samples=samples))
    tools.check_unchanged()
    return dict(native=ref, export=io.pin(export), rows=rows, prediction=1, pawn_predictable=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('study', 'phase-study', 'stock', 'high', 'low', 'phase', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--r22', type=Path, required=True)
    args = parser.parse_args()
    study_ref, study = document(args.study)
    phase_ref, phase = document(args.phase_study)
    io.require(all(phase[k] == study[k] for k in ('source', 'recording', 'stock_context', 'pawn',
                                               'pawn_wire_handle', 'first', 'takeoff', 'restore')) and
               phase['probes']['2-phase']['sampler_phase_offset'] == POSITIVE_PHASE_SHIFT,
               'Matched stock and phase derivative required')
    with args.study.with_name('pose.csv').open(newline='', encoding='utf8') as stream:
        row, = (r for r in csv.DictReader(stream) if int(r['tick']) == FIRST + 1)
    original = payload_bytes(row)
    topology = bytes.fromhex(row['topology_hex'])
    context = study['stock_context']
    variants = {}
    for role, version, demo, path in (
        ('stock', 65539, study['source'], args.stock),
        ('65538', 65538, study['probes']['65538']['candidate'], args.high),
        ('2', 2, study['probes']['2']['candidate'], args.low),
        ('2-phase', 2, phase['probes']['2-phase']['candidate'], args.phase),
    ):
        ref, frames, _ = measure(path, demo, study, version, prediction=0)
        paused = paused_state(path, demo, 0, study)
        payload = original if role == 'stock' else project(topology, original, context, version,
                                                            phase_control=role == '2-phase')[0]
        io.require(paused['native_payload'] == payload.hex() and paused['demo_context'] == 1,
                   'Exact resident network recipe required')
        samples = verify_tasks(paused['active_tasks'], topology, payload, dict(context, recipe_version=version))
        variants[role] = dict(native=ref, frames=frames, samples=samples, pause=paused)
    base = variants['stock']['frames']
    low = variants['2']['frames']
    result = dict(study=study_ref, phase_study=phase_ref, producer=io.pin(__file__), probes={}, frames_saved=0)
    for role, probe in variants.items():
        if role != 'stock':
            rows = compare(low if role == '2-phase' else base, probe['frames'])
            probe.update(rows=rows,
                         peak_named_joint_error=max(max(r['named_joint_errors'].values()) for r in rows),
                         peak_gait_error=max(max(r['joint_errors'].values()) for r in rows),
                         peak_root_error=max(max(r['root_errors']) for r in rows))
        del probe['frames']
        result['probes'][role] = probe
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result['r22'] = verify_r22(args.r22, args.out.with_name(args.out.stem + '-r22-pose.csv'))
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')


if __name__ == '__main__':
    main()
