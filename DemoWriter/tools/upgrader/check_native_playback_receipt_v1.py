"""Bind a retained full-playback observation to an audited conversion output."""

import math
from pathlib import Path
import re

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939 import validate_native_playback_2000947_v1 as validator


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
        io.require(row['resumed_observation_seconds'] > 0 and marked in observed
                   and f'Demo Skipping finished at tick {label}\n' in observed
                   and 'SENT: demo_timescale 1\nSENT: demo_resume\n' in observed,
                   f'Seek {label} lacks its exact mark, acknowledgement or 1x resume')
    io.require('SENT: quit\n' in parts[-1], 'Owned shutdown missing from console transcript')


def checked_playback(output, report_path, plan_path):
    report_ref, report = io.document(report_path)
    plan_ref, plan = io.document(plan_path)
    labels = plan['labels'] if isinstance(plan, dict) else plan
    io.require(isinstance(labels, list) and labels
               and all(type(label) is int and label >= 0 for label in labels), 'Ordered seek labels required')
    opening = plan['opening_tick'] if isinstance(plan, dict) else labels[0]
    io.require(report['producer'] == io.pin(validator.__file__), 'Reviewed native playback verifier required')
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
