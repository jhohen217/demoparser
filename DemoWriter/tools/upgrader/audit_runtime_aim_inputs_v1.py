"""Compare live task Aim inputs with all nearby recorded recipe inputs.

This reports ambiguous matches rather than selecting a lag. Matching inputs
alone does not prove task execution, cached-bone publication or pose accuracy.
"""
import argparse
import collections
import csv
import json
import math
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .task_resource_index_map_v1 import ResourceIndexMap
from .animtask_context_codec_2000943_v1 import decode


def recover_raw16(angle):
    io.require(type(angle) in (int, float) and math.isfinite(angle) and -90. <= angle <= 90.,
               'Finite bounded deserialized angle required')
    value = (angle+90.)/180.*65535
    raw = round(value)
    io.require(abs(value-raw) < .02, 'Live task angle not near a unit16 code')
    return raw


def compare(row, epoch, recorded):
    info = row['graph_fields']['_observed_runtime_tasks']
    io.require(info['two_pass_equal'] and info['runtime_task_execution_proved'] is False and
               info['bone_completion_timestamp_qualified'] is False and
               row['demo_label'] == epoch['demo_label'] and row['client_tick'] == epoch['client_tick'] and
               epoch['resident_identity_binding_unambiguous'] and len(epoch['matched_packet_labels']) == 1,
               'One independently bound resident packet per coherent runtime sample required')
    packet, = epoch['matched_packet_labels']
    tasks = []
    for task in info['tasks']:
        if 'aim' not in task:
            continue
        aim = task['aim']
        io.require(aim['finite'], 'Nonfinite live Aim input')
        values = dict(member74_raw16=recover_raw16(aim['yaw_degrees']),
                      member78_raw16=recover_raw16(aim['pitch_degrees']))
        nearby = [r for r in recorded if abs(r['packet_label']-packet) <= 8]
        matches = [r['packet_label'] for r in nearby
                   if all(r[k] == v for k, v in values.items())]
        tasks.append(dict(index=task['index'], address=task['address'], vtable=task['vtable'],
                          live=aim, **values, matching_packet_labels=matches,
                          matched_label_differences=[t-packet for t in matches],
                          matches_resident_packet=packet in matches,
                          matches_preceding_packet=packet-1 in matches))
    return dict(demo_label=row['demo_label'], client_tick=row['client_tick'],
                resident_packet_label=packet, resident_recipe_sha256=epoch['native_data_sha256'],
                vector_count=info['count'], aim_count=len(tasks), tasks=tasks,
                cache_masks_hex=info['masks_raw_hex'], cache_mutex_hex=info['mutex_raw_hex'])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--recipe-epochs', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    nr, native = document(args.observation)
    er, epochs = document(args.recipe_epochs)
    io.require(native['state'] == 'observations_collected' and native['process_exit_code'] == 0 and
               not native['failures'] and all(native[k] for k in ('owned_process_closed', 'source_unchanged',
               'runtime_unchanged', 'adapter_sources_unchanged', 'alias_removed', 'fps_limit_controls_restored')),
               'Successful restored owned diagnostic required')
    io.require(epochs['observation'] == nr and epochs['unambiguous_resident_identity_frames'] == epochs['accepted_frames'],
               'Every resident recipe must match independently')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase diagnostic output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    source = native['demo']
    io.require(pin_demo(source['path']) == source, 'Unchanged original recorded source required')
    rows = [r for window in native['running_windows'] for r in window['rows']]
    io.require(rows and len(rows) == len(epochs['rows']), 'Complete unfiltered sample set required')
    io.require(len({r['pawn'] for r in rows}) == 1, 'Single observed actor required')
    tools, mapping = Toolset(), ResourceIndexMap.current()
    first, last = min(epochs['indexed_packet_labels']), max(epochs['indexed_packet_labels'])
    raw = args.out.with_suffix('.temporary.csv')
    retired = None
    recorded = []
    try:
        io.require(not raw.exists(), 'Fresh temporary pose export required')
        subprocess.run([str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(rows[0]['pawn']),
                        '--from', str(first), '--to', str(last), '--output', str(raw)],
                       check=True, capture_output=True, timeout=120)
        versions = {r['native_version'] for r in epochs['rows']}
        io.require(len(versions) == 1, 'One observed current recipe context required')
        version, = versions
        context = dict(mapping.context(version), recipe_version=version)
        with raw.open(newline='') as stream:
            for r in csv.DictReader(stream):
                label = int(r['tick'])
                data = bytes(int(r['b'+str(i)]) for i in range(int(r['payload_len'])))
                decoded = decode(bytes.fromhex(r['topology_hex']), data, context)
                aim, = [t for t in decoded['tasks'] if t['type_id'] == 14]
                prefix = f"task{aim['index']}.aim."
                fields = {f['name'][len(prefix):]: f['raw'] for f in decoded['payload']['fields']
                          if f['name'].startswith(prefix)}
                recorded.append(dict(packet_label=label, slot=int(r['slot']), data_hex=data.hex(),
                                     member74_raw16=fields['member74.raw16'], member78_raw16=fields['member78.raw16']))
        io.require(len({r['packet_label'] for r in recorded}) == len(recorded) and
                   set(epochs['indexed_packet_labels']) <= {r['packet_label'] for r in recorded},
                   'Complete unique indexed source recipe coverage required')
        by_label = {r['packet_label']: r for r in recorded}
        for row, epoch in zip(rows, epochs['rows']):
            src = by_label[epoch['matched_packet_labels'][0]]
            wire = row['graph_fields']['_observed_recipe_wire']
            io.require(src['data_hex'] == wire['data_hex'] and src['slot'] == wire['active_slot'],
                       'Independent topology export must match every complete resident vector')
        result_rows = [compare(r, e, recorded) for r, e in zip(rows, epochs['rows'])]
        retired = io.pin(raw)
    finally:
        if raw.exists():
            io.ordinary_path(raw, (io.SCRATCH,))
            subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                            'Remove-Item -LiteralPath $env:RUNTIME_AIM_TEMP -ErrorAction Stop'],
                           env={**os.environ, 'RUNTIME_AIM_TEMP': str(raw)}, check=True, capture_output=True)
    tools.check_unchanged()
    io.require(io.pin(args.observation) == nr and io.pin(args.recipe_epochs) == er and
               pin_demo(source['path']) == source, 'Diagnostic inputs changed')
    summary = dict(samples=len(result_rows), aim_counts=dict(collections.Counter(r['aim_count'] for r in result_rows)),
                   current_matches=sum(t['matches_resident_packet'] for r in result_rows for t in r['tasks']),
                   preceding_matches=sum(t['matches_preceding_packet'] for r in result_rows for t in r['tasks']),
                   unique_match_differences=dict(collections.Counter(t['matched_label_differences'][0]
                        for r in result_rows for t in r['tasks'] if len(t['matching_packet_labels']) == 1)),
                   unmatched=sum(not t['matching_packet_labels'] for r in result_rows for t in r['tasks']),
                   ambiguous=sum(len(t['matching_packet_labels']) > 1 for r in result_rows for t in r['tasks']))
    result = dict(schema='runtime-aim-input-correspondence.v1', producer=io.pin(__file__), observation=nr,
                  recipe_epochs=er, source=source, tools=tools.receipt(), resource_map=mapping.reference,
                  codec=io.pin(Path(decode.__code__.co_filename)), summary=summary, recorded_inputs=recorded,
                  rows=result_rows, retired_temporary=retired, offset_applied=False, thresholds_changed=False,
                  execution_or_bone_epoch_qualified=False, conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
