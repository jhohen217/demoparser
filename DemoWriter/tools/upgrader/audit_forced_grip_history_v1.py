"""Cold-replay a historical source proof with the forced-switch grip bound.

This deliberately reads the exact historical profiles as historical data. It
does not admit them as installed production profiles, write a DEM or infer a
graph reset. The old complete convergence witness must reproduce exactly.
"""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import build_full_living_body_aim_pilot_v1 as B
from .qualify_opening_body_history_v1 import metadata, row_inputs
from .source_body_history_admission_v1 import HistoryAdmission as OldAdmission
from .source_body_history_admission_v2 import HistoryAdmission


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--qualification', type=Path, required=True)
    parser.add_argument('--pawn', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    B.fresh_directory(args.out)
    qualification_ref, qualification = io.document(args.qualification)
    plan_ref, plan = io.document(qualification['plan']['path'])
    io.require(plan_ref == qualification['plan'], 'Exact historical proof plan required')
    entry, = [r for r in qualification['actors'] if r['actor']['pawn'] == args.pawn]
    base, overlay_qualification, clips, rules, dependencies = metadata(plan)
    resource_ref, resource_document = io.document(qualification['current_resources']['path'])
    context_ref, context_document = io.document(qualification['current_contexts']['profile']['path'])
    io.require(resource_ref == qualification['current_resources']
               and context_ref == qualification['current_contexts']['profile'], 'Exact historical profile data required')
    # Pure constructors/methods only: never call current(), check_unchanged() or
    # receipt() on these historical profile interpretations.
    mapping = B.ResourceIndexMap(resource_document)
    contexts = B.AimWeaponContexts()
    contexts._weapons = {name: (r['category'], r['type']) for name, r in context_document['weapons'].items()}
    action_ref, actions = io.document(entry['actions']['path'])
    io.require(action_ref == entry['actions'], 'Exact source action history required')
    source = Path(qualification['source']['path'])
    io.require(B.pin_demo(source) == qualification['source'], 'Historical canonical source changed')
    tools = B.Toolset()
    args.out.mkdir()
    raw = args.out/'temporary-source.csv'
    command = [str(tools.tool('demo-writer')), 'pose', str(source), '--entity', str(args.pawn),
               '--from', str(entry['first_modeled_update']), '--to', str(entry['admitted_emission_start']),
               '--output', str(raw)]
    process = subprocess.run(command, check=True, capture_output=True, text=True, timeout=120)
    model = B.SourceBodyAimValues(contexts, B.AimEventInputs(clips, rules),
        pawn_wire=entry['actor']['pawn_wire'], interval=base['interval'], settings=overlay_qualification['settings'],
        initial_context=contexts.cold_context(), initial_hand_enabled=False,
        initial_action_active=False, initial_recovery_active=False)
    proof_settings = dict(interval=base['interval'], settings=overlay_qualification['settings'])
    old, current = OldAdmission(contexts, **proof_settings), HistoryAdmission(contexts, **proof_settings)
    previous_header, action_index, first_ready = None, 0, None
    retained = []
    with raw.open(newline='') as stream:
        for row in csv.DictReader(stream):
            if row['life_state'] != '0': continue
            tick = int(row['tick'])
            while action_index+1 < len(actions['changes']) and actions['changes'][action_index+1]['tick'] <= tick:
                action_index += 1
            action = actions['changes'][action_index]
            header, samples, has_aim = row_inputs(row, base['source_context'], mapping)
            io.require(has_aim and action['current_phase_available']
                       and (previous_header is None or header >= previous_header), 'Continuous qualified source updates required')
            if header == previous_header: continue
            value = model.advance(tick, pawn_wire=entry['actor']['pawn_wire'], weapon=action['weapon'],
                                  kind=action['kind'], phase=action['phase'], samples=samples)
            flags = {k: value['event_inputs'][k] for k in ('hand_enabled', 'action_active', 'action_ending')}
            for certificate in (old, current): certificate.advance(tick, weapon=action['weapon'], **flags)
            previous_header = header
            if current.ready:
                if first_ready is None: first_ready = tick
                retained.append(dict(tick=tick, body_header=header, source_inputs=value,
                                     certificate=current.receipt(), scalar_snapshot=model.snapshot()))
    io.require(old.receipt() == entry['warmup_witness']['certificate']
               and model.snapshot() == entry['warmup_witness']['representative'],
               'The entire original full-history witness must reproduce exactly')
    io.require(first_ready is not None, 'A complete new model-convergence witness required')
    raw_ref = io.pin(raw)
    dependencies += [plan_ref, resource_ref, context_ref, action_ref]
    io.require(all(io.pin(r['path']) == r for r in dependencies)
               and B.pin_demo(source) == qualification['source'], 'Replay input changed')
    tools.check_unchanged()
    result = dict(schema='historical-forced-grip-convergence-audit.v1', producer=io.pin(__file__),
        qualification=qualification_ref, source=qualification['source'], pawn=entry['actor'],
        dependencies=dependencies, tools=tools.receipt(), export_command=command,
        export_exit_code=process.returncode, temporary_export=raw_ref,
        old_full_witness_reproduced_exactly=True, old_full_admission=entry['admitted_emission_start'],
        new_model_full_admission=first_ready, newly_known_scalar_rows=retained,
        proof_producer=io.pin(Path(__file__).with_name('source_body_history_admission_v2.py')),
        historical_profiles_used_only_as_historical_data=True,
        installed_production_profiles_admitted=False, graph_initialization_inferred=False,
        new_demo_written=False, native_pending=True, conversion_qualified=False)
    # Check the exact ordinary file and exclusive access before retiring only
    # this script's closed, generated CSV. Preserve it on any failed audit.
    io.ordinary_path(raw, (io.SCRATCH,))
    with raw.open('rb') as stream: io.require(len(stream.read()) == raw_ref['bytes'], 'Export changed')
    cleanup = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
        '$p=$env:UPGRADER_HISTORY_TEMP; '
        '$f=[System.IO.File]::Open($p,[System.IO.FileMode]::Open,[System.IO.FileAccess]::Read,[System.IO.FileShare]::None); '
        '$f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop'],
        env={**os.environ, 'UPGRADER_HISTORY_TEMP': str(raw)}, capture_output=True, text=True, check=True)
    io.require(not raw.exists(), 'Temporary source export remains')
    result.update(temporary_export_retired=True, cleanup_exit_code=cleanup.returncode)
    with (args.out/'result.json').open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2); stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out/'result.json'), old_admission=entry['admitted_emission_start'],
                          new_model_admission=first_ready, rows=len(retained), native_pending=True)))


if __name__ == '__main__':
    main()
