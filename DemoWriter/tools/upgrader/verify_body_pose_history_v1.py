"""Recompute independent body-history replay from all selected native parents."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .replay_body_pose_history_v1 import replay
from .current_capture_2000939.readonly_body_pose_history_2000946_v4 import phase
from .audit_body_pose_history_v1 import verify_snapshot
from .verify_qangle_replay_validation_v1 import require_window_coverage


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--audits', type=Path, nargs='+', required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    dr, design = io.document(args.plan)
    br, baseline = document(Path(design['baseline_audit']['path']))
    io.require(br == design['baseline_audit'] and baseline['source']['sha256'] != design['source']['sha256'] and
               design['source'] == pin_demo(design['source']['path']) and
               design['replay_model'] == io.pin(Path(replay.__code__.co_filename)),
               'Distinct genuine source and unchanged pre-sealed replay model required')
    checked = []
    windows = []
    missing = []
    samples = 0
    classifications = collections.Counter()
    modes = collections.Counter()
    source_points = 0
    for path in args.audits:
        ar, audit = document(path)
        nr, native = document(Path(audit['observation']['path']))
        rr, recipes = document(Path(audit['recipe_epochs']['path']))
        cr, component = document(Path(audit['components']['path']))
        pr, part = io.document(Path(audit['plan']['path']))
        io.require(pr == audit['plan'] and part['parent'] == dr and native['demo'] == audit['source'] == design['source'] and
                   part['replay_model'] == audit['replay_model'] == design['replay_model'] and
                   part['native_profile'] == audit['native_clock_profile'] == design['native_profile'] and
                   audit['all_observed_pose_replay_bit_exact'], 'Exact successful independent plan/audit/source binding required')
        io.require(native['process_birth_filetime'] > 116444736000000000+Path(pr['path']).stat().st_mtime_ns//100 and
                   native['owned_process_closed'] and native['process_exit_code'] == 0 and not native['failures'] and
                   native['recording_provenance']['kind'] == 'genuine' and
                   all(native[k] for k in ('source_unchanged','runtime_unchanged','adapter_sources_unchanged',
                       'alias_removed','fps_limit_controls_restored','demo_prediction_control_restored')) and
                   all(io.pin(r['path']) == r for r in native['adapter_sources']),
                   'Fresh fully restored immutable genuine native parent required')
        rows = [r for w in native['running_windows'] for r in w['rows']]
        io.require(len(rows) == len(audit['rows']) == len(audit['replay_checks']) == len(recipes['rows']) ==
                   component['matching_frames'] == component['accepted_frames'] and component['mismatching_frames'] == 0 and
                   recipes['observation'] == component['observation'] == nr and component['recipe_epochs'] == rr,
                   'Every raw sample, exact recipe and typed held-state audit required')
        for row, reported, replayed, recipe in zip(rows, audit['rows'], audit['replay_checks'], recipes['rows']):
            h = row['graph_fields']['_observed_body_pose_history']
            arg = h['call_argument_observation']
            timestamps = list(struct.unpack('<2f', bytes.fromhex(arg['stored_times_raw_hex'])))
            io.require(row['demo_label'] == reported['label'] == replayed['label'] == recipe['demo_label'] and
                       row['client_tick'] == reported['client_tick'] == replayed['client_tick'] == recipe['client_tick'] and
                       timestamps == arg['stored_times'] and arg['phase'] == phase(bytes.fromhex(h['header_hex'])[0x12]) and
                       arg['requested_time'] == timestamps[arg['phase']] and arg['profile'] == design['native_profile'],
                       'Actual recorded mode/time and row identity required')
            prediction = replay(h)
            raw = bytes.fromhex(prediction.pop('predicted_hex'))
            cached = verify_snapshot(h['cached_output'], bytes.fromhex(h['cached_output']['value_hex']), h['bone_count'])
            scene = verify_snapshot(h['scene_input'], bytes.fromhex(h['scene_input']['value_hex']), h['bone_count'])
            io.require(raw == cached == scene and replayed['exact'] and replayed['wrong_bits'] == 0 and
                       replayed['maximum_component_error'] == 0 and all(replayed[k] == v for k,v in prediction.items()) and
                       replayed['predicted_sha256'] == hashlib.sha256(raw).hexdigest().upper(),
                       'Every independently recomputed transform byte must match cache and scene input')
            classifications[prediction['classification']] += 1
            modes[arg['phase']] += 1
            source_points += sum(len(c['entries']) for c in h['histories'])
        for w in native['running_windows']:
            windows.append(w['requested_tick'])
            present = {r['demo_label'] for r in w['rows']}
            missing.append(dict(start=w['requested_tick'], labels=sorted(set(range(w['requested_tick'],w['requested_tick']+32))-present)))
        samples += len(rows)
        checked.append(dict(audit=ar, observation=nr, recipe_epochs=rr, components=cr, plan=pr))
    require_window_coverage([w['start'] for w in design['windows']], windows)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase independent replay receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    summary = dict(windows=len(windows), samples=samples, bit_exact_replay_rows=samples,
                   classifications=dict(classifications), observed_modes=dict(modes), source_history_tick_matches=source_points,
                   maximum_component_error=0., wrong_bits=0, missing_labels=sum(len(m['labels']) for m in missing))
    result = dict(schema='independent-body-history-replay-validation.2000946.v1', producer=io.pin(__file__),
                  plan=dr, checks=checked, summary=summary, missing_labels=missing,
                  observed_mode_time_replay_verified=True, completion_fence_qualified=False,
                  full_physical_pose_reproduction_qualified=False, source_body_pose_accuracy_qualified=False,
                  seam_gate_qualified=False, conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
