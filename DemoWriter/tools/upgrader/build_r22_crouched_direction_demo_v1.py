"""Publish a stock-calibrated airborne crouch blend through the original r22 release."""

import argparse
import ast
from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .apply_bounded_timing_timeline_v1 import check_envelope
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_phase_carry_window_v1 import changed_frames
from .build_r22_airborne_jump_clock_probe_v1 import export
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .compile_crouched_jump_body_v1 import compile_body_blend
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


AIR_BODY = re.compile(r'(?:jump|inair)_(crouch_)?(?:n|ne|e|se|s|sw|w|nw|stand)_(?:knife|rifle)')
RAMP = (20, 40, 60, 80, 100, 120, 139, 159, 179, 199, 219, 239, 255)
RELEASE = (235, 215, 195, 175, 155, 135, 116, 96, 76, 56, 36, 16, 0)


def release_curve(span):
    """Resample the measured release envelope to meet a separate source action."""
    io.require(2 <= span <= len(RELEASE), 'Release must reach a distinct source boundary')
    controls = (255, *RELEASE)
    weights = []
    for step in range(1,span):
        phase = Fraction(step*len(RELEASE),span)
        i = int(phase)
        weights.append(round(controls[i]+(controls[i+1]-controls[i])*(phase-i)))
    return (*weights, 0)


def stock_weight(row, mapping, context):
    graph = decode(bytes.fromhex(row['topology_hex']), payload_bytes(row), context)
    fields = {f['name']: f['raw'] for f in graph['payload']['fields']}
    directions, leaves, seen = set(), {}, set()
    for task in graph['tasks']:
        i, deps = task['index'], task['dependencies']
        if task['type_id'] == 1:
            index = fields[f'task{i}.sample.resource_index']
            name = Path(mapping.resource_name(index,65539)).stem
            leaves[i] = {name}
            if match := AIR_BODY.fullmatch(name):
                directions.add(bool(match[1]))
        else:
            leaves[i] = set().union(*(leaves[d] for d in deps))
        if task['type_id'] == 7:
            a,b = (leaves[d] for d in deps)
            if a and b and all(AIR_BODY.fullmatch(n) for n in a|b):
                left = {bool(AIR_BODY.fullmatch(n)[1]) for n in a}
                right = {bool(AIR_BODY.fullmatch(n)[1]) for n in b}
                if (left,right) in (({False},{True}),({True},{False})):
                    io.require(fields[f'task{i}.blend.has_mask'] == 0, 'Native crouch branch must be unmasked')
                    weight = fields[f'task{i}.blend.weight_raw8']
                    seen.add(weight if right == {True} else 255-weight)
    if seen:
        io.require(len(seen) == 1, 'Multiple stock branches disagree on crouch weight')
        return seen.pop()
    io.require(len(directions) == 1, 'Expected a fully standing or crouched native body')
    return 255 if directions.pop() else 0


def source_direction(recipe, clips, context, mapping):
    topology,payload,_,fields = recipe
    graph = decode(topology,payload,context)['tasks']
    pure = {}
    for task in graph:
        i,deps = task['index'],task['dependencies']
        match = AIR_BODY.fullmatch(clips.get(i,''))
        if match and not match[1]:
            pure[i] = {i:Fraction(1)}
        elif task['type_id'] == 7 and all(d in pure for d in deps):
            a,b = deps
            io.require(fields[f'task{i}.blend.has_mask']['raw'] == 0 and not set(pure[a])&set(pure[b]),
                       'Expected a simple unmasked standing direction blend')
            w = Fraction(fields[f'task{i}.blend.weight_raw8']['raw'],255)
            pure[i] = {**{k:v*(1-w) for k,v in pure[a].items()}, **{k:v*w for k,v in pure[b].items()}}
    roots = [d for task in graph if task['index'] not in pure for d in task['dependencies'] if d in pure]
    io.require(len(roots)==1,'One current body branch must feed the rest of the recipe')
    root, = roots
    live = [(i,w) for i,w in pure[root].items() if 'stand' not in clips[i] and w] or list(pure[root].items())
    io.require(len(live) in (1,2), 'Observed crouched body supports a stand or two directions')
    direction = round(255*live[-1][1]/sum(w for _,w in live)) if len(live)==2 else 0
    samples = []
    for i,_ in live:
        prefix = f'task{i}.sample.'
        asset = mapping.resource_name(fields[prefix+'resource_index']['raw'],2)
        directory,leaf = asset.rsplit('/',1)
        phase,rest = leaf.split('_',1)
        crouched = directory+'/'+phase+'_crouch_'+rest
        samples.append((mapping.clip_index(crouched,2),fields[prefix+'normalized_time_raw16']['raw']))
    return root,samples,direction


def typed(value, kind):
    io.require(value.startswith(kind+'(') and value.endswith(')'), 'Unexpected resident recipe type')
    return ast.literal_eval(value[len(kind)+1:-1])


