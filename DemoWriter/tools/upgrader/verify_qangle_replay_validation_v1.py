"""Check all selected cases against raw captures, source catalogs and frozen policy.

This qualifies the observed component replay check only. It never admits a
body-pose seam gate, missing labels, unobserved branches or converter output.
"""
import argparse
import collections
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .qangle_replay_policy_v3 import prediction
from .current_capture_2000939.readonly_qangle_history_2000946_v1 import layout
from .verify_procedural_eye_geometry_v1 import verify_row
from .port.port_client_static import Image


def require_window_coverage(expected, actual):
    io.require(collections.Counter(expected) == collections.Counter(actual) and len(set(actual)) == len(actual),
               'Every selected native window exactly once required')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--design', type=Path, required=True)
    p.add_argument('--capture-plan', type=Path, required=True)
    p.add_argument('--audits', type=Path, nargs='+', required=True)
    p.add_argument('--components', type=Path, nargs='+', required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    dr, design = io.document(args.design)
    cr, selection = io.document(args.capture_plan)
    io.require(selection['design'] in (dr, design.get('previous')) and
               design['policy'] == io.pin(Path(prediction.__code__.co_filename)), 'Frozen policy and complete capture selection required')
    pr, profile = io.document(Path(design['native_profile']['path']))
    io.require(pr == design['native_profile'] and len(args.audits) == len(args.components), 'Exact profile and paired component audits required')
    design_filetime = 116444736000000000 + args.design.stat().st_mtime_ns//100
    er, eye_profile = io.document(Path(__file__).parent/'profiles/procedural_eye_2000946_v1.json')
    image = Image(Path(eye_profile['client']['path']), eye_profile['client']['sha256'])
    sentinel = struct.unpack('<f', image.read(eye_profile['globals']['sampler_sentinel'], 4))[0]
    checked = []
    actual_windows = []
    source_points = 0
    classifications = collections.Counter()
    errors = []
    missing_labels = []
    parents = set()
    for path, cp in zip(args.audits, args.components):
        ar, audit = document(path)
        sr, component = document(cp)
        nr, native = document(Path(audit['observation']['path']))
        rr, recipes = document(Path(audit['recipe_epochs']['path']))
        io.require(audit['schema'] == 'native-qangle-history-audit.v4' and audit['design'] == dr and
                   audit['native_blend_profile'] == pr and audit['replay_policy'] == design['policy'] and
                   audit['replay_check_pass'] and audit['observation'] == nr and audit['recipe_epochs'] == rr and
                   component['observation'] == nr and component['recipe_epochs'] == rr,
                   'Same-observation successful replay and typed component parents required')
        io.require(nr['sha256'] not in parents, 'Distinct native capture parents required')
        parents.add(nr['sha256'])
        io.require(native['recording_provenance']['kind'] == 'genuine' and native['demo'] == selection['source'] and
                   pin_demo(native['demo']['path']) == native['demo'] and native['process_birth_filetime'] > design_filetime,
                   'Exact genuine source and fresh post-seal native process required')
        io.require(native['owned_process_closed'] and native['process_exit_code'] == 0 and not native['failures'] and
                   all(native[k] for k in ('adapter_sources_unchanged','runtime_unchanged','source_unchanged','alias_removed',
                                           'fps_limit_controls_restored','demo_prediction_control_restored')),
                   'Closed fully restored current native capture required')
        io.require(all(io.pin(x['path']) == x for x in native['adapter_sources']), 'Capture adapter bytes changed')
        rows = [r for w in native['running_windows'] for r in w['rows']]
        io.require(len(rows) == len(audit['rows']) == len(recipes['rows']) == component['accepted_frames'] ==
                   component['matching_frames'] and component['mismatching_frames'] == 0,
                   'All raw rows and component matches required')
        for original, row, recipe in zip(rows, audit['rows'], recipes['rows']):
            eye = original['graph_fields']['_observed_runtime_tasks']['procedural_eye']
            h = eye['history']
            io.require(row['history'] == h and row['demo_label'] == original['demo_label'] == recipe['demo_label'] and
                       row['client_tick'] == original['client_tick'] == recipe['client_tick'] and
                       h['qangle_branch_profile'] == pr and eye['profile'] == er, 'Exact native history row/type binding required')
            info = layout(bytes.fromhex(h['header_hex']))
            io.require(len(h['entries']) == info['count'] == len(row['source_matches']), 'Every active history point required')
            for j, (point, match) in enumerate(zip(h['entries'], row['source_matches'])):
                physical = info['head']+j
                if physical >= info['capacity']:
                    physical -= info['capacity']
                tick, slot = struct.unpack_from('<ih', bytes.fromhex(point['record_hex']))
                label = audit['source_packet_clock'].get(str(tick))
                io.require(point['logical_index'] == j and point['physical_index'] == physical and tick == point['tick'] and
                           slot == point['value_slot'] and label == match['packet_label'] and match['f32_bit_exact'] and
                           label is not None and bytes.fromhex(point['value_hex']) ==
                           struct.pack('<3f', *audit['source_angle_values'][str(label)]), 'Exact raw history tick/value/source binding required')
                source_points += 1
            packet, = recipe['matched_packet_labels']
            source_angles = audit['source_angle_values'][str(packet)]
            exact = struct.pack('<3f', *eye['direct_network_angles']) == struct.pack('<3f', *source_angles)
            verified = verify_row(dict(procedural_input=eye, source_comparison=dict(native_direct_angles=eye['direct_network_angles'],
                                  source_angles=source_angles, f32_bit_exact=exact)), eye_profile, sentinel)
            io.require(exact and verified['cache_time_matches'], 'All direct source angles and native cache timestamps required')
            calculated = prediction(eye, profile['blend_constants'])
            io.require(calculated == row['prediction'] and calculated['classification'] in
                       ('native_delay_bracketed_blend','native_after_newest_hold'), 'Every supported prediction must recompute exactly')
            io.require(calculated['maximum_angle_error'] <= design['maximum_angle_error_degrees'], 'Frozen angle comparison allowance exceeded')
            classifications[calculated['classification']] += 1
            errors.append(calculated['maximum_angle_error'])
        for w in native['running_windows']:
            start = w['requested_tick']
            actual_windows.append(start)
            present = {r['demo_label'] for r in w['rows']}
            missing_labels.append(dict(start=start, missing_labels=sorted(set(range(start,start+32))-present)))
        checked.append(dict(audit=ar, component=sr, observation=nr, samples=len(rows), process_birth_filetime=native['process_birth_filetime']))
    require_window_coverage([w['start'] for w in selection['windows']], actual_windows)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase validation receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    summary = dict(windows=len(actual_windows), samples=len(errors), source_history_points=source_points,
                   classifications=dict(classifications), maximum_angle_error_degrees=max(errors),
                   allowance_degrees=design['maximum_angle_error_degrees'], missing_label_count=sum(len(w['missing_labels']) for w in missing_labels))
    result = dict(schema='independent-qangle-replay-validation.v1', producer=io.pin(__file__), design=dr, capture_plan=cr,
                  native_profile=pr, checks=checked, summary=summary, missing_labels=missing_labels,
                  design_filetime=design_filetime, every_native_row_checked=True, scoped_component_replay_check_pass=True,
                  complete_per_label_seams_qualified=False, full_body_or_presentation_phase_qualified=False, conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
