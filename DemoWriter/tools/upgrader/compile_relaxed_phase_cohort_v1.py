"""Compile every disjoint source-confirmed relaxed phase window in one indexed write."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import check_envelope
from .apply_grounded_fade_cohort_v1 import dump, key, verify_frames
from .build_grounded_bank_phase_carry_v1 import (
    DEFAULT_CADENCE_DENOMINATOR, MAP_SHA256, WRITER_SHA256, carry_clock, grounded_prefix, publications, relaxed_offsets,
)
from .build_phase_carry_window_v1 import complementary_fields, ordered_repair_checkpoints, verify_resident
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .collect_grounded_phase_windows_v1 import pose_row, steady_source_edge
from .compose_grounded_fades_v1 import expected_frames, verify_composition
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extend_grounded_phase_cohort_v1 import combine_schedule
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document
from .plan_grounded_phase_carries_v1 import slowdown_hold
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


def relaxed_window(row, projection, signal, mapping, class_id, denominator):
    first, stop = row['first'], row['rejoin']
    edge = projection['edge']
    state = row['serial'],row['weapon'],row['bank_pair']
    io.require(steady_source_edge(edge) and state == (edge['serial'],edge['source_active_weapon'],edge['banks'])
               and state == (signal['serial'],signal['held_weapon'],signal['bank_pair'])
               and signal['status'] == 'continuous_source_cycle' and signal['converted_delta'] == edge['phase_delta']
               and row['source_verified_ticks'] == stop-first+3, 'Exact source-held phase admission required')
    rows = [pose_row(r) for r in projection['rows'] if first-2 <= r['tick'] <= stop]
    io.require([r['tick'] for r in rows] == list(range(first-2,stop+1)) and all(
        r['life_state'] == '0' and int(r['flags'])&1 and int(r['active_weapon_handle']) == row['weapon']
        for r in rows), 'Dense grounded receiver recipes required')
    context = dict(mapping.context(2),recipe_version=2)
    recipes = [read_recipe(r,mapping) for r in rows]
    prefixes = [grounded_prefix(recipe,clips,context) for recipe,clips in recipes]
    phases,stride,offset = carry_clock(prefixes,edge)
    hold_through = row.get('hold_through',first)
    offsets,horizon = relaxed_offsets(phases[2:],offset,denominator,hold_ticks=hold_through-first)
    io.require((offsets[0],offsets[-1],horizon) == (row['phase_offset'],0,row['horizon']) and
               0 not in offsets[:-1] and len(offsets) == stop-first+1, 'Planned relaxation does not reproduce')
    before,after,writes,_,restored = publications(
        rows,recipes,prefixes,offsets,edge=edge,edit_stop=stop,class_id=class_id,context=context)
    return dict(pawn=row['pawn'],serial=row['serial'],first=first,stop=stop,window=[first,stop],
                checkpoints=[],restored_publication=stop,phase_offset=offsets[0],
                horizon_phase_counts=horizon,phase_stride=stride,cadence_denominator=denominator,
                before=before,after=after,writes=writes,restoration_writes=restored,
                **({'hold_through':hold_through} if hold_through>first else {}))


def screened_windows(path, cohort, plan_binding, proposals):
    ref,screen = document(path)
    batch_ref,batch = document(screen['cohort']['path'])
    measurements = {key(r):r for r in screen['windows']}
    intended = {key(r):r for r in proposals}
    io.require(screen['schema'] == 'relaxed-phase-batch-native-screen.v1' and
               batch_ref == screen['cohort'] and batch['base_cohort'] == cohort and
               all(batch.get(name) == value for name,value in plan_binding.items()) and
               set(map(tuple,batch['added_windows'])) == measurements.keys() == intended.keys() and
               len(measurements) == len(screen['windows']) and pin_demo(batch['candidate']['path']) == batch['candidate'],
               'Native screen must cover every addition of the exact tested batch')
    io.require(all(r['stop'] == intended[k]['rejoin'] and r['checks'] and
                   r['passes_paired_screen'] == all(r['checks'].values()) for k,r in measurements.items()),
               'Native screen decisions or source intervals differ')
    refs = [ref,batch_ref,screen['parent_native'],screen['native'],screen['producer']]
    selected = [row for row in proposals if measurements[key(row)]['passes_paired_screen']]
    return refs,batch['candidate'],selected


def retry_windows(path, cohort_ref, cohort):
    ref,admission = document(path)
    screen_ref,screen = document(admission['previous_screen']['path'])
    io.require(admission['schema'] == 'cadence-retry-source-admission.v1' and admission['cohort'] == cohort_ref and
               admission['disjoint_ordinary_source_confirmed'] and
               screen_ref == admission['previous_screen'] and screen_ref in cohort['dependencies'] and
               screen['schema'] == 'relaxed-phase-batch-native-screen.v1',
               'Retry admission must bind the retained cohort and its earlier native screen')
    old = {key(r):r for r in screen['windows'] if not r['passes_paired_screen']}
    loaded, selected = {}, []
    for case in admission['rows']:
        plan_path = case['plan']['path']
        if plan_path not in loaded:
            loaded[plan_path] = document(plan_path)
        plan_ref,plan = loaded[plan_path]
        prior = old[key(case)]
        matches = [r for r in plan['rows'] if key(r) == key(case) and r['disposition'] == 'source_confirmed']
        io.require(len(matches) == 1 and plan_ref == case['plan'] and
                   plan['cadence_denominator'] == case['denominator'] and
                   (matches[0]['serial'],matches[0]['rejoin']) == (case['serial'],case['stop']) and
                   case['stop'] > case['prior_stop'] == prior['stop'] and
                   set(case['old_failure']) == {name for name,value in prior['checks'].items() if not value},
                   'Retry must match a source-confirmed extension of a previously failed window')
        selected.append(dict(matches[0],cadence_denominator=case['denominator']))
    return {'retry_admission':ref},list(loaded.values()),[ref,screen_ref],selected


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('cohort','writer','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--relaxed-plan',type=Path)
    selection.add_argument('--retry-admission',type=Path)
    parser.add_argument('--native-screen',type=Path,
                        help='Rebuild only the additions that passed the complete paired native screen')
    args = parser.parse_args()
    fresh_directory(args.out)
    cohort_ref,cohort = document(args.cohort)
    existing = list(cohort['components'])
    keys = {key(r) for r in existing}
    if args.retry_admission:
        plan_binding,plans,input_refs,selected = retry_windows(args.retry_admission,cohort_ref,cohort)
        io.require(not any(key(row) in keys for row in selected), 'Retry overlaps a retained source window')
    else:
        plan_ref,plan = document(args.relaxed_plan)
        plan_binding,plans,input_refs = {'relaxed_plan':plan_ref},[(plan_ref,plan)],[]
        denominator = plan.get('cadence_denominator',DEFAULT_CADENCE_DENOMINATOR)
        selected = [dict(r,cadence_denominator=denominator) for r in plan['rows']
                    if r['disposition'] == 'source_confirmed' and key(r) not in keys]
    io.require(plans, 'At least one source plan required')
    plan = plans[0][1]
    collection_ref,collection = document(plan['collection']['path'])
    clock_ref,clock = document(cohort['source_clock']['path'])
    witness_ref,witness = document(plan['source_witness']['path'])
    schedule_ref,schedule = document(cohort['schedule']['path'])
    resource_ref,resources = document(DEFAULT_PROFILE)
    writer = io.pin(args.writer)
    source,parent,base = (cohort[k] for k in ('original','parent','candidate'))
    io.require(cohort['schema'] == 'grounded-fade-cohort.v1' and cohort['retained_frames_byte_exact'] and
               cohort['checks']['parent_outside_windows_byte_exact'] and schedule_ref == cohort['schedule'] and
               all(p['schema'] == 'grounded-phase-carry-plan.v1' and p.get('release_mode','relax') == 'relax'
                   and (p['collection'],p['source_witness'],p['resource_mapping'],p['source'],p['demo']) ==
                   (collection_ref,witness_ref,resource_ref,source,parent) for _,p in plans) and
               clock['schema'] == 'legacy-cycle-edge-census.v1' and clock_ref == cohort['source_clock'] and
               collection_ref == plan['collection'] and witness_ref == plan['source_witness'] ==
               collection['source_witness'] == clock['source_witness'] and
               source == plan['source'] == clock['source'] == collection['source'] == witness['source'] and
               parent == plan['demo'] == clock['demo'] == collection['demo'] == witness['demo'] and
               resource_ref == plan['resource_mapping'] and (writer['sha256'],resource_ref['sha256']) ==
               (WRITER_SHA256,MAP_SHA256) and all(pin_demo(d['path']) == d for d in (source,parent,base)),
               'Exact original, receiver, plans and resources required')
    refs = [cohort_ref,collection_ref,clock_ref,witness_ref,schedule_ref,resource_ref,writer,*input_refs]
    for ref,p in plans:
        refs.extend([ref,*p['queries'].values()])
    held = [row for row in selected if 'hold_through' in row]
    studies = [p['slowdown_study'] for _,p in plans if 'slowdown_study' in p]
    if held or studies:
        row, = held
        study, = studies
        ref, actor, before, through = slowdown_hold(Path(study['path']),source)
        io.require(ref==study and actor==(row['pawn'],row['serial']) and
                   row['first']<before<row['hold_through']==through<row['rejoin'],
                   'Compiled cadence hold does not match the source-approved transition')
        refs.append(ref)
    projected = {(r['edge']['pawn'],r['edge']['tick']):r for r in collection['windows']}
    original = {(r['pawn'],r['tick']):r for r in clock['rows']}
    tested = None
    if args.native_screen:
        evidence,tested,selected = screened_windows(args.native_screen,cohort_ref,plan_binding,selected)
        refs.extend(evidence)
    io.require(all(io.pin(ref['path']) == ref for ref in refs), 'Sealed plan or screen inputs changed')
    io.require(0 < len(selected) <= 16 and len({key(r) for r in selected}) == len(selected),
               'Distinct source-confirmed additions required')
    class_id = class_and_packet_index(parent['path'])[0]['CCSPlayerPawn']
    mapping,tools = ResourceIndexMap(resources),Toolset()
    windows = []
    writes = schedule['writes']
    for row in sorted(selected,key=lambda r:r['first']):
        io.require(not any(ordered_repair_checkpoints(d['path'],row['first']-2,row['rejoin'])
                           for d in (source,parent)), 'Relaxed batch requires ordinary windows')
        part = relaxed_window(row,projected[key(row)],original[key(row)],mapping,class_id,row['cadence_denominator'])
        writes = combine_schedule({'components':existing},writes,part,part['writes'])
        windows.append(part)
        existing.append(part)
    args.out.mkdir()
    schedule_path, output = args.out/'schedule.json',args.out/'candidate.dem'
    schedule_ref = dump(schedule_path,dict(writes=writes))
    argv = [writer['path'],'--replace-existing-delta-writes','--allow-create-writes',
            parent['path'],str(schedule_path),str(output)]
    run = subprocess.run(argv,capture_output=True,timeout=360)
    (args.out/'writer.log').write_bytes(run.stdout+run.stderr)
    run.check_returncode()
    candidate = pin_demo(output)
    changes = verify_frames(base['path'],output,windows)
    changed,count = check_envelope(base['path'],output,windows[0]['first'])
    io.require(sum(sum(r.values()) for r in changes.values()) == changed,'Exact changed frame count required')
    tested_frames = None
    if tested:
        frames = expected_frames([dict(window=part['window'],candidate=tested,pawn=part['pawn']) for part in windows])
        tested_frames = verify_composition(base['path'],output,frames)
        io.require(pin_demo(tested['path']) == tested, 'Native-tested batch changed during the comparison')
    reader = tools.tool('demo-writer')
    pairs = [(demo,row) for row in windows for demo in (base['path'],output)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        audits = list(pool.map(lambda item:complementary_fields(
            reader,item[0],item[1]['pawn'],item[1]['first'],item[1]['stop']),pairs))
    io.require(audits[::2] == audits[1::2], 'Additional recipe edits changed complementary fields')
    resident = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {role:pool.submit(verify_resident,tools,demo,
                    [t for part in windows for t in part[column]],class_id,args.out/f'{role}-resident.json')
                   for role,demo,column in (('base',base['path'],'before'),('candidate',output,'after'))}
        for role,future in futures.items():
            resident[role] = future.result()
    events = event_rows(Path(source['path']))
    io.require(len(events) == cohort['checks']['events_preserved'] and event_rows(output) == events,
               'Original event stream changed')
    for command, options in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        run = subprocess.run([str(reader),command,*options,str(output)],capture_output=True,timeout=360)
        (args.out/f'{command}.log').write_bytes(run.stdout+run.stderr)
        run.check_returncode()
    tools.check_unchanged()
    refs.append(schedule_ref)
    io.require(all(io.pin(ref['path']) == ref for ref in refs) and
               all(pin_demo(d['path']) == d for d in (source,parent,base,candidate)), 'Batch input changed')
    additions = [dict({k:v for k,v in row.items() if k not in ('before','after','writes')},
                      changed_kinds=dict(changes[key(row)])) for row in windows]
    print(dump(args.out/'result.json',dict(schema='grounded-fade-cohort.v1',producer=io.pin(__file__),
        original=source,parent=parent,base_cohort=cohort_ref,base=base,candidate=candidate,
        phase_plan=cohort['phase_plan'],source_clock=clock_ref,schedule=schedule_ref,**plan_binding,
        components=sorted([*cohort['components'],*additions],key=lambda r:r['first']),
        added_windows=[list(key(row)) for row in additions],retained_frames_byte_exact=True,dependencies=refs,
        checks=dict(frame_count=count,additional_changed_frames=changed,events_preserved=len(events),resident=resident,
                    complementary_fields=audits[::2],parent_outside_windows_byte_exact=True,
                    native_tested_frames=tested_frames),
        compiler_argv=argv,promoted=False)),flush=True)


if __name__ == '__main__':
    main()
