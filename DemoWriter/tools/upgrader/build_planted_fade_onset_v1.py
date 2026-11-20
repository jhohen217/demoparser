"""Test an earlier authored planted blend while retaining the recorded gait cadence."""

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .apply_bounded_timing_timeline_v1 import check_envelope
from .apply_grounded_fade_cohort_v1 import compare_ordinary_scope, dump
from .build_grounded_bank_phase_carry_v1 import carry_clock, fade_prefixes, fading_prefix
from .build_phase_carry_window_v1 import changed_frames, complementary_fields, ordered_repair_checkpoints, shifted
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .collect_grounded_phase_windows_v1 import pose_row
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


TASK = re.compile(r'task(\d+)\.(.+)')


def copied_field(name):
    """The authored mixed recipe inserts its plant sampler and blend after task four."""
    match = TASK.fullmatch(name)
    if match and int(match[1]) >= 5:
        return f'task{int(match[1])+2}.{match[2]}'
    return name


def expand_plant(raw, template, context, gait_phase, weight, plant_phase):
    original = decode(*raw,context)
    expanded = decode(*template,context)
    before, after = original['payload'],expanded['payload']
    io.require(before['opaque_tail_raw']==after['opaque_tail_raw']==0 and
               encode_fields(before)==raw[1] and encode_fields(after)==template[1],
               'Exact decoded payloads with clear padding required')
    # Header, masked weapon layer, aim and snap values travel with the receiver.
    # The only new tasks are the plant sample and its whole-body blend.
    target = {f['name']:f for f in after['fields']}
    for field in before['fields']:
        dest = target.pop(copied_field(field['name']))
        io.require(field['width']==dest['width'],'Receiver field width changed in planted template')
        dest['raw'] = field['raw']
    io.require(set(target)=={'task5.sample.resource_index','task5.sample.normalized_time_raw16',
                             'task6.blend.weight_raw8','task6.blend.has_mask'} and
               expanded['tasks'][5]['type_id']==1 and expanded['tasks'][6]['type_id']==7 and
               expanded['tasks'][6]['dependencies']==[4,5] and target['task6.blend.has_mask']['raw']==0,
               'Verified authored sampler and unmasked blend required')
    target['task5.sample.normalized_time_raw16']['raw'] = plant_phase
    target['task6.blend.weight_raw8']['raw'] = weight
    fields = {f['name']:f for f in after['fields']}
    for i in (0,1,3):
        fields[f'task{i}.sample.normalized_time_raw16']['raw'] = gait_phase
    result = encode_fields(after)
    checked = decode(template[0],result,context)
    io.require(checked['payload']==after,'Expanded planted payload must reparse exactly')
    return result


def read_frames(tools, demo, shape, identity, path):
    cls, pawn, serial = identity
    queries = []
    for t, width in shape.items():
        fields = [[9,35],[9,34],[9,33],[9,32]]+[[9,32,i,0] for i in range(16)]
        fields += [[9,33,i] for i in range(width+1)]
        queries.append(dict(tick=t,entity_id=pawn,class_id=cls,serial=serial,field_paths=fields))
    q = dump(path,dict(queries=queries))
    output = json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(path)],timeout=180))
    fields = {t:{} for t in shape}
    for row in output:
        coord = tuple(row['field_path'])
        t = row['tick']
        io.require((row['class_id'],row['entity_id'],row['serial'])==identity and coord not in fields[t],
                   'One exact ordinary pawn snapshot required')
        fields[t][coord] = row['value']
    frames = {}
    for t, width in shape.items():
        values = fields[t]
        io.require(len(values)==width+21 and values[9,35]=='I32(2)' and values[9,32]=='U32(16)' and
                   values[9,33]==f'U32({width})' and values[9,33,width]=='<absent/default>',
                   'Exact version, pool size and dynamic length required')
        pool = [ast.literal_eval(values[9,32,i,0].removeprefix('Binary(').removesuffix(')')) for i in range(16)]
        slot = int(values[9,34].removeprefix('U32(').removesuffix(')'))
        io.require(all(0<len(p)<=128 for p in pool) and 0<=slot<16,'Resident nonempty 16-slot pool required')
        payload = bytes(int(values[9,33,i].removeprefix('U32(').removesuffix(')')) for i in range(width))
        frames[t] = dict(tick=t,slot=slot,slots=pool,payload=list(payload))
    return q,frames


