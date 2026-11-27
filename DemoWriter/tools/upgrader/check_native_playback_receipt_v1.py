"""Bind a retained full-playback observation to an audited conversion output."""

import argparse
import math
from pathlib import Path
import re

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939 import validate_native_playback_2000947_v1 as validator
from .demo_file_io_v1 import pin_demo


LEGACY_PRODUCER_SHA = '859226ECD68497DD8BFAFA8C58A148108E7920181E6EF88380D9E832BC469011'
RETAINED_UPGRADER_PRODUCERS = (
    (25144, 'A3DB9D4FDC0F5A04FB8A891DAE543EBDA277B7B8FCE57FE677F750F04ABFD07C'),
    (26648, 'AD60E94FEA0DC1F1E699E197D068BD7F782960DAC013694516C8CC09BCA40F7C'),
)


def checked_fences(row, observed, label, mark):
    barrier = row['seek_barrier']
    observations = barrier['observations']
    io.require(barrier['destination'] == label and barrier['stable_paused_label'] is True
               and barrier['consecutive_exact_readbacks'] == 2 and len(observations) >= 2,
               f'Seek {label} lacks two stable paused readbacks')
    cursor = 0
    for fence in observations[-2:]:
        begin, end = fence['begin'], fence['end']
        io.require(begin.endswith('_BEGIN') and end == begin[:-6]+'_END'
                   and re.fullmatch(r'EXACT_SEEK_[0-9a-f]{32}_BEGIN', begin),
                   f'Seek {label} lacks a valid console fence')
        prefix = f'SENT: echo {begin}\nSENT: demo_marktick\nSENT: echo {end}\n'
        start = observed.find(prefix, cursor)
        opening = observed.find('\n'+begin+'\n', start+len(prefix)-1)
        closing = observed.find('\n'+end+'\n', opening+len(begin)+1)
        fenced = observed[opening:closing+1]
        io.require(start >= cursor and opening >= 0 and closing > opening
                   and fence['actual_paused_label'] == label
                   and fenced.count(mark) == 1
                   and re.findall(r'^Marked tick (\d+) in ', fenced, re.MULTILINE) == [str(label)],
                   f'Seek {label} lacks its exact fenced mark')
        cursor = closing+len(end)+2


def check_observations(report, labels, opening, output, runtime, version, transcript):
    io.require(report['source_sha256'] == output['sha256'],
               'Native playback was captured on different demo bytes')
    io.require(report['runtime_sha256'] == runtime['sha256'] and report['steam_inf'] == version,
               'Native playback was captured on a different CS2 executable or version')
    io.require(report.get('exact_seeks') is False and report.get('seeks_only') is False
               and report.get('fatal_lines') == [] and validator.passed(report, labels)
               and report.get('owned_shutdown', {}).get('quit_sent') is True
               and report.get('owned_shutdown', {}).get('netcon_eof') is True,
               'Complete fatal-free traversal, planned seeks and clean owned shutdown required')
    io.require(report.get('frames_saved') == 0 and report.get('dll_injection') is False
               and report.get('process_memory_writes') == 0 and report.get('engine_function_calls') == 0,
               'Frame-free console playback evidence required')
    rejected_deltas = transcript.count('Ignoring CSVCMsg_UserCommands_t: delta apply failed')
    io.require(rejected_deltas == 0, f'CS2 rejected {rejected_deltas} user-command deltas during playback')
    barrier = report['natural_opening_barrier']
    io.require(type(opening) is int and opening in (0, 1)
               and report['natural_opening_tick'] == barrier['destination'] == opening
               and barrier['stable_paused_label'] is True
               and [row['actual_paused_label'] for row in barrier['observations'][-2:]] == [opening, opening],
               'Stable native opening label differs from the plan')
    elapsed = report['natural_traversal_seconds']
    effective = report['natural_effective_timescale']
    rate = report['natural_timescale']
    io.require(type(rate) is int and rate > 0 and all(math.isfinite(n) and n > 0 for n in (elapsed, effective)),
               'Measured playback duration and rate required')

    alias = Path(report['alias'])
    load = f'SENT: playdemo {alias.stem}'
    segments = transcript.split(load + '\n')
    io.require(len(segments) == 3, 'Natural playback and seek reload must use the same demo alias')
    natural = segments[1]
    start = f"SENT: demo_timescale {rate}\nSENT: demo_resume\n"
    opening_mark = f"Marked tick {opening} in '{alias.name}'\n"
    before_start, started, after_start = natural.partition(start)
    io.require(started and before_start.count(opening_mark) >= 2
               and re.search(r'^Demo playback finished \(', after_start, re.MULTILINE),
               'Console transcript is missing verified start or natural EOF')
    parts = re.split(r'^SENT: demo_goto (\d+) 0 1\n', segments[2], flags=re.MULTILINE)
    io.require([int(label) for label in parts[1::2]] == labels,
               'Console seeks differ from the planned labels')
    for row, observed in zip(report['seeks'], parts[2::2], strict=True):
        label = row['target']
        marked = f"Marked tick {label} in '{alias.name}'\n"
        before_resume, resumed, _ = observed.partition('SENT: demo_timescale 1\nSENT: demo_resume\n')
        io.require(row['resumed_observation_seconds'] > 0 and resumed,
                   f'Seek {label} lacks a 1x resume')
        if report.get('seek_mode') == validator.STABLE_SEEK_MODE:
            checked_fences(row, before_resume, label, marked)
        else:
            io.require(marked in observed and f'Demo Skipping finished at tick {label}\n' in observed,
                   f'Seek {label} lacks its exact mark, acknowledgement or 1x resume')
    io.require('SENT: quit\n' in parts[-1], 'Owned shutdown missing from console transcript')


