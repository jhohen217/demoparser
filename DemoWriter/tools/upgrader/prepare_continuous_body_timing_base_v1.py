"""Prepare the checked continuous-body rebuild for the installed Nuke asset set."""

import argparse
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, repair_class_baselines
from .repair_nuke_legacy_precache_v1 import repair_precache
from .source_recoil_tick_repair_v1 import main as repair_recoil


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--body-base', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    base_ref, base = io.document(args.body_base)
    io.require(base.get('schema') == 'continuous-body-model-base.v1'
               and base.get('packet_envelope_matches_original_timing_base') is True,
               'Checked continuous body base required')
    audit_ref, audit = io.document(base['rebuild_audit']['path'])
    io.require(audit_ref == base['rebuild_audit'] and audit['rebuild'] == base['rebuild']
               and audit['all_rebuilt_body_roles_exact'] and audit['all_living_source_labels_exact'],
               'Checked continuous body history required')
    original = base['original']
    parent = base['output']
    io.require(pin_demo(original['path']) == original and pin_demo(parent['path']) == parent,
               'Continuous body base inputs changed')
    original_events = event_rows(Path(original['path']))
    io.require(len(original_events) == base['events_exact']
               and event_rows(Path(parent['path'])) == original_events,
               'Continuous body base events differ from the original')
    args.out.mkdir()
    tools = Toolset()
    recoil_dir = args.out/'recoil'
    repair_recoil(['--original', original['path'], '--candidate', parent['path'], '--out', str(recoil_dir)])
    recoil_ref, recoil = io.document(recoil_dir/'result.json')
    io.require(recoil['original'] == original and recoil['parent'] == parent
               and pin_demo(recoil['candidate']['path']) == recoil['candidate'],
               'Recoil stage output changed')
    baseline_demo = args.out/'class-baselines.dem'
    baseline = repair_class_baselines(original, Path(recoil['candidate']['path']), args.out/'class-model-baselines',
                                      baseline_demo)
    candidate = args.out/'candidate.dem'
    precache = repair_precache(baseline_demo, candidate, args.out/'legacy-precache', tools)
    output = pin_demo(candidate)
    io.require(precache['output'] == output and event_rows(candidate) == original_events,
               'Prepared body base events differ from the original')
    reader = tools.tool('demo-writer')
    checks = {}
    for name, options in (
        ('structural', ['verify']),
        ('packet_roundtrip', ['roundtrip', '--limit', '100000000', '--include-full-packets']),
    ):
        command = [str(reader), *options, str(candidate)]
        audit = subprocess.run(command, capture_output=True, timeout=300)
        log = args.out/(name+'.log')
        log.write_bytes(audit.stdout+audit.stderr)
        io.require(audit.returncode == 0, 'Prepared body base '+name+' failed')
        checks[name] = dict(command=command, exit_code=audit.returncode, log=io.pin(log))
    tools.check_unchanged()
    io.require(pin_demo(original['path']) == original and pin_demo(parent['path']) == parent
               and io.pin(args.body_base) == base_ref, 'Body base inputs changed during preparation')
    result = dict(schema='continuous-body-checked-timing-base.v1', status='OFFLINE_CHECKED_CANDIDATE',
                  producer=io.pin(__file__), source=original, output=output, body_base=base_ref,
                  recoil=recoil_ref, class_model_baselines=baseline, legacy_precache=precache,
                  checks=checks, preserved_game_events=len(original_events), conversion_qualified=False)
    receipt = args.out/'receipt.json'
    with receipt.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(receipt=io.pin(receipt), output=output, events=len(original_events))))


if __name__ == '__main__':
    main()
