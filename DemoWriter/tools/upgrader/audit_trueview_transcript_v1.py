"""Separate TrueView playback warnings from opening and seek warnings."""

import argparse
from collections import Counter
from pathlib import Path
import re

from .apply_grounded_fade_cohort_v1 import dump
from .check_native_playback_receipt_v1 import checked_playback
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo


MISSING = re.compile(r'TrueView found no newly executed command for slot (\d+) in \d+ consecutive snapshots\.\s+'
                     r'Snapshot tick (\d+), last executed command (-?\d+), last created command (-?\d+)\.')


def warning_summary(text):
    rows = [tuple(map(int, match.groups())) for match in MISSING.finditer(text)]
    snapshots = Counter((slot, tick) for slot, tick, _, _ in rows)
    return dict(
        active_slots=sorted(set(map(int, re.findall(r'TrueView active for slot (\d+)', text)))),
        missing_execution=len(rows),
        unresolved_lookahead=text.count("TrueView can't determine last executed command"),
        target_time_reversals=text.count('TrueView target time going in reverse'),
        rejected_deltas=text.count('Ignoring CSVCMsg_UserCommands_t: delta apply failed'),
        distinct_missing_snapshots=len(snapshots),
        first_missing_snapshot=list(rows[0]) if rows else None,
        last_missing_snapshot=list(rows[-1]) if rows else None,
        repeated_missing_snapshot=max(snapshots.values(), default=0),
        missing_by_slot=dict(sorted(Counter(slot for slot, _, _, _ in rows).items())),
    )


def playback_sections(transcript, alias, rate):
    runs = transcript.split(f'SENT: playdemo {Path(alias).stem}\n')
    io.require(len(runs) == 3, 'Natural playback and seek replay transcripts required')
    opening, started, playing = runs[1].partition(f'SENT: demo_timescale {rate}\nSENT: demo_resume\n')
    through_eof, ended, closing = playing.partition('Demo playback finished (')
    io.require(started and ended, 'Requested-rate playback and EOF markers required')
    return dict(initialization=runs[0], natural_opening=opening, natural_playback=through_eof,
                after_eof=closing, seek_replay=runs[2])


def audit(demo_path, native_path, plan_path):
    demo = pin_demo(demo_path)
    proof = checked_playback(demo, native_path, plan_path)
    report_ref, report = io.document(native_path)
    log_ref, raw = io.opened(native_path.with_name('netcon.private.log'), 8*1024**2, keep=True)
    io.require(proof['report'] == report_ref and proof['netcon'] == log_ref
               and pin_demo(demo_path) == demo, 'Demo or native evidence changed during the audit')
    transcript = '\n'.join(raw.decode('utf8', 'replace').splitlines()) + '\n'
    sections = playback_sections(transcript, report['alias'], proof['requested_timescale'])
    return dict(schema='native-trueview-transcript-audit.v1', producer=io.pin(__file__), demo=demo, playback=proof,
                phases={phase: warning_summary(text) for phase, text in sections.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path)
    for key in ('native', 'seek-plan', 'out'):
        parser.add_argument('--'+key, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        io.ordinary_path(args.out.parent, (io.SCRATCH,))
        result = dump(args.out, audit(args.demo, args.native, args.seek_plan))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f'TrueView transcript audit failed: {error}\n')
    print(result)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
