"""Replay a source-built body chain on its verified legacy conversion receiver."""

import argparse
from pathlib import Path
import re
import subprocess

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .check_native_playback_receipt_v1 import checked_playback
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document


SCHEMA = 'verified-source-body-chain.v1'
OPERATIONS = {
    'scene-angles': ('schedule-body-timeline-v1.exe',
                     '8D1E192CF89D1699EBC5C80331DD2D0548A0A490F562E1967BE8890113516AC5', ()),
    'body-recipes': ('write-compiled-body-stream-v1.exe',
                     'A87F84D1A8F5C42DB26FD646E28671F952B666BBEF47D9D624169316312124B7', ()),
    'aim-fields': ('schedule-entity-fields-replace.exe',
                   'DB5BDB0D1BD0A37BD8796E9C7DD3FCCD7BD005F369D12D34D319E7B9CDB1B55E',
                   ('--replace-existing-delta-writes',)),
    'root-offsets': ('schedule-entity-fields-quantized.exe',
                     '235200440DF9DA7AF11D17B09263F48F09085AF21BB89AA3A4870DC02EFFE0EF', ('apply',)),
}


def identity(ref):
    """A replay binds bytes, allowing the same demo at a different path."""
    return {name: ref[name] for name in ('bytes', 'sha256')}


def validate_identity(ref):
    io.require(set(ref) == {'bytes', 'sha256'} and type(ref['bytes']) is int and ref['bytes'] > 0
               and re.fullmatch('[0-9A-F]{64}', ref['sha256']), 'Valid file identity required')


def read_retained(reference):
    actual, value = document(reference['path'])
    io.require(actual == reference, 'Body-chain evidence changed')
    return value


def checked_steps(chain, source, receiver):
    io.require(chain['schema'] == SCHEMA and chain['source'] == identity(source)
               and chain['receiver'] == identity(receiver),
               'Body chain requires the exact original source and receiver bytes')
    operations = chain['steps']
    io.require(isinstance(operations, list) and 1 <= len(operations) <= 16,
               'A bounded sequence of body stages is required')
    current = chain['receiver']
    for stage in operations:
        validate_identity(stage['output'])
        io.require(stage['input'] == current and stage['input'] != stage['output'],
                   'Body chain has a gap or no-op')
        operation = stage['operation']
        io.require(operation in OPERATIONS, 'Unsupported body replay operation')
        name, digest, prefix = OPERATIONS[operation]
        tool = stage['tool']
        io.require(Path(tool['path']).name == name and tool['sha256'] == digest
                   and io.pin(tool['path']) == tool, 'Reviewed body writer required')
        schedule = stage['schedule']
        io.require(Path(schedule['path']).suffix.lower() == '.json'
                   and io.pin(schedule['path']) == schedule, 'Exact body schedule required')
        if operation == 'body-recipes':
            io.require(read_retained(schedule)['base_demo_sha256'] == current['sha256'],
                       'Body recipe schedule binds a different receiver')
        current = stage['output']
        yield stage, prefix
    io.require(chain['output'] == current, 'Last body stage does not match the verified output')


def read_pose(chain, runtime):
    evidence = chain['native_pose']
    comparison = read_retained(evidence['comparison'])
    io.require(comparison['readback'] == evidence['readback'] and comparison['frames_saved'] == 0
               and comparison['promoted'] is False, 'Exact numeric pose comparison required')
    report = read_retained(evidence['readback'])
    loaded_client = report['modules']['client.dll']
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(identity(report['demo']) == chain['output'] and report['state'] == 'observations_collected'
               and report['runtime'] == runtime and identity(loaded_client) == identity(client)
               and report['owned_process_closed'] and report['source_unchanged']
               and report['runtime_unchanged'] and report['alias_removed']
               and report['process_exit_code'] == 0 and report['frames_saved'] == 0 and not report['failures'],
               'Completed pose run must bind the verified demo')
    observed = [(row['age'], row['phase']) for row in comparison['observations']]
    io.require(bool(observed) and len(set(observed)) == len(observed), 'Distinct numeric pose phases required')
    # Keep the evidence scoped to the captured pose interval.
    return dict(evidence, client=client, phase_count=len(observed), age_range=[min(t for t, _ in observed),
                                                               max(t for t, _ in observed)])


def replay(directory, source, receiver, chain_ref, chain):
    stages = list(checked_steps(chain, source, receiver))
    play = chain['native_playback']
    for name in ('report', 'seek_plan'):
        io.require(io.pin(play[name]['path']) == play[name], 'Native playback evidence changed')
    playback = checked_playback(chain['output'], Path(play['report']['path']), Path(play['seek_plan']['path']))
    io.require(playback['report'] == play['report'] and playback['plan'] == play['seek_plan']
               and playback['netcon'] == play['netcon'], 'Native playback receipt no longer matches')
    pose = read_pose(chain, playback['executable'])

    fresh_directory(directory)
    directory.mkdir(exist_ok=False)
    current = Path(receiver['path'])
    generated = set()
    completed = []
    try:
        for index, (step, options) in enumerate(stages, 1):
            role = f"{index:02d}-{step['operation']}"
            final = index == len(stages)
            output = directory / ('candidate.dem' if final else role+'.dem')
            generated.add(output)
            command = [step['tool']['path'], *options, str(current), step['schedule']['path'], str(output)]
            proc = subprocess.run(command, capture_output=True, timeout=240)
            log = directory / (role + '.log')
            log.write_bytes(proc.stdout + proc.stderr)
            proc.check_returncode()
            actual = pin_demo(output)
            io.require(identity(actual) == step['output'], f'{role} produced different demo bytes')
            completed.append(dict(operation=step['operation'], writer=step['tool'], schedule=step['schedule'],
                                  output=actual, log=io.pin(log)))
            if current in generated:
                retire(current, directory)
                generated.remove(current)
            current = output
        original_events = event_rows(Path(source['path']))
        io.require(len(original_events) == chain['preserved_events'] and event_rows(current) == original_events,
                   'Original game events changed during body replay')
        io.require(io.pin(chain_ref['path']) == chain_ref and pin_demo(receiver['path']) == receiver
                   and pin_demo(source['path']) == source, 'Body replay inputs changed')
        for stage, _ in stages:
            io.require(io.pin(stage['schedule']['path']) == stage['schedule']
                       and io.pin(stage['tool']['path']) == stage['tool'], 'Body replay dependency changed')
        native_inputs = (*play.values(), *chain['native_pose'].values(), playback['executable'],
                         playback['steam_inf'], pose['client'])
        io.require(all(io.pin(ref['path']) == ref for ref in native_inputs), 'Native evidence or runtime changed')
        receipt = dict(schema='reapplied-source-body-chain.v1', source=source, input=receiver,
                       output=completed[-1]['output'], plan=chain_ref, stages=completed,
                       events_preserved=len(original_events), native_playback=playback, native_pose=pose,
                       temporary_replays_retired=len(stages)-1, promoted=False)
        receipt['producer'] = io.pin(__file__)
        return dump(directory/'receipt.json', receipt)
    except Exception:
        for output in generated:
            if output.is_file():
                retire(output, directory)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ('source', 'receiver', 'plan', 'out'):
        parser.add_argument('--'+key, type=Path, required=True)
    args = parser.parse_args(argv)
    plan_ref, plan = document(args.plan)
    print(replay(args.out, pin_demo(args.source), pin_demo(args.receiver), plan_ref, plan))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