def checked_playback(output, report_path, plan_path):
    report_ref, report = io.document(report_path)
    plan_ref, plan = io.document(plan_path)
    labels = plan['labels'] if isinstance(plan, dict) else plan
    io.require(isinstance(labels, list) and labels
               and all(type(label) is int and label >= 0 for label in labels), 'Ordered seek labels required')
    opening = plan['opening_tick'] if isinstance(plan, dict) else labels[0]
    producer = io.pin(validator.__file__)
    legacy = dict(producer, sha256=LEGACY_PRODUCER_SHA, bytes=15126)
    previous_stable = dict(producer, bytes=15345, sha256='D92D8EAB943A75F11B2FDA9EA4CA31C3ACE65C97527CB330FEF229AA31D915DA')
    map_aware = dict(producer, bytes=15531,
                     sha256='02183907C9870CCE7FD0CA4AFBB30877B8A284BBBBFB0DDF84532F2C14C6A4E1')
    supported = ((producer, previous_stable, map_aware)
                 if report.get('seek_mode') == validator.STABLE_SEEK_MODE else (legacy,))
    io.require(report['producer'] in supported,
               'Reviewed native playback verifier required')
    runtime = io.pin(io.GAME/'bin/win64/cs2.exe')
    version_ref, content = io.opened(io.GAME/'csgo/steam.inf', keep=True)
    version = content.decode('utf-8').replace('\r\n', '\n')
    log_ref, log = io.opened(report_path.with_name('netcon.private.log'), maximum=8*1024**2, keep=True)
    transcript = '\n'.join(log.decode('utf-8', 'replace').splitlines()) + '\n'
    check_observations(report, labels, opening, output, runtime, version, transcript)
    return dict(report=report_ref, plan=plan_ref, netcon=log_ref, executable=runtime, steam_inf=version_ref,
                demo_sha256=output['sha256'], opening_tick=opening, seek_labels=labels,
                traversal_seconds=report['natural_traversal_seconds'],
                requested_timescale=report['natural_timescale'],
                effective_timescale=report['natural_effective_timescale'])


def checked_resume(receipt_path, report_path, plan_path):
    """Complete the playback check after an already verified offline build."""
    from . import upgrade_weapon_timing_v1 as upgrader

    ref, saved = io.document(receipt_path)
    producer = io.pin(upgrader.__file__)
    retained = tuple(dict(producer, bytes=size, sha256=digest) for size, digest in RETAINED_UPGRADER_PRODUCERS)
    phase = saved.get('status'), saved.get('stage')
    io.require(saved['schema'] == 'weapon-timing-upgrade.v1'
               and saved['producer'] in (producer, *retained)
               and phase in (('OFFLINE_CHECKED_CANDIDATE', 'complete'), ('FAILED', 'native-playback'))
               and saved.get('native_playback_qualified') is False,
               'An offline-checked upgrader receipt awaiting native playback is required')
    source, output = saved['source'], saved['output']
    io.require(pin_demo(source['path']) == source and pin_demo(output['path']) == output,
               'Offline-checked demo or its original source changed')
    roles = {'structural', 'packet_roundtrip', 'light_probe_binding'}
    checks = saved['verification']
    io.require(checks.keys() == roles and all(
        row['exit_code'] == 0 and output['path'] in row['command'] and io.pin(row['log']['path']) == row['log']
        for row in checks.values()), 'Every offline check must bind the same exact output')
    stages = []
    for entry in saved['stages'].values():
        stage_ref, stage = io.document(entry['receipt']['path'])
        io.require(stage_ref == entry['receipt'], 'An offline stage receipt changed')
        if stage.get('output') == output:
            stages.append((stage_ref, stage))
    io.require(len(stages) == 1 and stages[0][1]['source'] == source,
               'One verified final conversion stage must bind the output to its source')
    last_ref, last = stages[0]
    preserved_events = last.get('events_preserved', last.get('original_event_count'))
    io.require(type(preserved_events) is int and preserved_events >= 0
               and saved.get('preserved_events', preserved_events) == preserved_events,
               'Final stage and offline receipt event counts differ')
    proof = checked_playback(output, report_path, plan_path)
    io.require(pin_demo(output['path']) == output and io.pin(ref['path']) == ref,
               'Offline build inputs changed during playback verification')
    return dict(schema='resumed-native-playback-upgrade.v1', status='PLAYBACK_CHECKED_CANDIDATE',
                producer=io.pin(__file__), offline_receipt=ref, final_stage=last_ref, source=source,
                output=output, preserved_events=preserved_events, verification=checks,
                native_playback=proof, native_playback_qualified=True, promoted=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('receipt', 'native', 'seek-plan', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    io.require(not args.out.exists(), 'A fresh qualification receipt is required')
    from .apply_grounded_fade_cohort_v1 import dump
    print(dump(args.out, checked_resume(args.receipt, args.native, args.seek_plan)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
