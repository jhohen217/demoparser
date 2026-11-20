"""Compare paused client recipe bytes with the audited checkpoint carry."""

import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_r22_network_contact_v1 import paired_run


def recipe_with_edits(payload, edits):
    value = int.from_bytes(payload, 'little')
    selected = 0
    for field in edits:
        offset, width = field['offset'], field['width']
        mask = (1 << width) - 1
        bits = mask << offset
        io.require(offset + width <= len(payload) * 8 and not bits & selected and
                   (value >> offset) & mask == field['raw'] and 0 <= field['after'] <= mask,
                   'Checkpoint proof edit does not match the parent recipe')
        selected |= bits
        value = (value & ~bits) | (field['after'] << offset)
    return value.to_bytes(len(payload), 'little')


def score(edit_path, plan_path, collection_path, native_path):
    edit_ref, edit = document(edit_path)
    plan_ref, plan = document(plan_path)
    collection_ref, collection = document(collection_path)
    native_ref, run = paired_run(native_path, edit['candidate'], 1, fixed_cadence=False)
    probe_ref, probe = document(run['weapon_probe_plan']['path'])
    checkpoints = edit['checkpoints']
    io.require(checkpoints and plan['ordered_checkpoints'] == checkpoints and
               plan['paired_held_state'] and plan['parent'] == edit['parent'] == collection['demo'] and
               plan['source'] == edit['original'] and edit['source_cycle']['proof'] == plan['clock'] and
               plan['pawn'] == edit['pawn'] and plan['first'] == edit['first'] and
               plan['stop'] == edit['restored_publication'] and collection_ref in edit['admission'] and
               probe_ref == run['weapon_probe_plan'] and probe['carry'] == edit_ref and
               probe['paired_plan'] == plan_ref and probe['candidate'] == edit['candidate'],
               'Native checkpoint observations must match the checked repair lineage')
    window, = [window for window in collection['windows']
               if (window['edge']['pawn'], window['edge']['serial'], window['edge']['tick']) ==
               (edit['pawn'], edit['serial'], edit['first'])]
    parent = {row['tick']: bytes.fromhex(row['payload']) for row in window['rows']}
    changes = {row['tick']: row['edits'] for row in edit['changed_publications']}
    points = plan['checkpoint_probes']
    io.require(not run.get('running_windows') and len(run['samples']) == len(points) and
               run['fps_limit_controls_restored'] and run['source_plan_unchanged'] and
               set(checkpoints) <= {p['tick'] for p in points}, 'Complete paused checkpoint samples required')
    rows = []
    for point, sample in zip(points, run['samples'], strict=True):
        actor, = sample['actors']
        tick = point['tick']
        wire = actor['task_wire_state']
        actual = bytes.fromhex(wire['candidate_dynamic_data_hex'])
        expected = recipe_with_edits(parent[tick], changes.get(tick, []))
        io.require(point in probe['points'] and sample['requested_tick'] == sample['actual_paused_console_label'] == tick and
                   sample['console_label_stable'] and sample['observer_target_bracketed'] and
                   actor['source_wire_handle'] == point['pawn_wire_handle'] and
                   actor['active_weapon_wire_handle'] == point['handle'] and
                   wire['version'] == 2 and wire['two_pass_equal'] and wire['vector_data_read'],
                   f'Checkpoint seek read did not retain the source pawn and held weapon at {tick}')
        io.require(actual == expected, f'Native recipe differs from the audited publication at {tick}')
        rows.append(dict(tick=tick, is_checkpoint=tick in checkpoints, payload_hex=actual.hex(),
                         differs_from_parent=actual != parent[tick]))
    return dict(schema='checkpoint-phase-seek-comparison.v1', producer=io.pin(__file__),
                edit=edit_ref, plan=plan_ref, collection=collection_ref, native=native_ref,
                checkpoint_labels=checkpoints, exact_native_recipe_rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('edit', 'plan', 'collection', 'native', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    result = score(args.edit, args.plan, args.collection, args.native)
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(args.out), flush=True)


if __name__ == '__main__':
    main()