def choose_onset(raw, source, fade_first):
    speeds = {r['tick']:64*math.hypot(*r['position_delta'][:2]) for r in source['samples']
              if r['position_delta'] is not None}
    choices = []
    for tick in range(fade_first-4,fade_first):
        _, clips = raw[tick]
        if set(clips[i] for i in (0,1,3))=={'walk_e_rifle','idle_rifle','walk_ne_rifle'} and \
                speeds[tick]<112 and speeds[tick]>speeds[tick+1]>speeds[tick+2]:
            choices.append(tick)
    io.require(choices,'Grounded run-to-walk slowdown before planted fade required')
    return choices[0],speeds


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('cohort','slot-proof','stock','writer','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    cohort_ref,cohort = document(args.cohort)
    slot_ref,slot_proof = document(args.slot_proof)
    stock_ref,stock = document(args.stock)
    plan_ref,plan = document(cohort['phase_plan']['path'])
    collection_ref,collection = document(plan['collection']['path'])
    motion_ref,motion = document(cohort['source_stop_comparison']['motion']['path'])
    base = pin_demo(cohort['candidate']['path'])
    writer = io.pin(args.writer)
    io.require(args.writer.name=='apply-ag2-recipe-schedule.exe' and base==slot_proof['parent']==cohort['candidate'] and
               plan_ref==cohort['phase_plan'] and collection_ref==plan['collection'] and
               motion_ref==cohort['source_stop_comparison']['motion'] and motion['original']==cohort['original'],
               'Exact early-rejoin lineage with observed resident pool required')
    controls = [cut for case in stock['cases'] if case['kind']=='planted_stop' for cut in case['cuts']
                if cut['outside_limits']==['body_yaw']]
    io.require(stock['schema']=='stock-ak-stop-selection.2000948.v1' and len(controls)>=2 and
               all('planted_' in c['response'][0]['recipe']['samplers'][2]['resource'] for c in controls),
               'Stock controls must establish a moving planted blend')
    part, = [r for r in cohort['components']
             if r.get('source_stop_adaptation',{}).get('kind')=='planted_stop']
    first,last,pawn,serial = (part[k] for k in ('first','stop','pawn','serial'))
    projection, = [w for w in collection['windows'] if (w['edge']['pawn'],w['edge']['tick'])==(pawn,first)]
    source, = [r for r in motion['cases'] if r['pawn']==pawn]
    outcome, = [r for r in plan['rows'] if (r['pawn'],r['first'])==(pawn,first)]
    fade_first = outcome['fade_first']
    identity = slot_proof['class_id'],pawn,serial
    io.require(serial==slot_proof['serial'] and not ordered_repair_checkpoints(base['path'],first,last+1),
               'Exact ordinary-packet pose window required')
    mapping_ref,resources = document(DEFAULT_PROFILE)
    mapping,tools = ResourceIndexMap(resources),Toolset()
    context = dict(mapping.context(2),recipe_version=2)
    rows = {r['tick']:r for r in projection['rows'] if first-2<=r['tick']<=last+1}
    io.require(list(rows)==list(range(first-2,last+2)) and
               all(r['life_state']=='0' and int(r['flags'])&1 and int(r['active_weapon_handle'])==outcome['weapon']
                   for r in rows.values()),'Exact dense grounded weapon window required')
    raw = {t:read_recipe(pose_row(row),mapping) for t,row in rows.items()}
    onset,speeds = choose_onset(raw,source,fade_first)
    prefixes,contributions = fade_prefixes([raw[t] for t in range(first-2,last+1)],context)
    phases,_,offset = carry_clock(prefixes,projection['edge'])
    io.require([float(v) for v in contributions]==outcome['fade_contributions'],
               'Authored contribution curve changed')
    args.out.mkdir()
    original_shape = {t:len(raw[t][0][1]) for t in range(first,last+2)}
    base_query,before = read_frames(tools,base['path'],original_shape,identity,args.out/'base-query.json')
    expected = {}
    template,template_clips = raw[fade_first]
    template_slot = int(rows[fade_first]['slot'])
    plant_pitch = template[3]['task5.sample.normalized_time_raw16']['raw']
    io.require(template_clips[5]=='planted_e2w_rifle' and plant_pitch==1920 and template_slot==6,
               'Exact authored planted blend anchor required')
    curve = []
    for t in range(first,last+2):
        source_recipe,_ = raw[t]
        frame = before[t]
        io.require(frame['slot']==int(rows[t]['slot']) and bytes(frame['slots'][frame['slot']])==source_recipe[0],
                   'Conversion keeps the authored topology and active slot before this experiment')
        pool,slot = frame['slots'].copy(),frame['slot']
        if onset<=t<fade_first:
            slot = template_slot
            pool[slot] = list(template[0])
            weight = round(Fraction(239*(t-onset+1),last-onset))
            phase = (phases[t-first+2]+offset)%65536
            payload = expand_plant(source_recipe[:2],template[:2],context,phase,weight,0)
        elif t<last:
            payload,_ = shifted(source_recipe,prefixes[t-first+2][0],offset,context)
            if t>=fade_first:
                stream = decode(source_recipe[0],payload,context)['payload']
                field, = [f for f in stream['fields'] if f['name']=='task6.blend.weight_raw8']
                weight = round(Fraction(239*(t-onset+1),last-onset))
                field['raw'] = weight
                payload = encode_fields(stream)
        else:
            payload = source_recipe[1]
            io.require(list(payload)==frame['payload'],'Terminal pose must already be the original converted bytes')
        if onset<=t<last:
            blended,clips = read_recipe(pose_row(dict(rows[t],topology=bytes(pool[slot]).hex(),payload=payload.hex())),mapping)
            _,influence = fading_prefix(blended,clips,context)
            curve.append(dict(tick=t,source_speed=speeds.get(t),planted_weight=weight,
                              effective_gait_contribution=float(influence)))
        expected[t] = dict(tick=t,slot=slot,slots=pool,payload=list(payload))
    io.require(all(a['effective_gait_contribution']>b['effective_gait_contribution']
                   for a,b in zip(curve,curve[1:])), 'Extended plant must monotonically replace the gait branch')
    schedule = dump(args.out/'schedule.json',dict(base_sha256=base['sha256'],pawn=pawn,serial=serial,
                       class_id=identity[0],layout=dict(body=9,slots=32,active=34,dynamic=33,version=35),
                       frames=[expected[t] for t in range(first,last+1)]))
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'],base['path'],schedule['path'],str(candidate)],timeout=420,capture_output=True)
    (args.out/'writer.log').write_bytes(run.stdout+run.stderr)
    run.check_returncode()
    output = pin_demo(candidate)
    changes = compare_ordinary_scope(base,candidate,range(first,last+1))
    diff,frame_count = check_envelope(base['path'],candidate,first)
    io.require(diff==changes and all(kind==7 and first<=t<=last
               for kind,t in changed_frames(base['path'],candidate)),'Only the declared ordinary window may change')
    def audit_candidate():
        q,actual = read_frames(tools,candidate,{t:len(r['payload']) for t,r in expected.items()},identity,
                               args.out/'candidate-query.json')
        io.require(actual==expected,'Complete candidate slot pool, active slot or payload differs')
        return q
    reader = tools.tool('demo-writer')
    with ThreadPoolExecutor(max_workers=2) as pool:
        final_query = pool.submit(audit_candidate)
        complements = [complementary_fields(reader,p,pawn,first,last,include_pool=True) for p in (base['path'],candidate)]
        candidate_query = final_query.result()
    io.require(complements[0]==complements[1],'Unrelated entity fields were changed')
    events = event_rows(Path(cohort['original']['path']))
    io.require(event_rows(candidate)==event_rows(Path(base['path']))==events,'Source event stream changed')
    for name,options in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        check = subprocess.run([str(reader),name,*options,str(candidate)],timeout=360,capture_output=True)
        (args.out/f'{name}.log').write_bytes(check.stdout+check.stderr)
        check.check_returncode()
    tools.check_unchanged()
    refs = [cohort_ref,slot_ref,stock_ref,plan_ref,collection_ref,motion_ref,mapping_ref,base_query,candidate_query,schedule,writer]
    io.require(all(io.pin(r['path'])==r for r in refs) and pin_demo(base['path'])==base and pin_demo(candidate)==output,
               'Inputs changed during planted fade build')
    components = [dict(r,planted_onset=onset) if r is part else r for r in cohort['components']]
    result = dict(schema='grounded-fade-cohort.v1',producer=io.pin(__file__),candidate=output,parent=cohort['parent'],
                  original=cohort['original'],components=components,retained_frames_byte_exact=True,
                  base=base,base_cohort=cohort_ref,phase_plan=plan_ref,source_clock=cohort['source_clock'],
                  curve=curve,dependencies=refs,checks=dict(parent_outside_windows_byte_exact=True,
                  frame_count=frame_count,changed_frames=changes,events_preserved=len(events),
                  all_pool_slots_and_payloads_verified=True,complement=complements[0]),promoted=False)
    print(dump(args.out/'result.json',result),flush=True)


if __name__ == '__main__':
    main()
