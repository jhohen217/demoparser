"""Publish the source-state-driven r22 AWP draw exit through the original landing."""

import argparse
from collections import defaultdict
from dataclasses import asdict
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .animtask_context_codec_2000943_v1 import decode
from .apply_bounded_timing_timeline_v1 import check_envelope
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_phase_carry_window_v1 import changed_frames
from .build_r22_airborne_jump_clock_probe_v1 import export
from .build_r22_crouched_direction_demo_v1 import (RAMP, RELEASE, read_fields, release_curve,
                                                   resident, source_direction)
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .compile_airborne_draw_handoff_v1 import AirborneBlend, LandingBlend, compile_handoff, draw_exit_label
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .plan_source_weapon_probes_v1 import class_and_packet_index, scalar
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


STATE = 'm_iWeaponGameplayAnimState'
ATTACK = 'm_nNextPrimaryAttackTick'
AIR_DIRECTION = re.compile(r'jump_(crouch_)?(n|ne|e|se|s|sw|w|nw|stand)_(?:knife|rifle)')


def decoded_cells(topology,payload,context,mapping):
    graph = decode(topology,payload,context)
    fields = {f['name']:f['raw'] for f in graph['payload']['fields']}
    samples = {t['index']:(Path(mapping.resource_name(fields[f"task{t['index']}.sample.resource_index"],
                                                     context['recipe_version'])).stem,
                          fields[f"task{t['index']}.sample.normalized_time_raw16"])
               for t in graph['tasks'] if t['type_id']==1}
    return graph,fields,samples


def read_control(row, context, mapping, *, landed=False):
    """Recover measured stance, direction and branch clocks from a stock recipe."""
    topology, payload = bytes.fromhex(row['topology_hex']), payload_bytes(row)
    graph,fields,samples = decoded_cells(topology,payload,context,mapping)
    tasks = graph['tasks']

    def children(i, kind, mask=0):
        io.require(tasks[i]['type_id']==kind and fields[f'task{i}.blend.has_mask']==mask,
                   'Stock handoff blend layout changed')
        return tasks[i]['dependencies']

    def weight(i):
        return fields[f'task{i}.blend.weight_raw8']

    def direction(i):
        deps = tasks[i]['dependencies']
        if len(deps)!=2 or any(d not in samples for d in deps):
            return None
        (a,t),(b,u) = (samples[d] for d in children(i,7))
        for prefix in ('inair_', 'inair_crouch_'):
            if (a,b)==(prefix+'n_rifle',prefix+'e_rifle'):
                io.require(t==u,'Northeast samplers have different clocks')
                return prefix,t,weight(i)
        return None

    def stance(i, stance_weight):
        direct = direction(i)
        if direct and direct[0]=='inair_crouch_' and stance_weight==255:
            return 0,direct[1],direct[2]
        if (not direct and tasks[i]['type_id']==7 and weight(i)==stance_weight):
            a,b = (direction(d) for d in children(i,7))
            if a and b and a[0]=='inair_' and b[0]=='inair_crouch_' and a[2]==b[2]:
                return a[1],b[1],a[2]
        return None

    io.require([t['type_id'] for t in tasks[-2:]]==[14,5],'Expected stock aim and snap')
    upper,additive = children(len(tasks)-3,8)
    draw_weight,draw_clock = 0,None
    if tasks[upper]['type_id']==10:
        draw_weight = weight(upper)
        upper,draw = children(upper,10,1)
        name,draw_clock = samples[draw]
        io.require(name=='draw_crouch_awp','Expected a crouched stock AWP draw overlay')
    body,idle = children(upper,8,1)
    landing = None
    if landed:
        ground = body
        body,to = children(ground,7)
        plant,_ = samples[to]
        additive_clip,additive_phase = samples[additive]
        io.require(plant.startswith('planted_start_') and additive_clip=='jump_additive_land_rifle',
                   'Expected the stock planted landing and its additive clock')
        landing = LandingBlend(weight(ground),additive_phase)
    stance_weight = 255
    if idle in samples:
        io.require(samples[idle]==('idle_crouch_awp',0),'Expected stock crouched AWP layer')
    else:
        ia,ib = children(idle,7)
        io.require([samples[d] for d in (ia,ib)]==[('idle_awp',0),('idle_crouch_awp',0)],
                   'Expected a blended stock AWP layer')
        stance_weight = weight(idle)
    mixed = stance(body,stance_weight)
    if mixed:
        outgoing_standing,outgoing_crouched,incoming_weight = 0,0,255
        standing,crouched,dir_weight = mixed
    else:
        outgoing,incoming = children(body,7)
        outgoing_standing,outgoing_crouched,direction_out = stance(outgoing,stance_weight)
        standing,crouched,dir_weight = stance(incoming,stance_weight)
        io.require(dir_weight==direction_out,'Stock branch directions disagree')
        incoming_weight = weight(body)
    io.require(standing==crouched or stance_weight==255,'Incoming stock clocks disagree')
    return (AirborneBlend(outgoing_standing,outgoing_crouched,crouched,incoming_weight),
            dir_weight,stance_weight,draw_weight,draw_clock,landing)