def resident(lookup, tick):
    row = lookup[tick]
    io.require(row[(9,35)] == 'I32(2)', 'Existing v2 recipe context required')
    count = typed(row[(9,32)], 'U32')
    size = typed(row[(9,33)], 'U32')
    slot = typed(row[(9,34)], 'U32')
    io.require(0 <= slot < count <= 64 and 4 <= size <= 512, 'Invalid resident recipe extents')
    slots = [typed(row[(9,32,i,0)],'Binary') for i in range(count)]
    payload = [typed(row[(9,33,i)],'U32') for i in range(size)]
    return dict(tick=tick,slot=slot,slots=slots,payload=payload)


def read_fields(tool, demo, first, last, pawn):
    lines = subprocess.check_output([str(tool),'fields','--entity=-1','--from',str(first),'--to',str(last),
                                     '--raw',str(demo)],encoding='utf8',timeout=120)
    retained, changed = [], 0
    tick = None
    for line in lines.splitlines():
        line = line.strip()
        if line.startswith('tick '):
            tick = int(line.split()[1])
        elif line.startswith('entity ') and ' bits ' in line:
            _,index,tail = line.split(None,2)
            path = json.loads(tail.rsplit(' path ',1)[1].split(' bits ',1)[0])
            if int(index)==pawn and path[:2] in ([9,32],[9,33],[9,34]):
                changed += 1
            else:
                retained.append((tick,line))
    return retained,changed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('initial-plan','writer','out'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--rejoin-at-landing',action='store_true',
                   help='Return to the original recipe before the source landing takes over')
    args = p.parse_args(argv)
    fresh_directory(args.out)
    plan_ref,plan = io.document(args.initial_plan)
    parent_ref,parent_doc = io.document(plan['parent']['path'])
    controls_ref,controls = io.document(plan['controls']['path'])
    bank_ref,bank = io.document(parent_doc['branch']['path'])
    io.require(parent_ref == plan['parent'] and controls_ref == plan['controls']
               and bank_ref == parent_doc['branch'] == controls['r22'], 'Reviewed initial crouch plan required')
    parent,stock = parent_doc['candidate'],controls['demo']
    io.require(all(pin_demo(ref['path']) == ref for ref in (parent,stock,bank['source'])), 'A demo input changed')
    recording_ref,recording = io.document(controls['stock']['path'])
    io.require(recording_ref == controls['stock'] and recording['owned_process_closed']
               and recording['recorded_demo'] == stock, 'Closed stock capture required')
    tools = Toolset()
    writer = io.pin(args.writer)
    reader = tools.tool('demo-writer')
    map_ref,raw = io.document(DEFAULT_PROFILE)
    io.require(map_ref == plan['mapping'], 'Exact versioned resource context required')
    mapping = ResourceIndexMap(raw)
    context = dict(mapping.context(2),recipe_version=2)
    stock_context = dict(mapping.context(65539),recipe_version=65539)
    args.out.mkdir()
    exports = []
    for takeoff in controls['selected']:
        path = args.out/f'temporary-stock-{takeoff}.csv'
        rows = export(reader,stock,recording['local_player']['pawn_index'],takeoff,takeoff+42,path)
        exports.append(io.pin(path))
        release_index = next(i for i in range(15,len(rows)) if float(rows[i]['duck_amount']) == 0)
        opening = tuple(stock_weight(r,mapping,stock_context) for r in rows[1:1+len(RAMP)])
        closing = tuple(stock_weight(r,mapping,stock_context) for r in rows[release_index:release_index+len(RELEASE)])
        io.require(opening == RAMP and closing == RELEASE, 'Stock branch must confirm both complete envelopes')
    io.require(len(controls['selected'])>=2, 'Two agreeing controls required')

    catalog_ref,catalog = io.document(bank['source_catalog'][0]['path'])
    actor_ref,actor = io.document(bank['source_catalog'][1]['path'])
    io.require([catalog_ref,actor_ref] == bank['source_catalog'], 'Reviewed original actor required')
    clock = [(row['label'],row['server_tick']) for row in catalog['clock']]
    verify(actor['records'],clock,actor['source_digest'],actor['samples'])
    first, next_jump = parent_doc['source_crouch'],bank['next_jump']
    stop = bank['grounded'][0] if args.rejoin_at_landing else next_jump
    pawn, wire = actor['actor']['pawn'],actor['actor']['pawn_wire']
    state = {t:v for t,_,v in expand(actor['records'],clock) if first-1<=t<=stop}
    release = next(t for t in range(first,stop) if state[t]['m_flDuckAmount'] == 0)
    io.require(state[first-1]['m_flDuckAmount']==0 and next_jump == release+len(RELEASE)-1
               and all(state[t]['m_flDuckAmount'] == int(t<release) and state[t]['m_iHealth']>0
                       and state[t]['m_lifeState']==0 and state[t]['m_hActiveWeapon']==state[first]['m_hActiveWeapon']
                       for t in range(first,stop+1)), 'Source crouch/release and next jump must agree with stock fade extent')
    if args.rejoin_at_landing:
        io.require(not state[stop-1]['m_fFlags']&1 and state[stop]['m_fFlags']&1,
                   'Restore must coincide with the exact source landing')
    closing_weights = release_curve(stop-release+1)
    cls = class_and_packet_index(parent['path'])[0]['CCSPlayerPawn']
    query = args.out/'resident-query.json'
    query.write_text(json.dumps(dict(queries=[dict(tick=t,entity_id=pawn,class_id=cls,serial=wire>>14,field_paths=[])
                                              for t in range(first-1,stop+2)])),encoding='utf-8')

    def all_resident(demo):
        values = defaultdict(dict)
        rows = json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(query)],timeout=120))
        for row in rows:
            cells = values[row['tick']]
            key = tuple(row['field_path'])
            io.require(key not in cells or cells[key] == row['value'], 'Conflicting checkpoint and delta values')
            cells[key] = row['value']
        return values

    before = all_resident(parent['path'])
    path = args.out/'temporary-r22.csv'
    rows = export(reader,parent,pawn,first,stop-1,path)
    exports.append(io.pin(path))
    frames, applied = [], []
    for row in rows:
        tick = int(row['tick'])
        base = resident(before,tick)
        recipe,clips = read_recipe(row,mapping)
        io.require(bytes(base['slots'][base['slot']])==recipe[0] and bytes(base['payload'])==recipe[1],
                   'Pose export must agree with resident slot and payload')
        root,samples,direction = source_direction(recipe,clips,context,mapping)
        weight = RAMP[min(tick-first,len(RAMP)-1)] if tick<release else closing_weights[tick-release]
        topo,payload = compile_body_blend(*recipe[:2],context,standing_root=root,crouch_samples=samples,
                                         direction_weight=direction,crouch_weight=weight)
        if tick-first < len(plan['recipes']):
            prior = plan['recipes'][tick-first]
            io.require(prior['tick']==tick and topo.hex()==prior['topology'] and payload.hex()==prior['payload'],
                       'Complete schedule changed one of the audited initial recipes')
        frames.append(dict(tick=tick,slot=len(base['slots']),slots=[*base['slots'],list(topo)],payload=list(payload)))
        applied.append(dict(tick=tick,weight=weight,direction=direction,root_task=root,samples=samples))
    frames.append(resident(before,stop))
    schedule = args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(base_sha256=parent['sha256'],pawn=pawn,serial=wire>>14,class_id=cls,
                                        layout=dict(body=9,slots=32,active=34,dynamic=33,version=35),frames=frames),
                                  indent=2)+'\n',encoding='utf-8')
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'],parent['path'],str(schedule),str(candidate)],capture_output=True,timeout=180)
    (args.out/'writer.log').write_bytes(run.stdout+run.stderr)
    run.check_returncode()
    after = all_resident(candidate)
    for frame in frames:
        tick = frame['tick']
        io.require(resident(after,tick) == frame,'Cold-read recipe differs from scheduled values')
        keep = lambda row:{k:v for k,v in row.items() if k[:2] not in ((9,32),(9,33),(9,34))}
        io.require(keep(before[tick]) == keep(after[tick]),'An unrelated resident field changed')
    io.require(all(before[t] == after[t] for t in (first-1,stop,stop+1)), 'Original entry, restore and next frame required')
    check_envelope(parent['path'],candidate,first)
    io.require(changed_frames(parent['path'],candidate) == [(7,t) for t in range(first,stop+1)],
               'Only the scheduled delta packets may change')
    old, old_count = read_fields(reader,parent['path'],first,stop,pawn)
    new, new_count = read_fields(reader,candidate,first,stop,pawn)
    io.require(old and old==new,'Non-recipe physical writes or raw bits changed')
    events = event_rows(Path(parent['path']))
    io.require(events == event_rows(candidate) == event_rows(Path(bank['source']['path'])), 'Original events changed')
    for cmd, opts in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        result = subprocess.run([str(reader),cmd,*opts,str(candidate)],check=True,capture_output=True,timeout=360)
        (args.out/(cmd+'.log')).write_bytes(result.stdout+result.stderr)
    tools.check_unchanged()
    report = dict(schema='r22-crouched-direction-demo.v1',producer=io.pin(__file__),initial_plan=plan_ref,
                  controls=controls_ref,parent_receipt=parent_ref,bank=bank_ref,parent=parent,original=bank['source'],
                  candidate=pin_demo(candidate),writer=writer,schedule=io.pin(schedule),probe=applied,release=release,
                  first=first,restore=stop,next_jump=next_jump,release_weights=closing_weights,
                  rejoin_at_landing=args.rejoin_at_landing,events_preserved=len(events),other_writes_preserved=len(old),
                  recipe_writes_before=old_count,recipe_writes_after=new_count,raw_pose_exports=exports,
                  query=io.pin(query),native_qualified=False)
    with (args.out/'result.json').open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')
    print(io.pin(args.out/'result.json'))


if __name__ == '__main__':
    main()
