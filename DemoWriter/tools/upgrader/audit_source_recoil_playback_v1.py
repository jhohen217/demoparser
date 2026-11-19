"""Keep full-file traversal and exact paused seeking as separate native gates."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.validate_native_playback_2000943_v1 import passed, exact_seeks_passed
from .numeric_report_io_v3 import document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('policy','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    pr, policy = io.document(args.policy)
    for name in ('candidate','runtime','steam_inf','client','server','producer'):
        io.require(io.pin(policy[name]['path']) == policy[name], 'Sealed playback input changed: '+name)
    io.require(policy['producer'] == io.pin(Path(passed.__code__.co_filename))
               and [e['role'] for e in policy['entries']] == ['full','exact-seeks'],
               'Exact unchanged console runner and two distinct gate roles required')
    entries = []
    for entry in policy['entries']:
        ar, attempt = io.document(entry['output']+'.capture-attempt.json')
        nr, native = document(Path(entry['output'])/'result.json')
        expected_producer = entry.get('producer',policy['producer'])
        io.require(io.pin(expected_producer['path']) == expected_producer, 'Actual console runner changed')
        io.require(attempt['policy'] == entry.get('attempt_policy',pr) and attempt['command'] == entry['command']
                   and attempt['capture_python_exit_code'] in (0,1) and attempt['observation'] == nr,
                   'Actual terminal child receipt required')
        io.require(native['producer'] == expected_producer
                   and native['source'] == policy['candidate']['path']
                   and native['source_sha256'] == policy['candidate']['sha256']
                   and native['runtime'] == policy['runtime']['path']
                   and native['runtime_sha256'] == policy['runtime']['sha256']
                   and native['steam_inf'] == Path(policy['steam_inf']['path']).read_text()
                   and native['frames_saved'] == native['process_memory_writes'] == native['engine_function_calls'] == 0
                   and not native['dll_injection'], 'Exact current numeric-only candidate/runtime required')
        launch = native['launch_args']
        io.require(all(flag in launch for flag in ('-nosound','-windowed','-insecure'))
                   and launch[launch.index('-h')+1] == '640'
                   and launch[launch.index('-w')+1] == '1136', 'Authorized muted640p window required')
        full = entry['role'] == 'full'
        gate = passed(native,policy['seeks']) if full else exact_seeks_passed(native,policy['seeks'])
        gate = gate and attempt['capture_python_exit_code'] == 0
        if full:
            gate = gate and native.get('natural_timescale') == policy['natural_timescale'] == 1
        entries.append(dict(role=entry['role'],attempt=ar,native=nr,passed=gate,
            natural_end_observed=native.get('natural_end_observed',False),
            seek_count=len(native['seeks']),exact_paused_labels_observed=not full and gate,
            actual_child_exit_code=attempt['capture_python_exit_code'],error=native.get('error')))
    result = dict(schema='source-recoil-successor-playback-audit.v1',producer=io.pin(__file__),policy=pr,
        entries=entries,full_r22_file_natural_traversal_pass=entries[0]['passed'],
        exact_paused_seek_gate_pass=entries[1]['passed'],diagnostic_gate_pass=all(e['passed'] for e in entries),
        prediction_mode_qualified=False,native_pose_accuracy_qualified=False,renderer_qualified=False,
        other_rounds_or_matches_qualified=False,conversion_qualified=False,promoted=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase audit destination required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
