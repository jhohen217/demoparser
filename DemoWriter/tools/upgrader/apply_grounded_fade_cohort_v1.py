"""Apply the source-confirmed authored fades and retained repairs in a single demo write."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
import math
import mmap
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import check_envelope
from .build_grounded_bank_phase_carry_v1 import (
    MAP_SHA256, WRITER_SHA256, carry_clock, fade_prefixes, publications, relaxed_offsets,
)
from .build_phase_carry_window_v1 import complementary_fields, ordered_repair_checkpoints, verify_resident
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .collect_grounded_phase_windows_v1 import pose_row, steady_source_edge
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, wire
from .numeric_report_io_v1 import document
from .plan_grounded_phase_carries_v1 import confirm_source
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


def key(row):
    return row['pawn'], row['first']


def dump(path, data):
    with path.open('x', encoding='utf8') as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write('\n')
    return io.pin(path)


def retained(path, parent, source, writer, proof):
    ref, build = document(path)
    first, stop = build['first'], build['restored_publication']
    checks = build['checks']
    io.require(build['schema'] == 'grounded-bank-phase-carry-window.v1' and
               build['parent'] == parent and build['original'] == source and build['writer'] == writer and
               (build.get('source_cycle',{}).get('proof') == proof or
                not build.get('source_cycle') and not build.get('braking')) and
               build['fade_release']['release'] == stop and
               checks['all_target_bytes_slots_topologies_resident_verified'] and checks['untouched_frames_byte_exact'] and
               checks['non_entity_messages_equal'] and pin_demo(build['candidate']['path']) == build['candidate'],
               'Exact audited retained fade required')
    schedule_ref, schedule = document(build['schedule']['path'])
    io.require(schedule_ref == build['schedule'] and set(schedule) == {'writes'}, 'Retained schedule changed')
    with Path(build['candidate']['path']).open('rb') as file, mmap.mmap(file.fileno(),0,access=mmap.ACCESS_READ) as data:
        frames = {(cmd & ~64, tick): raw for _, cmd, tick, _, raw in wire.frames(data)
                  if first <= tick <= stop and cmd & ~64 in (7,13)}
    checkpoints = [t for kind, t in frames if kind == 13]
    io.require(set(frames) == {(7,t) for t in range(first,stop+1)} | {(13,t) for t in build.get('checkpoints', [])}
               and set(checkpoints) == set(build.get('checkpoints', [])), 'Retained frame coverage differs')
    return dict(build=ref, candidate=build['candidate'], pawn=build['pawn'], serial=build['serial'],
                first=first, stop=stop, checkpoints=checkpoints, frames=frames, schedule=schedule_ref,
                writes=schedule['writes'], changed_kinds=checks['changed_packet_kinds'],
                source_cycle_bound=bool(build.get('source_cycle')))


def source_stop(trajectory, fade_first):
    """Identify an axis stop or the first strong slowdown into the authored fade."""
    rows = {r['tick']:r for r in trajectory['samples'] if r['position_delta'] is not None}
    io.require(rows and all(r['flags']&1 for r in rows.values()) and
               len({r['weapon'] for r in rows.values()})==1,'Grounded source stop requires a stable held weapon')
    deltas = {t:r['position_delta'][:2] for t,r in rows.items()}
    for t,d in deltas.items():
        if t-2 in deltas and all(t+i in deltas for i in range(3)):
            prior = deltas[t-2]
            if any(abs(prior[k]) >= 1 and max(abs(deltas[t+i][k]) for i in range(3)) <= .025 and
                   min(abs(d[1-k]),abs(prior[1-k])) >= 1 and d[1-k]*prior[1-k]>0
                   for k in (0,1)):
                return t,'axial_stop'
    speeds = {t:math.hypot(*v) for t,v in deltas.items()}
    if all(t in speeds for t in range(fade_first-2,fade_first+3)):
        approach, step, stopped = (speeds[fade_first+i] for i in (-2,0,2))
        if approach>=1 and step<=approach/2 and stopped<=.05:
            return fade_first,'planted_stop'
    raise ValueError('Source motion does not support early phase rejoin')


def early_rejoin(phases, offset, first, deadline):
    for denominator in (8,6,4,3):
        offsets, horizon = relaxed_offsets(phases,offset,denominator)
        if 0 in offsets:
            stop = first+offsets.index(0)
            if stop <= deadline-4:
                return offsets,stop,dict(source_stop=deadline,phase_restored_at=stop,
                                         horizon_phase_counts=horizon,cadence_denominator=denominator)
    raise ValueError('Supported cadence does not reach recorded phase before the source stop')


def walking_handoff(trajectory, prefixes, first, planted):
    """Drop the carried clock as the authored blend removes the last run sampler."""
    speeds = {r['tick']:64*math.hypot(*r['position_delta'][:2])
              for r in trajectory['samples'] if r['position_delta'] is not None}
    roles = {tick:{role for role,_ in names}
             for tick,(_,names) in enumerate(prefixes,first-2)}
    has_run = {tick for tick,names in roles.items() if any(n.startswith('run_') for n in names)}
    has_walk = {tick for tick,names in roles.items() if any(n.startswith('walk_') for n in names)}
    for restore in sorted((has_walk-has_run) & speeds.keys()):
        if not first<restore<planted or speeds[restore]>=112 or restore-1 not in has_run & has_walk:
            continue
        entry = restore-1
        while entry-1 in has_run & has_walk:
            entry -= 1
        if entry<=first or entry-1 not in has_run-has_walk:
            continue
        labels = list(range(entry+1,restore+3))
        if not all(t in speeds for t in labels) or not all(
                speeds[a]>speeds[b] for a,b in zip(labels,labels[1:])):
            continue
        selected = list(prefixes)
        for tick in range(entry,restore):
            index = tick-first+2
            fields,names = selected[index]
            runs = [(field,name) for field,name in zip(fields,names,strict=True) if name[0].startswith('run_')]
            selected[index] = tuple(map(list,zip(*runs)))
        return selected,restore,dict(first_mixed=entry,last_mixed=restore-1,recorded_walk_at=restore,
                                     source_speeds={t:speeds[t] for t in labels})
    raise ValueError('No authored run-to-walk blend matches the grounded source slowdown')


def direction_handoff(trace, prefixes, first):
    """Find a run-direction swap during a source turn with little view movement."""
    samples = {r['source_tick']:r for r in trace['rows']}
    matches = []
    for tick in sorted(samples):
        if not all(t in samples for t in range(tick-2,tick+4)):
            continue
        offset = tick-first+2
        before, after = (set(prefixes[i][1]) for i in (offset-1,offset))
        if len(before)!=3 or len(after)!=3 or len(before & after)!=2:
            continue
        outgoing, = before-after
        incoming, = after-before
        if outgoing[1]!=incoming[1] or not all(role.startswith('run_') for role,_ in (outgoing,incoming)):
            continue
        a,b = samples[tick-2],samples[tick+3]
        vectors = [a['position_velocity'],b['position_velocity']]
        if not all(v is not None and math.hypot(*v[:2])>=160 for v in vectors):
            continue
        heading = [math.degrees(math.atan2(v[1],v[0])) for v in vectors]
        turn = abs((heading[1]-heading[0]+180)%360-180)
        yaw_changes = [abs((b[field]-a[field]+180)%360-180) for field in ('source_eye','source_body')]
        if turn>=8 and max(yaw_changes)<=3:
            matches.append(dict(tick=tick,protected_through=tick+3,heading_change_degrees=turn,
                                eye_change_degrees=yaw_changes[0],body_change_degrees=yaw_changes[1],
                                outgoing=outgoing[0],incoming=incoming[0]))
    io.require(len(matches)==1,'One source-observed running direction handoff required')
    return matches[0]


def deferred_rejoin(phases, offset, first, hold, deadline):
    """Spend bounded phase correction after a held turn, with tapered cadence at both ends."""
    ramp, denominator = 3,3
    restore = deadline-1
    io.require(first<hold<restore<first+len(phases) and restore-hold>=2*ramp,
               'Deferred phase rejoin requires room for the bounded cadence ramp')
    signed = (offset+32768)%65536-32768
    strides = [(b-a)%65536 for a,b in zip(phases,phases[1:])]
    io.require(signed and all(0<stride<2048 for stride in strides),'One advancing gait phase required')
    weights = [(strides[t-first-1]//denominator)*min(t-hold,restore+1-t,ramp)//ramp
               for t in range(hold+1,restore+1)]
    capacity = sum(weights)
    io.require(capacity>=abs(signed),'Deferred correction exceeds the recorded cadence budget')
    offsets = [signed]*(hold-first+1)
    accumulated = 0
    for weight in weights:
        accumulated += weight
        offsets.append(signed-round(signed*Fraction(accumulated,capacity)))
    offsets.extend([0]*(len(phases)-len(offsets)))
    io.require(offsets[restore-first]==0 and all(abs(b-a)<=s//denominator
               for a,b,s in zip(offsets,offsets[1:],strides)),
               'Deferred phase rejoin exceeds the cadence limit')
    return offsets,restore,dict(source_stop=deadline,phase_restored_at=restore,
                                cadence_denominator=denominator,capacity_counts=capacity,ramp_ticks=ramp)


def split_turn_rejoin(phases, offset, first, turn, walk):
    """Adjust cadence on both sides of the turn and hold the offset constant through it."""
    ramp, denominator = 4,4
    restore = walk['first_mixed']-1
    zones = ((first+4,turn['tick']-3),(turn['protected_through']+1,restore))
    io.require(all(first<a<=b<first+len(phases) and b-a+1>=2*ramp for a,b in zones) and
               zones[0][1]+1<zones[1][0], 'Both sides of the turn need room for a cadence ramp')
    signed = (offset+32768)%65536-32768
    strides = [(b-a)%65536 for a,b in zip(phases,phases[1:])]
    io.require(signed and all(0<stride<2048 for stride in strides),'One advancing gait phase required')
    weights = [0]*len(strides)
    for a,b in zones:
        for t in range(a,b+1):
            i = t-first-1
            weights[i] = (strides[i]//denominator)*min(t-a+1,b-t+1,ramp)//ramp
    capacity = sum(weights)
    io.require(capacity>=abs(signed),'Split turn correction exceeds the recorded cadence budget')
    offsets = [signed]
    accumulated = 0
    for weight in weights:
        accumulated += weight
        offsets.append(signed-round(signed*Fraction(accumulated,capacity)))
    io.require(offsets[restore-first]==0 and all(abs(b-a)<=w for a,b,w in zip(offsets,offsets[1:],weights)),
               'Split turn correction exceeds the declared correction ramp')
    peak_stride = max(stride+b-a for a,b,stride in zip(offsets,offsets[1:],strides))
    return offsets,restore,dict(phase_restored_at=restore,cadence_denominator=denominator,
                                capacity_counts=capacity,ramp_ticks=ramp,correction_zones=zones,
                                held_turn_offset=offsets[turn['tick']-first],peak_phase_stride=peak_stride)


def fresh_window(outcome, projection, mapping, class_id, trajectory=None, turn_trace=None,
                 walk_handoff=False, split_turn=False):
    first, stop, edge = outcome['first'], outcome['rejoin'], projection['edge']
    rows = [pose_row(row) for row in projection['rows'] if first-2 <= row['tick'] <= stop]
    io.require([r['tick'] for r in rows] == list(range(first-2,stop+1)) and
               all(r['life_state'] == '0' and int(r['active_weapon_handle']) == outcome['weapon'] and
                   int(r['flags']) & 1 for r in rows) and steady_source_edge(edge),
               'Dense grounded held animation window required')
    context = dict(mapping.context(2), recipe_version=2)
    recipes = [read_recipe(row,mapping) for row in rows]
    prefixes, contributions = fade_prefixes(recipes,context)
    phases, stride, offset = carry_clock(prefixes,edge)
    io.require((offset+32768) % 65536-32768 == outcome['phase_offset'] and
               [float(v) for v in contributions] == outcome['fade_contributions'],
               'Compiled phase or release fade differs from source-confirmed plan')
    offsets, edit_stop = [offset]*(stop-first),stop
    adaptation = None
    if trajectory is not None:
        io.require(all(r['weapon']==outcome['weapon'] and first<r['tick']<stop
                       for r in trajectory['samples']), 'Source stop must be inside the exact held phase window')
        cut, kind = source_stop(trajectory,outcome['fade_first'])
        if walk_handoff and kind == 'planted_stop':
            prefixes,edit_stop,handoff = walking_handoff(trajectory,prefixes,first,cut)
            adaptation = dict(source_stop=cut,phase_restored_at=edit_stop,walk_handoff=handoff)
        elif turn_trace is None:
            offsets,edit_stop,adaptation = early_rejoin(phases[2:],offset,first,cut)
        else:
            handoff = direction_handoff(turn_trace,prefixes,first)
            if split_turn:
                io.require(kind=='planted_stop','Split turn correction requires a source-observed planted stop')
                _,_,walk = walking_handoff(trajectory,prefixes,first,cut)
                offsets,edit_stop,adaptation = split_turn_rejoin(phases[2:],offset,first,handoff,walk)
                adaptation.update(source_stop=cut,split_turn_walk_boundary=walk)
            else:
                offsets,edit_stop,adaptation = deferred_rejoin(phases[2:],offset,first,handoff['protected_through'],cut)
            adaptation['direction_handoff'] = handoff
        adaptation['kind'] = kind
    before, after, writes, _, restored = publications(
        rows,recipes,prefixes,offsets,edge=edge,edit_stop=edit_stop,class_id=class_id,context=context)
    result = dict(pawn=outcome['pawn'],serial=outcome['serial'],first=first,stop=stop,checkpoints=[],
                  before=before,after=after,writes=writes,phase_stride=stride,phase_offset=offset,
                  restoration_writes=restored)
    if adaptation is not None:
        result['source_stop_adaptation'] = adaptation
    return result


def verify_frames(parent, candidate, windows):
    expected = {}
    for part in windows:
        first, stop = part['first'], part['stop']
        stop = part.get('source_stop_adaptation',{}).get('phase_restored_at',stop)
        for k in ((7,t) for t in range(first,stop+1)):
            io.require(k not in expected,'Repair intervals share an ordinary frame')
            expected[k] = part
        expected.update({(13,t):part for t in part['checkpoints']})
    changes = {key(row):Counter() for row in windows}
    with Path(parent).open('rb') as a, Path(candidate).open('rb') as b, \
            mmap.mmap(a.fileno(),0,access=mmap.ACCESS_READ) as left, mmap.mmap(b.fileno(),0,access=mmap.ACCESS_READ) as right:
        for base, edited in zip(wire.frames(left),wire.frames(right),strict=True):
            coord = base[1] & ~64, base[2]
            io.require(coord == (edited[1] & ~64,edited[2]), 'Frame order changed')
            part = expected.pop(coord,None)
            changed = base[4] != edited[4]
            if part is None:
                io.require(not changed, f'Frame outside every repair changed at {coord}')
                continue
            if 'frames' in part:
                io.require(edited[4] == part['frames'][coord], f'Retained packet differs at {coord}')
            else:
                restore_at = part.get('source_stop_adaptation',{}).get('phase_restored_at',part['stop'])
                io.require(changed or coord[1] == restore_at, f'Missing phase publication at {coord}')
            if changed:
                changes[key(part)][str(coord[0])] += 1
    io.require(not expected,'Some repair frames were not found')
    for part in windows:
        if 'frames' in part:
            io.require(changes[key(part)] == part['changed_kinds'], 'Retained edit count differs')
    return changes


def compare_ordinary_scope(base, candidate, labels):
    diff = 0
    with Path(base['path']).open('rb') as a, candidate.open('rb') as b, \
            mmap.mmap(a.fileno(),0,access=mmap.ACCESS_READ) as left, mmap.mmap(b.fileno(),0,access=mmap.ACCESS_READ) as right:
        for old,new in zip(wire.frames(left),wire.frames(right),strict=True):
            io.require((old[1]&~64,old[2])==(new[1]&~64,new[2]),'Predecessor frame order changed')
            if old[4]!=new[4]:
                io.require(old[1]&~64==7 and old[2] in labels,'Adaptation changed an unrelated publication')
                diff += 1
    io.require(diff and pin_demo(base['path'])==base,'Exact predecessor comparison required')
    return diff


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('phase-plan','source-clock','writer','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--retain',type=Path,action='append',default=[])
    parser.add_argument('--source-stops',type=Path,help='Source-observed stops for an early phase-rejoin diagnostic')
    parser.add_argument('--turn-trace',type=Path,help='Source turn to preserve before rejoining the recorded phase')
    parser.add_argument('--walk-handoff',action='store_true',
                        help='Transfer phase during an authored run-to-walk blend before a source stop')
    parser.add_argument('--split-turn-rejoin',action='store_true',
                        help='Use cadence ramps on both sides of the observed turn')
    parser.add_argument('--audit-existing',action='store_true')
    args = parser.parse_args()
    if args.walk_handoff and (not args.source_stops or args.turn_trace):
        parser.error('--walk-handoff requires --source-stops and excludes --turn-trace')
    if args.split_turn_rejoin and not (args.source_stops and args.turn_trace):
        parser.error('--split-turn-rejoin requires --source-stops and --turn-trace')
    if args.audit_existing:
        io.ordinary_path(args.out,(io.SCRATCH,))
        io.require(not (args.out/'result.json').exists(),'Existing cohort is already sealed')
    else:
        fresh_directory(args.out)
    plan_ref, plan = document(args.phase_plan)
    proof_ref, proof = document(args.source_clock)
    collection_ref, collection = document(plan['collection']['path'])
    witness_ref, witness = document(plan['source_witness']['path'])
    parent, source, writer = plan['demo'],plan['source'],io.pin(args.writer)
    mapping_ref, resources = document(DEFAULT_PROFILE)
    io.require(plan['schema'] == 'grounded-phase-carry-plan.v1' and plan['release_mode'] == 'fade' and
               collection_ref == plan['collection'] and witness_ref == plan['source_witness'] == proof['source_witness'] and
               proof['schema'] == 'legacy-cycle-edge-census.v1' and proof['source'] == witness['source'] == source and
               proof['demo'] == witness['demo'] == collection['demo'] == parent and
               (writer['sha256'],mapping_ref['sha256']) == (WRITER_SHA256,MAP_SHA256) and
               pin_demo(source['path']) == source and pin_demo(parent['path']) == parent,
               'Exact audited source, conversion and resource context required')
    projections = {(r['edge']['pawn'],r['edge']['tick']):r for r in collection['windows']}
    carried = {key(row):row for row in plan['rows'] if row['disposition'] == 'source_confirmed'}
    passes = {(row['pawn'],row['tick']):row for row in proof['rows'] if row['status'] == 'continuous_source_cycle'}
    retained_parts = [retained(p,parent,source,writer,proof_ref) for p in args.retain]
    retained_keys = {key(row) for row in retained_parts}
    io.require(0 < len(retained_keys) == len(retained_parts) < len(carried) <= 16 and
               retained_keys <= carried.keys() <= projections.keys() & passes.keys(),
               'Distinct retained parts and source-confirmed additions required')
    mapping, tools = ResourceIndexMap(resources),Toolset()
    class_id = class_and_packet_index(parent['path'])[0]['CCSPlayerPawn']
    for part in retained_parts:
        observed = carried[key(part)]
        io.require((part['serial'],part['stop']) == (observed['serial'],observed['rejoin']),
                   'Retained repair interval differs from the fade plan')
    rederive = {key(part) for part in retained_parts if not part['source_cycle_bound']}
    trajectories = {}
    motion_ref = baseline_ref = baseline_cohort = None
    if args.source_stops:
        motion_ref,motion = document(args.source_stops)
        baseline_ref,baseline_cohort = document(motion['cohort']['path'])
        io.require(baseline_ref==motion['cohort'] and motion['original']==source and
                   baseline_cohort['parent']==parent and baseline_cohort['phase_plan']==plan_ref and
                   baseline_cohort['source_clock']==proof_ref and
                   pin_demo(baseline_cohort['candidate']['path'])==baseline_cohort['candidate'],
                   'Source stops must come from the exact fixed-phase cohort')
        for route in motion['cases']:
            matches = [k for k,r in carried.items() if k[0]==route['pawn'] and
                       all(r['first']<p['tick']<r['rejoin'] for p in route['samples'])]
            io.require(len(matches)==1 and matches[0] not in retained_keys and matches[0] not in trajectories,
                       'Each source stop must identify one new, previously measured carry')
            trajectories[matches[0]] = route
    turn_ref = turn_predecessor_ref = turn_predecessor = turn = turn_key = None
    if args.turn_trace:
        turn_ref,turn = document(args.turn_trace)
        turn_predecessor_ref,turn_predecessor = document(turn['cohort']['path'])
        matches = [k for k in trajectories if all(carried[k]['first']<r['source_tick']<carried[k]['rejoin']
                                                  for r in turn['rows'])]
        io.require(len(matches)==1 and turn['rows'] and turn['source']==source and
                   turn['collection']==collection_ref and turn['resources']==mapping_ref and
                   turn_predecessor_ref==turn['cohort'] and
                   turn_predecessor['source_stop_comparison']['motion']==motion_ref and
                   turn_predecessor['source_stop_comparison']['fixed_cohort']==baseline_ref and
                   pin_demo(turn_predecessor['candidate']['path'])==turn_predecessor['candidate'],
                   'Exact source turn and early-rejoin predecessor required')
        turn_key = matches[0]
    pending = [dict(row,disposition='shape_candidate') for k,row in carried.items()
               if k not in retained_keys or k in rederive]
    for row in pending:
        projection, signal = projections[key(row)], passes[key(row)]
        edge = projection['edge']
        io.require((row['serial'],row['weapon'],edge['banks']) ==
                   (edge['serial'],edge['source_active_weapon'],signal['bank_pair']) and
                   (row['serial'],row['weapon']) == (signal['serial'],signal['held_weapon']) and
                   edge['phase_delta'] == signal['converted_delta'] and
                   not ordered_repair_checkpoints(parent['path'],row['first'],row['rejoin']),
                   'A fresh phase proposal needs a continuous matching source edge or a retained checkpoint repair')
    if not args.audit_existing:
        args.out.mkdir()
    proof_dir = args.out/'source-recheck'
    schemareader = witness['schemareader']
    io.require(io.pin(schemareader['path']) == schemareader,'Exact reviewed schema reader required')
    if not proof_dir.exists():
        proof_dir.mkdir()
    else:
        io.require(args.audit_existing,'Unexpected source recheck directory')
    # Reuse the approved full-gap verification algorithm across all new intervals at once.
    recheck = proof_dir/'result.json'
    if baseline_cohort:
        previous_recheck = Path(baseline_ref['path']).parent/'source-recheck/result.json'
        recheck_ref,evidence = document(previous_recheck)
        queries = evidence['queries']
        io.require(evidence['phase_plan']==plan_ref and evidence['keys']==[list(key(r)) for r in pending] and
                   all(ref in baseline_cohort['dependencies'] and io.pin(ref['path'])==ref for ref in queries.values()),
                   'Exact fixed-cohort source recheck required')
    elif args.audit_existing and recheck.exists():
        _, evidence = document(recheck)
        queries = evidence['queries']
        io.require(evidence['phase_plan'] == plan_ref and evidence['keys'] == [list(key(row)) for row in pending] and
                   all(io.pin(ref['path']) == ref for ref in queries.values()),'Source recheck lineage differs')
    else:
        queries = confirm_source(tools,schemareader,dict(source=source,demo=parent),pending,proof_dir)
        io.require(all(row['disposition'] == 'source_confirmed' for row in pending),'Source recheck failed')
        dump(recheck,dict(phase_plan=plan_ref,keys=[key(row) for row in pending],queries=queries))
    compiled = {key(row):fresh_window(row,projections[key(row)],mapping,class_id,trajectories.get(key(row)),
                                     turn if key(row)==turn_key else None,args.walk_handoff,args.split_turn_rejoin)
                for row in pending}
    io.require(all(compiled[key(part)]['writes'] == part['writes']
                   for part in retained_parts if key(part) in rederive),
               'Retained early repair must regenerate from the current source-cycle proof')
    fresh = [part for k,part in compiled.items() if k not in retained_keys]
    windows = sorted([*retained_parts,*fresh],key=lambda row:row['first'])
    io.require(all(a['stop'] < b['first'] for a,b in zip(windows,windows[1:])),
               'Phase windows must be disjoint, including restoration')
    writes = [write for part in windows for write in part['writes']]
    for part in windows:
        keys = [(w['tick'],w['field_path'][2]) for w in part['writes']]
        io.require(keys == sorted(set(keys)) and all(
            part['first'] <= w['tick'] <= part['stop'] and
            (w['entity_index'],w['serial'],w['class_id']) == (part['pawn'],part['serial'],class_id) and
            len(w['field_path']) == 3 and w['field_path'][:2] == [9,33] and 0<=w['field_path'][2]<=255 and
            w['value']['type'] == 'u32' and 0<=w['value']['value']<=255 for w in part['writes']),
            'Schedule must contain ordered typed writes for the exact pawn generation')
    schedule, candidate = args.out/'schedule.json',args.out/'candidate.dem'
    if args.audit_existing:
        schedule_ref, contents = document(schedule)
        io.require(contents == dict(writes=writes),'Existing candidate schedule differs')
    else:
        schedule_ref = dump(schedule,dict(writes=writes))
        built = subprocess.run([writer['path'],'--replace-existing-delta-writes','--allow-create-writes',
                                parent['path'],str(schedule),str(candidate)],timeout=360,capture_output=True)
        (args.out/'writer.log').write_bytes(built.stdout+built.stderr)
        built.check_returncode()
    output = pin_demo(candidate)
    changed, frames = check_envelope(parent['path'],candidate,windows[0]['first'])
    changes = verify_frames(parent['path'],candidate,windows)
    io.require(sum(sum(r.values()) for r in changes.values()) == changed,'Changed frame count differs')
    reader = tools.tool('demo-writer')

    def inspect(role):
        path, column = (parent['path'],'before') if role == 'parent' else (candidate,'after')
        return dict(resident=verify_resident(tools,path,[target for row in fresh for target in row[column]],
                                            class_id,args.out/f'{role}-resident.json'),
                    complement=[complementary_fields(reader,path,*key(row),row['stop']) for row in fresh])

    with ThreadPoolExecutor(max_workers=2) as pool:
        baseline, edited = pool.map(inspect, ('parent','edited'))
    io.require(baseline['complement'] == edited['complement'],'Non-target field writes changed')
    original_events = event_rows(Path(source['path']))
    io.require(event_rows(candidate) == event_rows(Path(parent['path'])) == original_events,'Game event stream changed')
    for name, options in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        result = subprocess.run([str(reader),name,*options,str(candidate)],timeout=360,capture_output=True)
        (args.out/f'{name}.log').write_bytes(result.stdout+result.stderr)
        result.check_returncode()
    tools.check_unchanged()
    refs = [plan_ref,collection_ref,witness_ref,proof_ref,writer,schedule_ref,mapping_ref,schemareader,
            *queries.values(),*(part[k] for part in retained_parts for k in ('build','schedule'))]
    comparison = None
    if baseline_cohort:
        refs.extend((motion_ref,baseline_ref,recheck_ref))
        scoped = {t for k in trajectories for t in range(compiled[k]['first'],compiled[k]['stop']+1)}
        comparison = dict(fixed_cohort=baseline_ref,motion=motion_ref,
                          changed_ordinary_frames=compare_ordinary_scope(baseline_cohort['candidate'],candidate,scoped))
    turn_comparison = None
    if turn_predecessor:
        refs.extend((turn_ref,turn_predecessor_ref))
        row = compiled[turn_key]
        scoped = range(row['first'],row['stop']+1)
        turn_comparison = dict(trace=turn_ref,early_cohort=turn_predecessor_ref,
                               changed_ordinary_frames=compare_ordinary_scope(turn_predecessor['candidate'],candidate,scoped))
    io.require(all(io.pin(ref['path']) == ref for ref in refs) and
               all(pin_demo(ref['path']) == ref for ref in (source,parent,output,*(p['candidate'] for p in retained_parts))),
               'Cohort input changed during the build')
    components = [dict({k:v for k,v in row.items() if k not in ('before','after','writes','frames')},
                       changed_kinds=dict(changes[key(row)]),window=[row['first'],row['stop']]) for row in windows]
    print(dump(args.out/'result.json',dict(schema='grounded-fade-cohort.v1',producer=io.pin(__file__),
            parent=parent,original=source,candidate=output,schedule=schedule_ref,phase_plan=plan_ref,
            source_clock=proof_ref,dependencies=refs,components=components,retained_frames_byte_exact=True,
            source_stop_comparison=comparison,source_turn_comparison=turn_comparison,
            checks=dict(frame_count=frames,changed_frames=changed,events_preserved=len(original_events),
                        parent_outside_windows_byte_exact=True,parent=baseline,candidate=edited),
            promoted=False)),flush=True)


if __name__ == '__main__':
    main()
