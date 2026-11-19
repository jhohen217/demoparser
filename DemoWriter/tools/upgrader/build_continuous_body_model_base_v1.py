"""Apply the existing weapon and Nuke model rules to the continuous rebuild."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, payload, wire
from .numeric_report_io_v1 import document
from .repair_inherited_weapon_models_v1 import repair as repair_weapons
from .repair_nuke_brush_models_v1 import repair as repair_windows


def envelope_and_static_frames(reference, rebuilt):
    reference_frames = list(wire.frames(reference))
    rebuilt_frames = list(wire.frames(rebuilt))
    io.require(len(reference_frames) == len(rebuilt_frames), 'Timing base frame count differs')
    entity_frames = 0
    for left, right in zip(reference_frames, rebuilt_frames):
        kind = left[1] & ~64
        io.require((kind, left[2]) == (right[1] & ~64, right[2]), 'Timing base frame order differs')
        if kind in (7, 13):
            entity_frames += 1
        else:
            io.require(payload(left) == payload(right), f'Timing base non-entity frame differs: {kind}, {left[2]}')
    return len(reference_frames), entity_frames


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('rebuild', 'rebuild-audit', 'reference-timing-base', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    rebuild_ref, rebuild = document(args.rebuild)
    audit_ref, audit = document(args.rebuild_audit)
    io.require(audit['rebuild'] == rebuild_ref and audit['all_rebuilt_body_roles_exact']
               and audit['all_living_source_labels_exact'], 'Checked whole-history rebuild required')
    source = rebuild['runs']['converted_body']['output']
    encoded_ref, encoded = document(Path(rebuild['encoded_input']['path']))
    io.require(encoded_ref == rebuild['encoded_input'], 'Encoded source role changed')
    original = encoded['original_source']
    reference = pin_demo(args.reference_timing_base)
    io.require(pin_demo(source['path']) == source and pin_demo(original['path']) == original,
               'Original or rebuilt demo changed')
    tools = Toolset()
    args.out.mkdir()
    weapons = args.out / 'weapons.dem'
    output = args.out / 'candidate.dem'
    weapon_receipt, weapon_report = repair_weapons(Path(source['path']), args.out / 'weapons', weapons, toolset=tools)
    window_receipt, window_report = repair_windows(
        weapons, args.out / 'windows', output,
        Path(__file__).parent / 'profiles/nuke_windows_2000943.json', toolset=tools,
    )
    frames, entity_frames = envelope_and_static_frames(read_demo(args.reference_timing_base), read_demo(output))
    original_events = event_rows(Path(original['path']))
    io.require(event_rows(output) == original_events == event_rows(args.reference_timing_base),
               'Events must equal original and timing reference')
    tools.check_unchanged()
    io.require(pin_demo(source['path']) == source and pin_demo(args.reference_timing_base) == reference,
               'Base inputs changed')
    result = dict(schema='continuous-body-model-base.v1', producer=io.pin(__file__), rebuild=rebuild_ref,
                  rebuild_audit=audit_ref, encoded=encoded_ref, source=source, original=original,
                  reference_timing_base=reference, output=pin_demo(output),
                  weapon_repair=weapon_receipt, window_repair=window_receipt,
                  weapon_model_writes=weapon_report['writes'], window_model_writes=window_report['writes'],
                  frames=frames, entity_frames=entity_frames, events_exact=len(original_events),
                  packet_envelope_matches_original_timing_base=True, conversion_qualified=False)
    receipt = args.out / 'result.json'
    with receipt.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(dict(receipt=io.pin(receipt), output=result['output'], frames=frames,
                          weapon_model_writes=result['weapon_model_writes'], window_model_writes=result['window_model_writes'])))


if __name__ == '__main__':
    main()
