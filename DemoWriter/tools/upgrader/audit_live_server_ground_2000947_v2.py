"""Full six-state ground comparisons under the sealed native reversal policy."""
import argparse
import collections
import json
from pathlib import Path
import struct
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .ground_body_values_2000947_v1 import update,input_vector
from .audit_live_server_stationary_2000947_v1 import state as stationary_state,FLOATS
from .body_orientation_values_2000947_v1 import angle_difference


def state(row):
    return dict(stationary_state(row),plant_start_tick=struct.unpack_from('<i',bytes.fromhex(row['state_hex']),0x28)[0])


def evaluate(before,after):
    why=[];a=state(before);b=state(after)
    if after['global_tick_candidate']!=before['global_tick_candidate']+1:why.append('missing_prior_tick')
    if any(before[k]!=after[k]for k in('pawn','controller','pawn_full_handle','controller_full_handle')):why.append('generation_changed')
    for row in(before,after):
        if row['simulation_tick']!=row['global_tick_candidate']:why.append('simulation_clock_not_current')
        if row['values']['previous_aim_yaw']!=row['values']['aim_yaw']:why.append('after_update_aim_copy_not_ready')
        if not(row['flags']&1 and row['current_move_type']==1 and row['flag58']==0 and row['was_on_ground']==1):why.append('outside_grounded_initialized_domain')
        clock=row['server_recoil'];rules=clock['rules']
        if clock['owner_world']!=0 or clock['global_fraction']!=0 or rules is None or rules['game_paused']or rules['total_paused_ticks']!=0:why.append('outside_clock_domain')
        if not row['paired_state_equal']or not clock['outer_paired_equal']or not row['ground_motion_inputs']['outer_paired_equal']:why.append('unpaired_input')
    if a['ground_state']not in range(1,7):why.append('outside_ground_state_table')
    result=dict(previous_tick=before['global_tick_candidate'],tick=after['global_tick_candidate'],before=a,observed=b,exclusion_reasons=sorted(set(why)),eligible=not why)
    if why:return result
    raw=bytes.fromhex(after['state_hex']);motion=after['ground_motion_inputs'];intent=input_vector(motion['forward'],motion['left'])
    parameters=dict(scene_body_yaw=before['scene_absolute_angles'][1],aim_yaw=after['values']['aim_yaw'],horizontal_speed=after['values']['horizontal_speed'],
        maxspeed=after['values']['maxspeed'],body_tick=after['global_tick_candidate'],weapon_gameplay_state=after['stationary_weapon_input']['gameplay_state'],
        intent=intent,velocity_direction=list(struct.unpack_from('<3f',raw,0x90)),duck_amount=motion['duck'])
    errors=[];stored=list(struct.unpack_from('<3f',raw,0x5c))
    if struct.pack('<3f',*intent)!=struct.pack('<3f',*stored):errors.append(dict(field='consumed_intent',predicted=intent,observed=stored))
    if struct.pack('<f',motion['duck'])!=raw[0xb0:0xb4]:errors.append(dict(field='duck_input',predicted=motion['duck'],observed=struct.unpack_from('<f',raw,0xb0)[0]))
    predicted=update(a,**parameters)
    for name,value in predicted['state'].items():
        exact=struct.pack('<f',value)==struct.pack('<f',b[name])if name in FLOATS else value==b[name]
        if not exact:errors.append(dict(field=name,predicted=value,observed=b[name]))
    for name,target in [('body_yaw',after['values']['body_yaw']),('computed_signed_difference',struct.unpack_from('<f',raw,0xcc)[0]),
        ('computed_absolute_difference',struct.unpack_from('<f',raw,0xd0)[0]),('computed_aim_speed',struct.unpack_from('<f',raw,0xd4)[0])]:
        if struct.pack('<f',predicted[name])!=struct.pack('<f',target):errors.append(dict(field=name,predicted=predicted[name],observed=target))
    if predicted['computed_input_direction']!=raw[0x59]:errors.append(dict(field='input_compass',predicted=predicted['computed_input_direction'],observed=raw[0x59]))
    nontrivial='moving_approach'in predicted['trace']and abs(angle_difference(parameters['aim_yaw'],parameters['scene_body_yaw']))>1
    return dict(**result,parameters=parameters,predicted=predicted,errors=errors,exact=not errors,nontrivial_moving=nontrivial)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('control','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args(argv);cr,c=document(a.control);live=c['live_server_ground'];pr,plan=io.document(live['plan']['path'])
    io.require(pr==live['plan']and plan['primitive']==io.pin(Path(update.__code__.co_filename))
        and c['owned_process_closed']and c['process_exit_code']==0 and c['runtime_unchanged']and c['sources_unchanged']
        and live['settings_restored']and c['frames_saved']==0 and not c['dll_injection']
        and c['process_memory_writes']==c['engine_function_calls']==0,'Exact closed restored source acquisition and sealed primitive required')
    io.require([w['case']for w in live['windows']]==[v['name']for v in plan['cases']],'Complete six prescribed movement cases required')
    windows=[];all_pairs=[]
    for w in live['windows']:
        pairs=[dict(case=w['case'],**evaluate(x,y))for x,y in zip(w['rows'],w['rows'][1:])];selected=[v for v in pairs if v['eligible']]
        starts=sum(any(k in v['predicted']['trace']for k in('begin2','hold2'))for v in selected)
        plants=sum(any(k in v['predicted']['trace']for k in('begin6','hold6','restart6'))for v in selected)
        dynamic=sum(v['nontrivial_moving']for v in selected)
        idle_starts=sum('idle_to3'in v['predicted']['trace']for v in selected)
        crouched=w['case'].startswith('crouch')
        floors=len(selected)>=30 and dynamic>=3 and(idle_starts>=1 if crouched else starts>=2 and plants>=2)
        windows.append(dict(case=w['case'],observations=len(w['rows']),eligible=len(selected),exact=sum(v['exact']for v in selected),start2=starts,plant6=plants,
            dynamic_moving=dynamic,idle_to3=idle_starts,coverage_floors_pass=floors,exclusions=dict(collections.Counter(reason for v in pairs for reason in v['exclusion_reasons']))))
        all_pairs.extend(pairs)
    selected=[v for v in all_pairs if v['eligible']];misses=[v for v in selected if not v['exact']]
    doc=dict(schema='live-server-ground-comparison.2000947.v2',producer=io.pin(__file__),control=cr,plan=pr,primitive=plan['primitive'],windows=windows,rows=all_pairs,
        eligible_pairs=len(selected),exact_pairs=len(selected)-len(misses),mismatch_count=len(misses),all_eligible_mismatches_retained=True,
        all_six_coverage_floors_pass=all(w['coverage_floors_pass']for w in windows),native_numeric_domain_pass=not misses and all(w['coverage_floors_pass']for w in windows),
        source_intent_or_initialization_qualified=False,candidate_changed=False,conversion_qualified=False)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase ground comparison required')
    with a.out.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),windows=windows,mismatches=len(misses),domain_pass=doc['native_numeric_domain_pass'])))


if __name__=='__main__':main()
