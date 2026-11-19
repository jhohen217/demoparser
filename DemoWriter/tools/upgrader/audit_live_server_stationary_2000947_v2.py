"""Compare all eligible stationary predictions to a predeclared native gate."""
import argparse
import collections
import json
from pathlib import Path
import struct
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .stationary_body_values_2000947_v2 import update

FLOATS=dict(turn_angle=0x2c,previous_aim_yaw=0x30,rotation_rate=0xb8)
INTS=dict(action_start_tick=0x20,static_timer_start_tick=0x24)


def state(row):
    raw=bytes.fromhex(row['state_hex']);io.require(len(raw)==0xe0,'Complete original state bytes required')
    return dict(ground_state=raw[0x19],direction=raw[0x1a],was_stationary=raw[0x1d],
        **{k:struct.unpack_from('<f',raw,o)[0]for k,o in FLOATS.items()},
        **{k:struct.unpack_from('<i',raw,o)[0]for k,o in INTS.items()})


def evaluate(before,after):
    why=[];a=state(before);b=state(after)
    if after['global_tick_candidate']!=before['global_tick_candidate']+1:why.append('missing_prior_tick')
    if any(before[k]!=after[k]for k in('pawn','controller','pawn_full_handle','controller_full_handle')):why.append('generation_changed')
    for row in(before,after):
        if not(row['flags']&1 and row['current_move_type']==1 and row['flag58']==0 and row['was_on_ground']==1):why.append('outside_grounded_initialized_domain')
        clock=row['server_recoil'];rules=clock['rules']
        if clock['owner_world']!=0 or clock['global_fraction']!=0 or rules is None or rules['game_paused']or rules['total_paused_ticks']!=0:why.append('outside_actual_clock_domain')
        if not row['paired_state_equal']or not clock['outer_paired_equal']or not row['stationary_weapon_input']['outer_paired_equal']:why.append('unpaired_input')
    if a['ground_state']not in(1,4,5):why.append('unimplemented_prior_ground_state')
    if not 0<=after['values']['horizontal_speed']<=10:why.append('moving_input')
    result=dict(previous_tick=before['global_tick_candidate'],tick=after['global_tick_candidate'],before=a,observed=b,exclusion_reasons=sorted(set(why)),eligible=not why)
    if why:return result
    predicted=update(a,scene_body_yaw=before['scene_absolute_angles'][1],aim_yaw=after['values']['aim_yaw'],
        horizontal_speed=after['values']['horizontal_speed'],body_tick=after['global_tick_candidate'],
        weapon_gameplay_state=after['stationary_weapon_input']['gameplay_state'])
    errors=[]
    for name,value in predicted['state'].items():
        exact=struct.pack('<f',value)==struct.pack('<f',b[name])if name in FLOATS else value==b[name]
        if not exact:errors.append(dict(field=name,predicted=value,observed=b[name]))
    raw=bytes.fromhex(after['state_hex'])
    for name,target in [('body_yaw',after['values']['body_yaw']),('computed_signed_difference',struct.unpack_from('<f',raw,0xcc)[0]),
        ('computed_absolute_difference',struct.unpack_from('<f',raw,0xd0)[0]),('computed_aim_speed',struct.unpack_from('<f',raw,0xd4)[0])]:
        if struct.pack('<f',predicted[name])!=struct.pack('<f',target):errors.append(dict(field=name,predicted=predicted[name],observed=target))
    return dict(**result,predicted=predicted,errors=errors,exact=not errors)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('control','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args(argv);cr,control=document(a.control);live=control['live_server_stationary'];pr,plan=io.document(live['plan']['path'])
    io.require(pr==live['plan']and control['owned_process_closed']and control['process_exit_code']==0
        and control['runtime_unchanged']and control['sources_unchanged']and live['settings_restored']
        and control['frames_saved']==0 and not control['dll_injection']and control['engine_function_calls']==control['process_memory_writes']==0,
        'Closed restored genuine numeric-only stationary control required')
    io.require(plan['primitive']==io.pin(Path(update.__code__.co_filename))and live['profile']==plan['profile'],
        'Predeclared exact primitive/profile required')
    cosine_ref,cosine=io.document(plan['cosine_profile']['path'])
    io.require(cosine_ref==plan['cosine_profile']==live['cosine_profile']
        and io.pin(cosine['primitive']['path'])==cosine['primitive']
        and {k:v for k,v in live['cosine_module'].items()if k not in('base','image_size')}==cosine['module'],
        'Actual loaded cosine module and exact pure-math port required')
    all_pairs=[];windows=[]
    io.require([w['case']for w in live['windows']]==[c['name']for c in plan['cases']],'All six prescribed cases required')
    for w in live['windows']:
        rows=[dict(case=w['case'],**evaluate(x,y))for x,y in zip(w['rows'],w['rows'][1:])]
        admitted=[r for r in rows if r['eligible']];turn=sum('turn5'in r['predicted']['trace']for r in admitted);plant=sum('plant4'in r['predicted']['trace']for r in admitted)
        floors=len(admitted)>=20 and(turn>=5 if w['case'].startswith('fast')else plant>=5)
        windows.append(dict(case=w['case'],observations=len(w['rows']),eligible=len(admitted),exact=sum(r['exact']for r in admitted),turn5=turn,plant4=plant,
            coverage_floor_pass=floors,exclusions=dict(collections.Counter(v for r in rows for v in r['exclusion_reasons']))))
        all_pairs.extend(rows)
    admitted=[r for r in all_pairs if r['eligible']];misses=[r for r in admitted if not r['exact']]
    doc=dict(schema='live-server-stationary-comparison.2000947.v2',producer=io.pin(__file__),control=cr,plan=pr,
        primitive=plan['primitive'],cosine_profile=cosine_ref,windows=windows,rows=all_pairs,eligible_pairs=len(admitted),exact_pairs=len(admitted)-len(misses),
        mismatch_count=len(misses),all_eligible_errors_retained=True,coverage_floors_pass=all(w['coverage_floor_pass']for w in windows),
        native_numeric_domain_pass=not misses and all(w['coverage_floor_pass']for w in windows),
        source_conversion_or_initialization_qualified=False,candidate_changed=False,conversion_qualified=False)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase audit required')
    with a.out.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),windows=windows,mismatches=len(misses),domain_pass=doc['native_numeric_domain_pass'])))


if __name__=='__main__':main()
