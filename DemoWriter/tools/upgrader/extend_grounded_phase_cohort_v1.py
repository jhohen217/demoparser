"""Compose a tested relaxed phase window with an audited grounded fade cohort."""

import argparse
from pathlib import Path
import subprocess

from .apply_grounded_fade_cohort_v1 import dump
from .compose_grounded_fades_v1 import expected_frames, verify_composition
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.validate_native_playback_2000947_v1 import exact_seeks_passed, passed
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document
from .score_r22_network_contact_v1 import paired_run


def combine_schedule(cohort, base, part, extra):
    first, stop = part['first'], part['restored_publication']
    io.require(first < stop and all(
        (stop < r['first'] or first > r['stop']) and not any(first <= t <= stop for t in r['checkpoints'])
        for r in cohort['components']), 'Phase windows overlap, including restoration or a checkpoint')
    io.require(base and extra and all(not first <= w['tick'] <= stop for w in base),
               'Retained schedule crosses the additional window')
    cells = []
    for w in extra:
        path, value = w['field_path'], w['value']
        io.require(first <= w['tick'] <= stop and (w['entity_index'],w['serial']) == (part['pawn'],part['serial'])
                   and len(path) == 3 and path[:2] == [9,33] and 0 <= path[2] <= 255
                   and value['type'] == 'u32' and 0 <= value['value'] <= 255,
                   'Additional window has an invalid recipe write')
        cells.append((w['tick'],path[2]))
    io.require(cells == sorted(set(cells)), 'Additional recipe cells must be unique and ordered')
    return [w for w in base if w['tick'] < first] + extra + [w for w in base if w['tick'] > stop]


def checked_playback(path, demo, gate):
    ref, run = document(path)
    seeks = [row['target'] for row in run['seeks']]
    io.require(seeks and gate(run, seeks) and run['frames_saved'] == 0 and
               (run['source'],run['source_sha256']) == (demo['path'],demo['sha256']) and
               'ClientVersion=2000948' in run['steam_inf'].splitlines(),
               'Exact completed cohort playback required')
    return ref


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('cohort','full','exact','component','native-trials','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    cohort_ref, cohort = document(args.cohort)
    component_ref, component = document(args.component)
    trial_ref, trials = document(args.native_trials)
    parent, source, base = (cohort[k] for k in ('parent','original','candidate'))
    writer, component_demo = (component[k] for k in ('writer','candidate'))
    checks = component['checks']
    io.require(cohort['schema'] == 'grounded-fade-cohort.v1' and cohort['retained_frames_byte_exact'] and
               cohort['checks']['parent_outside_windows_byte_exact'] and
               component['schema'] == 'grounded-bank-phase-carry-window.v1' and component['relaxation'] and
               component['parent'] == parent and component['original'] == source and writer in cohort['dependencies'] and
               checks['all_target_bytes_slots_topologies_resident_verified'] and checks['untouched_frames_byte_exact'] and
               checks['non_entity_messages_equal'] and checks['events_preserved'] == cohort['checks']['events_preserved'] and
               all(pin_demo(d['path']) == d for d in (source,parent,base,component_demo)) and io.pin(writer['path']) == writer,
               'Exact audited cohort, standalone relaxed repair and writer required')
    full = checked_playback(args.full, base, passed)
    exact = checked_playback(args.exact, base, exact_seeks_passed)
    repeat_refs = [row['native'] for row in trials['repeats']]
    io.require(trials['all_trials_passed'] and len({r['path'] for r in repeat_refs}) == len(repeat_refs) == 2 and
               all(row['all_checks_passed'] and paired_run(Path(row['native']['path']), component_demo, 1,
                   fixed_cadence=False)[0] == row['native'] for row in trials['repeats']),
               'Two passing standalone native trials for the exact relaxed repair required')
    base_schedule, retained = document(cohort['schedule']['path'])
    extra_schedule, added = document(component['schedule']['path'])
    io.require(base_schedule == cohort['schedule'] and extra_schedule == component['schedule'],
               'An audited schedule changed')
    writes = combine_schedule(cohort, retained['writes'], component, added['writes'])
    first, stop, pawn = (component[k] for k in ('first','restored_publication','pawn'))
    window = [first,stop]
    frames = expected_frames([dict(window=window,candidate=component_demo,pawn=pawn)])
    args.out.mkdir()
    schedule_path, output = args.out/'schedule.json', args.out/'candidate.dem'
    schedule = dump(schedule_path,dict(writes=writes))
    argv = [writer['path'],'--replace-existing-delta-writes','--allow-create-writes',
            parent['path'],str(schedule_path),str(output)]
    result = subprocess.run(argv, capture_output=True, timeout=360)
    (args.out/'writer.log').write_bytes(result.stdout+result.stderr)
    result.check_returncode()
    candidate = pin_demo(output)
    proof = verify_composition(base['path'], output, frames)
    io.require(proof['changed_frames_by_pawn'] == {pawn:checks['changed_packet_kinds']['7']},
               'Added frame count differs from the standalone repair')
    events = event_rows(Path(source['path']))
    io.require(len(events) == checks['events_preserved'] and event_rows(output) == events,
               'Original event stream changed')
    tools = Toolset()
    for name, options in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        result = subprocess.run([str(tools.tool('demo-writer')),name,*options,str(output)],
                                capture_output=True, timeout=360)
        (args.out/(name+'.log')).write_bytes(result.stdout+result.stderr)
        result.check_returncode()
    tools.check_unchanged()
    refs = [cohort_ref,component_ref,trial_ref,full,exact,*repeat_refs,base_schedule,extra_schedule,schedule,writer]
    io.require(all(io.pin(r['path']) == r for r in refs) and
               all(pin_demo(d['path']) == d for d in (source,parent,base,component_demo,candidate)),
               'Input changed during cohort extension')
    part = dict(build=component_ref, candidate=component_demo, schedule=extra_schedule, pawn=pawn,
                serial=component['serial'],first=first,stop=stop,window=window,checkpoints=[],
                changed_kinds=checks['changed_packet_kinds'],standalone_native_trials=trial_ref)
    print(dump(args.out/'result.json',dict(schema='grounded-fade-cohort.v1',producer=io.pin(__file__),
        original=source,parent=parent,candidate=candidate,base_cohort=cohort_ref,base=base,schedule=schedule,
        phase_plan=cohort['phase_plan'],source_clock=cohort['source_clock'],dependencies=refs,
        components=sorted([*cohort['components'],part],key=lambda r:r['first']), retained_frames_byte_exact=True,
        checks=dict(**proof,events_preserved=len(events),parent_outside_windows_byte_exact=True),
        compiler_argv=argv,promoted=False)),flush=True)


if __name__ == '__main__':
    main()