def vertical_steps(rows):
    """Remove the observed 9-unit stance step from packet-space vertical motion."""
    depths = [float(r['body_z'])-9*float(r['duck_amount']) for r in rows]
    return [b-a for a,b in zip(depths,depths[1:])]


def source_air_trees(topology,payload,context,mapping):
    """Translate the source-driven directional blends while rebinding the air clips."""
    graph,fields,samples = decoded_cells(topology,payload,context,mapping)
    trees = {}
    for t in graph['tasks']:
        i,deps = t['index'],t['dependencies']
        if i in samples:
            match = AIR_DIRECTION.fullmatch(samples[i][0])
            if match:
                trees[i] = bool(match[1]),match[2]
        elif t['type_id']==7 and all(d in trees for d in deps):
            (a,left),(b,right) = (trees[d] for d in deps)
            if a==b:
                io.require(fields[f'task{i}.blend.has_mask']==0, 'Source air direction must be unmasked')
                trees[i] = a,(left,right,fields[f'task{i}.blend.weight_raw8'])
    roots = [trees[d] for t in graph['tasks'] if t['index'] not in trees for d in t['dependencies'] if d in trees]
    io.require(len(roots)==2 and {stance for stance,_ in roots}=={False,True},
               'Two unambiguous source air direction operands required')
    return tuple(tree for _,tree in sorted(roots))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('parent','stock','state-audit','out'):
        p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--ledge-control',type=Path,help='Use the observed early-contact branch and land before rejoining')
    p.add_argument('--source-directions',action='store_true',help='Carry the source-directed air branches through the ledge')
    args = p.parse_args(argv)
    io.require(not args.source_directions or args.ledge_control,'Source direction route requires the ledge cohort')
    fresh_directory(args.out)
    parent_ref,parent = io.document(args.parent)
    stock_ref,stock = io.document(args.stock)
    audit_ref,audit = io.document(args.state_audit)
    io.require(audit['candidate']==parent_ref and audit['stock']==stock_ref and audit['original']==parent['original'],
               'Reviewed body, weapon-state and stock lineage required')
    selection_ref,selection = io.document(audit['controls']['path'])
    recording_ref,recording = io.document(stock['stock']['path'])
    io.require(selection_ref==audit['controls'] and recording_ref==stock['stock'] and
               recording['owned_process_closed'] and recording['recorded_demo']==stock['demo'],
               'Closed native cohort required')
    original,base,control = parent['original'],parent['candidate'],stock['demo']
    io.require(all(pin_demo(d['path'])==d for d in (original,base,control)), 'Exact demo inputs required')
    stock_cases = [row['takeoff'] for row in selection['rows'] if row['phase']==59821 and
                   row['body']=='bank_changes_during_jump_in']
    io.require(len(stock_cases)==2,'Two independently recorded matching draw exits required')
    catalog_ref,catalog = io.document(parent['bank']['path'])
    io.require(catalog_ref==parent['bank'],'Pinned source motion required')
    source_catalog_ref,source_catalog = io.document(catalog['source_catalog'][0]['path'])
    actor_ref,actor = io.document(catalog['source_catalog'][1]['path'])
    io.require([source_catalog_ref,actor_ref]==catalog['source_catalog'],'Original source motion evidence changed')
    schedule_ref,prior_schedule = io.document(parent['schedule']['path'])
    io.require(schedule_ref==parent['schedule'],'Original recipe layout changed')
    pawn,serial,cls = (prior_schedule[k] for k in ('pawn','serial','class_id'))
    plan_ref,plan = io.document(parent['initial_plan']['path'])
    map_ref,raw_map = io.document(DEFAULT_PROFILE)
    io.require(plan_ref==parent['initial_plan'] and map_ref==plan['mapping'],'Original resource map required')
    mapping = ResourceIndexMap(raw_map)
    ctx = dict(mapping.context(2),recipe_version=2)
    native_ctx = dict(mapping.context(65539),recipe_version=65539)
    takeoff = stock['source_takeoff']
    first, release, contact = (parent[k] for k in ('first','release','restore'))
    restore = parent['next_jump'] if args.ledge_control else contact
    span = contact-first
    io.require(takeoff+1==first and 13<release-first<span and span<38,'Expected crouch-entry to source landing')
    if args.ledge_control:
        io.require(restore-contact==3 and restore-release+1==len(RELEASE),
                   'Observed three-label landing before the original next jump required')
    clock = [(row['label'],row['server_tick']) for row in source_catalog['clock']]
    verify(actor['records'],clock,actor['source_digest'],actor['samples'])
    state = {t:v for t,_,v in expand(actor['records'],clock) if takeoff-1<=t<=restore}
    weapon = state[takeoff]['m_hActiveWeapon']
    io.require(actor['actor']['pawn']==pawn and actor['actor']['pawn_wire']>>14==serial and
               state[takeoff-1]['m_fFlags']&1 and state[contact]['m_fFlags']&1 and
               (restore==contact or not state[restore]['m_fFlags']&1) and
               all(bool(state[t]['m_fFlags']&1)==(t>=contact) and state[t]['m_flDuckAmount']==int(first<=t<release) and
                   state[t]['m_hActiveWeapon']==weapon and state[t]['m_lifeState']==0
                   for t in range(takeoff,restore)),'Original uninterrupted AWP jump and landing required')
    writer = io.pin(parent['writer']['path'])
    io.require(writer==parent['writer'],'Pinned recipe writer changed')
    tools = Toolset()
    reader = tools.tool('demo-writer')
    args.out.mkdir()
    ledge_ref,ledge_cases = None,[]
    with TemporaryDirectory(dir=args.out) as temporary:
        tmp = Path(temporary)
        base_rows = export(reader,base,pawn,takeoff,restore-1,tmp/'r22.csv')
        stock_rows = [export(reader,control,recording['local_player']['pawn_index'],t,t+span,tmp/f'{t}.csv')
                      for t in stock_cases]
        if args.ledge_control:
            ledge_ref,ledge = io.document(args.ledge_control)
            ledge_source,ledge_recording = io.document(ledge['stock']['path'])
            io.require(ledge_source==ledge['stock'] and ledge_recording['state']=='observations_collected' and
                       ledge_recording['owned_process_closed'] and ledge_recording['frames_saved']==0 and
                       ledge['resource_map']==map_ref and pin_demo(ledge['demo']['path'])==ledge['demo'],
                       'Exact closed current ledge recording required')
            ledge_cases = [r['takeoff'] for r in ledge['cases'] if r['flight_labels']==contact-takeoff and
                           r['takeoff_draw']==[59821] and r['crouch_draw']==[60629] and r['duck_next_label'] and
                           r['release_age'] in (22,23,24)]
            io.require(len(ledge_cases)==3,'Traces must agree on ledge contact and the draw exit phase')
            ledge_rows = [export(reader,ledge['demo'],ledge_recording['local_player']['pawn_index'],t,
                                 t+restore-takeoff-1,tmp/f'ledge-{t}.csv') for t in ledge_cases]
    dz = vertical_steps(base_rows[:span+1])
    io.require(all(abs(a-b)<=.06 for rows in stock_rows for a,b in zip(dz,vertical_steps(rows),strict=True)),
               'Original ballistic motion does not match the stock clock cohort')
    decoded_stock = [[read_control(r,native_ctx,mapping) for r in rows[1:]] for rows in stock_rows]
    takeoff_recipe, takeoff_clips = read_recipe(base_rows[0],mapping)
    _,_,direction = source_direction(takeoff_recipe,takeoff_clips,ctx,mapping)
    expected_direction = [takeoff_clips[i] for i in takeoff_clips if takeoff_clips[i] in ('jump_n_knife','jump_e_knife')]
    io.require(expected_direction==['jump_n_knife','jump_e_knife'],'Expected source northeast takeoff direction')
    draw_weights = []
    motions = []
    for age,(a,b) in enumerate(zip(*decoded_stock,strict=True),1):
        x,x_dir,x_stance,x_draw,x_phase,_ = a
        y,y_dir,y_stance,y_draw,y_phase,_ = b
        io.require(x.incoming_weight==y.incoming_weight and abs(x.incoming-y.incoming)<=40 and
                   x.outgoing_standing==y.outgoing_standing and x.outgoing_crouched==y.outgoing_crouched and
                   x_dir==y_dir and abs(x_dir-direction)<=15 and x_draw==y_draw and x_phase==y_phase and
                   (age>25 or x_stance==y_stance==RAMP[min(age,len(RAMP))-1]),
                   'Stock controls disagree outside the observed stance release')
        motions.append(AirborneBlend(x.outgoing_standing,x.outgoing_crouched,round((x.incoming+y.incoming)/2),
                                     x.incoming_weight))
        draw_weights.append(x_draw)
    io.require(all(a>=b for a,b in zip(draw_weights,draw_weights[1:])) and draw_weights[0]==235 and
               draw_weights[12]==0,'Native draw exit must begin on the state edge')

    # Independently reconstruct the stock task graph during the draw exit and
    # compare its understood fields before compiling the target version.
    for rows, frames in zip(stock_rows,decoded_stock,strict=True):
        for age,(row,(motion,w,stance,draw,raw,_)) in enumerate(zip(rows[1:13],frames[:12],strict=True),1):
            top,payload = bytes.fromhex(row['topology_hex']),payload_bytes(row)
            compiled_top,compiled_payload = compile_handoff(top,payload,native_ctx,mapping,direction=w,motion=motion,
                crouch_weight=stance,draw_weight=draw,draw_clock=raw,age=age)
            old,old_fields,_ = decoded_cells(top,payload,native_ctx,mapping)
            new,new_fields,_ = decoded_cells(compiled_top,compiled_payload,native_ctx,mapping)
            io.require(old['tasks']==new['tasks'] and old_fields.keys()==new_fields.keys() and
                       all(value==new_fields[k] or (k.endswith('normalized_time_raw16') and abs(value-new_fields[k])<=1)
                           for k,value in old_fields.items()), 'Compiler differs from observed stock draw recipes')

    landing_plan = {}
    if args.ledge_control:
        # On this ledge the two air-motion clocks diverge again three ticks
        # before contact. Use contact-relative timing for that part of the jump.
        for age in range(contact-takeoff-3,restore-takeoff):
            grounded = age>=contact-takeoff
            observations = [read_control(rows[age],native_ctx,mapping,landed=grounded) for rows in ledge_rows]
            measured = [o[0] for o in observations]
            phases = [m.incoming for m in measured]
            exemplar = measured[0]
            io.require(all((m.outgoing_standing,m.outgoing_crouched,m.incoming_weight)==
                           (exemplar.outgoing_standing,exemplar.outgoing_crouched,exemplar.incoming_weight)
                           for m in measured) and max(phases)-min(phases)<=600 and
                       all(abs(o[1]-direction)<=15 and o[3]==0 and o[-1]==observations[0][-1] for o in observations),
                       'Ledge contacts disagree on their branch, direction, clocks or landing envelope')
            calibrated = AirborneBlend(exemplar.outgoing_standing,exemplar.outgoing_crouched,
                                       round(sum(phases)/len(phases)),exemplar.incoming_weight)
            if grounded:
                landing_plan[age] = calibrated,observations[0][-1]
                motions.append(calibrated)
                draw_weights.append(0)
            else:
                motions[age-1] = calibrated

    classes,_ = class_and_packet_index(base['path'])
    weapon_class = classes['CWeaponAWP']
    positions = audit['candidate_schema']
    query = args.out/'resident-query.json'
    query.write_text(json.dumps(dict(queries=[
        *[dict(tick=t,entity_id=pawn,class_id=cls,serial=serial,field_paths=[])
          for t in range(first-1,restore+2)],
        *[dict(tick=t,entity_id=weapon&0x3fff,class_id=weapon_class,serial=weapon>>14,
               field_paths=[positions[STATE],positions[ATTACK]]) for t in range(first-1,restore+1)]
    ])),encoding='utf8')

    def read(demo):
        results = json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(query)],timeout=120))
        pawns,weapons = defaultdict(dict),defaultdict(dict)
        for row in results:
            cells = (pawns if row['entity_id']==pawn else weapons)[row['tick']]
            key = tuple(row['field_path'])
            io.require(key not in cells or cells[key]==row['value'],'Ambiguous resident value')
            cells[key] = row['value']
        return pawns,weapons

    before, weapon_before = read(base['path'])
    edge = draw_exit_label({t:scalar(c[tuple(positions[STATE])]) for t,c in weapon_before.items()},first)
    attack_lock = {c[tuple(positions[ATTACK])] for c in weapon_before.values()}
    source_attack = {r['awp'][ATTACK] for r in audit['rows']['original']}
    io.require(len(weapon_before)==restore-first+2 and len(attack_lock)==1 and attack_lock==source_attack,
               'Unchanged original first-fire unlock required')
    release_weights = RELEASE if args.ledge_control else release_curve(restore-release+1)
    output_frames,changes = [],[]
    directions = None
    for row,motion,draw_weight in zip(base_rows[1:],motions,draw_weights,strict=True):
        tick = int(row['tick'])
        age = tick-edge+1
        old = resident(before,tick)
        top,payload = bytes(old['slots'][old['slot']]), bytes(old['payload'])
        recipe,clips = read_recipe(row,mapping)
        io.require((top,payload)==recipe[:2],'Candidate recipe and resident slot disagree')
        draw_clock = None
        if draw_weight:
            sampler, = (i for i,c in clips.items() if c=='draw_crouch_awp')
            draw_clock = recipe[3][f'task{sampler}.sample.normalized_time_raw16']['raw']
        crouch = RAMP[min(age,len(RAMP))-1] if tick<release else release_weights[tick-release]
        landing = landing_plan.get(age,(None,None))[1]
        release_weight = None if tick<release or landing else 255-crouch
        if args.source_directions and tick<contact:
            directions = source_air_trees(top,payload,ctx,mapping)
        updated_top,updated_payload = compile_handoff(top,payload,ctx,mapping,direction=direction,motion=motion,
            crouch_weight=crouch,draw_weight=draw_weight,draw_clock=draw_clock,age=age,release_weight=release_weight,
            landing=landing,direction_trees=directions)
        slots = list(old['slots'])
        slots[old['slot']] = list(updated_top)
        output_frames.append(dict(tick=tick,slot=old['slot'],slots=slots,payload=list(updated_payload)))
        changes.append(dict(tick=tick,motion=asdict(motion),draw_weight=draw_weight,draw_clock=draw_clock,
                            crouch_weight=crouch,release_weight=release_weight,direction=direction,
                            landing=asdict(landing) if landing else None,direction_trees=directions))
    output_frames.append(resident(before,restore))
    schedule = args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(prior_schedule,base_sha256=base['sha256'],frames=output_frames),indent=2)+'\n',
                        encoding='utf8')
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'],base['path'],str(schedule),str(candidate)],check=True,capture_output=True,timeout=180)
    (args.out/'writer.log').write_bytes(run.stdout+run.stderr)
    after,weapon_after = read(candidate)
    io.require(weapon_before==weapon_after and all(before[t]==after[t] for t in (first-1,restore,restore+1)),
               'Weapon fields or restored boundaries changed')
    for frame in output_frames:
        tick = frame['tick']
        io.require(resident(after,tick)==frame,'Cold-read recipe differs from the schedule')
    check_envelope(base['path'],candidate,first)
    changed = changed_frames(base['path'],candidate)
    expected = [(7,t) for t in range(first,restore)]
    io.require(changed in (expected,[*expected,(7,restore)]), 'Only the handoff and exact restore deltas may change')
    old,_ = read_fields(reader,base['path'],first,restore,pawn)
    new,_ = read_fields(reader,candidate,first,restore,pawn)
    io.require(old and old==new,'Promotion-independent packet audit found a non-body change')
    events = event_rows(Path(original['path']))
    io.require(events==event_rows(candidate),'Original game events changed')
    for command, options in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        run = subprocess.run([str(reader),command,*options,str(candidate)],check=True,capture_output=True,timeout=360)
        (args.out/(command+'.log')).write_bytes(run.stdout+run.stderr)
    tools.check_unchanged()
    with (args.out/'result.json').open('x',encoding='utf8') as f:
        json.dump(dict(schema='r22-airborne-draw-handoff.v1',producer=io.pin(__file__),parent=parent_ref,
                       candidate=pin_demo(candidate),stock=stock_ref,stock_cases=stock_cases,weapon_audit=audit_ref,
                       stock_compiler_checks=24,original=original,source_motion=[source_catalog_ref,actor_ref],
                       first=first,contact=contact,restore=restore,ledge=ledge_ref,ledge_cases=ledge_cases,
                       compiler=io.pin(Path(__file__).with_name('compile_airborne_draw_handoff_v1.py')),
                       events_preserved=len(events),other_writes_preserved=len(old),
                       source_attack_lock=sorted(attack_lock),schedule=io.pin(schedule),changes=changes,
                       conversion_qualified=False),f,indent=2,allow_nan=False)
        f.write('\n')
    print(io.pin(args.out/'result.json'))


if __name__=='__main__':
    main()
