"""Isolate the authored AWP mesh choice in a static baseline diagnostic."""

import argparse
import json
from pathlib import Path

from tools import replace_instancebaseline as wire

from .audit_network_baseline_updates_v1 import replay
from .build_awp_subclass_trial_2000947_v1 import store
from .build_static_weapon_baseline_model_trial_v1 import inspect_baseline, rewrite
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory


def value_bits(raw):
    bits = wire.bitarray(endian='little')
    bits.frombytes(raw)
    return bits


def replace_values(raw, fields, chosen):
    original = [value_bits(bytes.fromhex(row['bits']))[:row['bit_length']] for row in fields]
    model, = [i for i, row in enumerate(fields) if row['name'].endswith('.m_hModel')]
    bits = value_bits(raw)
    anchor, = bits.search(original[model])
    offset = anchor-sum(map(len, original[:model]))
    io.require(offset >= 0 and 0 <= len(bits)-offset-sum(map(len, original)) < 8,
               'Decoded value sequence does not span the baseline')
    expected = []
    replaced = set()
    for row, encoded in zip(fields, original, strict=True):
        end = offset+len(encoded)
        io.require(bits[offset:end] == encoded, 'Decoded baseline field offset differs')
        path = tuple(row['path'])
        if path in chosen:
            old, new, raw_value = chosen[path]
            replacement = value_bits(raw_value)
            io.require(row['value'] == old and len(replacement) == len(encoded), 'Exact same-width mesh value required')
            bits[offset:end] = replacement
            row = dict(row, value=new, bits=raw_value.hex())
            replaced.add(path)
        expected.append(row)
        offset = end
    io.require(replaced == chosen.keys(), 'Both chosen mesh fields required')
    return bits.tobytes(), expected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('model-trial', 'mesh-evidence', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    out = fresh_directory(args.out)
    trial_ref, trial = io.document(args.model_trial)
    mesh_ref, mesh = io.document(args.mesh_evidence)
    plan_ref, plan = io.document(trial['input_plan']['path'])
    census_ref, census = io.document(trial['snapshot_census']['path'])
    source = pin_demo(trial['source_demo']['path'])
    io.require(trial['schema'] == 'static-weapon-baseline-model-trial.v1'
               and trial['probe']['weapon_class'] == 'CWeaponAWP'
               and trial['input_plan'] == plan_ref and source == plan['candidate'] == trial['source_demo']
               and trial['snapshot_census'] == census_ref,
               'Verified original AWP class baseline required')
    by_group = {r['mesh']: r for r in mesh['metadata']['named_choice_groups']['body']}
    legacy, hd = by_group['body_legacy'], by_group['body_hd']
    io.require((legacy['mask_bit'], legacy['choice'], hd['mask_bit'], hd['choice']) == (1, 1, 0, 0),
               'Installed AWP legacy and HD group proof required')
    row, = [r for r in census['rows'] if r['demo'] == source]
    tool = Path(census['inspector']['path'])
    original = Path(row['baseline']['path'])
    io.require(io.pin(original) == row['baseline'] and io.pin(tool) == census['inspector'],
               'Baseline decoder evidence changed')
    old = original.read_bytes()
    fields = inspect_baseline(tool, source['path'], original, row['class_id'])
    chosen = {(4, 23): ('U64(2)', 'U64(1)', wire.encvar(1)), (4, 24, 0): ('I32(1)', 'I32(0)', wire.encvar(0))}
    new, expected = replace_values(old, fields, chosen)
    raw = read_demo(source['path'])
    updates, _ = replay(raw)
    key = str(row['class_id'])
    io.require(all(e['key'].split(':')[0] != key for e in updates), 'AWP network baseline updates are unsupported')
    out.mkdir()
    blob = out/'hd-baseline.bin'
    with blob.open('xb') as stream:
        stream.write(new)
    io.require(inspect_baseline(tool, source['path'], blob, row['class_id']) == expected,
               'Independent mesh baseline decode differs')
    target = out/'candidate.dem'
    count, changed = rewrite(raw, target, key.encode('ascii'), old, new)
    io.require(replay(read_demo(target))[0] == updates and changed == trial['changed_frames']
               and pin_demo(source['path']) == source, 'Baseline copy scope, updates or source changed')
    candidate = pin_demo(target)
    receipt = store(out/'receipt.json', dict(schema='awp-mesh-baseline-trial.v1', producer=io.pin(__file__),
        model_trial=trial_ref, mesh_evidence=mesh_ref, input_plan=plan_ref, original=source, candidate=candidate,
        body_group_before=legacy, body_group_after=hd, baseline=io.pin(blob),
        frames=count, changed_frames=changed, exact_nonmesh_baseline=True,
        conversion_qualified=False, promoted=False))
    store(out/'probe-plan.json', dict(plan, candidate=candidate, mesh_baseline_trial=receipt))
    print(json.dumps(dict(receipt=receipt, candidate=candidate, changed_frames=len(changed))))


if __name__ == '__main__':
    main()
