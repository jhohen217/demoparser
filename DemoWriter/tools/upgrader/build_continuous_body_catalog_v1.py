"""One continuous source-driven body controller per original pawn history.

This replaces old stationary/nonwalking-angle retention in the draft. Source
motion is an explicitly qualified-in-controls estimate; old convars,private
noclip,initialization,recoil transfer and boundary proxies remain declared
draft assumptions until complete native conversion gates establish fidelity.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .source_state_deltas_v1 import expand,canonical,verify
from .timing_signal_deltas_v1 import expand_signals
from .source_scene_origin_v1 import origin
from .source_aim_values_v1 import f32
from .installed_item_models_v1 import item_models
from .body_frame_draft_policy_v1 import target_aim
from .stationary_body_values_2000947_v2 import normalize
from .source_motion_estimate_v1 import estimate,local,normalized
from .actual_move_type_values_2000947_v1 import actual_move_type
from .body_selector_values_2000947_v3 import update


def seed(tick,aim,grounded):
    return dict(ground_state=1,direction=0,action_start_tick=tick,static_timer_start_tick=0,plant_start_tick=tick,
        turn_angle=0.,previous_aim_yaw=aim,was_stationary=int(grounded),rotation_rate=0.,current_move_type=1 if grounded else 2,
        was_on_ground=int(grounded),flag58=0,air_action=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('catalog','audit','movement','friction','jumps','holdout-audit','out'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--unrecorded-entity-friction',type=float,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);cr,c=document(a.catalog);ar,audit=document(a.audit);mr,movement=document(a.movement)
    io.require(math.isfinite(a.unrecorded_entity_friction)and 0<=a.unrecorded_entity_friction<=10,'Explicit bounded unrecorded entity-friction assumption required')
    fr,friction=document(a.friction);jr,jumps=document(a.jumps);hr,heldout=document(a.holdout_audit)
    io.require(audit['catalog']==cr and audit['all_fresh_field_witnesses_exact']and pin_demo(c['source']['path'])==c['source'],'Exact original source input catalog required')
    io.require(friction['original_catalog']==cr and jumps['original_catalog']==cr,'Exact friction/jump lineage required')
    io.require(all(v['frame']['command']==13 and v['frame']['label']==3841 and v['value']is None and v['primary_value']==1.
        for v in friction['alternate_differences']),'Only the explicitly retained checkpoint friction loss is admitted')
    hcr,hc=document(Path(heldout['control']['path']));hpr,hplan=document(Path(hc['live_server_ground']['plan']['path']))
    io.require(hcr==heldout['control']and hpr==hc['live_server_ground']['plan']and heldout['passed']
        and hplan['estimator']==io.pin(Path(estimate.__code__.co_filename))and heldout['parameters']==hplan['estimator_parameters'],
        'Exact fixed estimator and independent passing holdout required')
    parameters=heldout['parameters'];clocks=[(r['label'],r['server_tick'])for r in c['clock']];labels=[t for t,_ in clocks]
    rules=list(expand(c['rules_records'],clocks));io.require(all(not v['m_bGamePaused']and not v['m_bServerPaused']and v['m_nTotalPausedTicks']==v['m_nPauseStartTick']==0 for _,_,v in rules),'Observed unpaused source domain required')
    sr,signals=document(Path(c['signals']['path']));io.require(sr==c['signals'],'Original weapon timelines changed')
    timing_by_wire={v['actor']['pawn_wire']:v for v in signals['actors']};friction_by_wire={v['actor']['pawn_wire']:v for v in friction['actors']}
    jump_set={(r['actor']['pawn_wire'],r['source_label'])for r in jumps['rows']};io.require(len(jump_set)==50,'Complete original accepted jumps required')
    loaded=[];items=set()
    for entry in c['actors']:
        ref,actor=document(Path(entry['catalog']['path']));io.require(ref==entry['catalog'],'Original actor changed')
        timing_entry=timing_by_wire[entry['actor']['pawn_wire']];tr,timing=document(Path(timing_entry['signals']['path']));io.require(tr==timing_entry['signals'],'Original timing actor changed')
        for row in timing['changes']:
            if row.get('weapon'):items.add(row['weapon'].get('m_iItemDefinitionIndex'))
        loaded.append((entry,actor,timing))
    items.discard(None);names=item_models(sorted(items));by_item={v['item_def_index']:v['name']for v in names['items']};data=collections.defaultdict(list)
    for v in movement['entries']:
        if v.get('name'):data[v['name']].append(v)
        if v['root']!=v.get('name'):data[v['root']].append(v)
    def maximum(weapon):
        if not weapon:return None
        values=set()
        for row in data.get(by_item.get(weapon.get('m_iItemDefinitionIndex')),[]):
            pair=row['maxspeed_by_mode'];mode=weapon.get('m_weaponMode')
            if pair is not None:
                if pair[0]==pair[1]:values.add(pair[0])
                elif mode in(0,1):values.add(pair[mode])
            elif row['maxspeed_scalar']is not None:values.add(row['maxspeed_scalar'])
        return next(iter(values))if len(values)==1 else None
    a.out.mkdir();outputs=[];totals=collections.Counter();jump_used=set();branches=collections.Counter()
    for entry,actor,timing in loaded:
        wire=entry['actor']['pawn_wire'];points={tick:(label,dict(v))for label,tick,v in expand(actor['records'],clocks)}
        scalar=friction_by_wire[wire];verify(scalar['records'],clocks,scalar['source_digest'],len(clocks))
        last_friction=None;friction_carried=set();friction_assumed=set()
        for _,tick,value in expand(scalar['records'],clocks):
            recorded_friction=value['m_flFriction']
            if recorded_friction is not None:last_friction=recorded_friction
            elif last_friction is not None:friction_carried.add(tick)
            else:friction_assumed.add(tick)
            # Separate declared projection: hold the last recorded value when
            # a checkpoint loses the property. The scalar catalog preserves
            # the original None; this does not relabel it as recorded1.
            points[tick][1]['m_flFriction']=last_friction if last_friction is not None else a.unrecorded_entity_friction
        weapons={v['tick']:v for v in expand_signals(timing['changes'],labels)}
        rows=[];previous=None;previous_tick=None;previous_alive=False;state=None;body=None;counts=collections.Counter();digest=hashlib.sha256()
        for label,tick in clocks:
            values=points[tick][1];original=values['m_angRotation'];alive=values['m_iHealth']>0 and values['m_lifeState']==0;aim=None;trace=[];pulse=(wire,label)in jump_set
            if alive and tick in friction_carried:counts['alive_friction_carried_from_prior_recorded_value']+=1
            if alive and tick in friction_assumed:counts['alive_entity_friction_uses_explicit_unrecorded_assumption']+=1
            if not alive:
                angle=list(original);state=None;body=normalize(original[1]);status='inactive_original'
            elif previous is None or not previous_alive or previous_tick!=tick-1:
                body=normalize(original[1]);state=seed(tick,normalize(values['m_angEyeAngles'][1]),bool(values['m_fFlags']&1));angle=[original[0],body,original[2]];status='declared_lifecycle_or_gap_seed'
                io.require(not pulse,'A recorded jump at a seed needs a separate initial-pulse policy')
            else:
                aim=target_aim(values,previous,tick);aim['yaw']=normalize(f32(values['m_angEyeAngles'][1]+aim['punch'][1]));aim['pitch']=max(f32(-89.9),min(f32(89.9),normalize(f32(values['m_angEyeAngles'][0]+aim['punch'][0]))))
                expected=entry['actor']['controller']|(entry['actor']['controller_serial']<<14);io.require(values['m_hController']==expected,'Exact living source controller backlink required')
                # Explicit draft normal-competitive-context assumptions. The
                # private flag is not misrepresented as a recorded value.
                actual=actual_move_type(network_move_type=values['m_MoveType'],parent_has_owner=False,is_player_pawn=True,controller_resolved=True,controller_noclip=False)
                ground=None;proxy=False;discontinuity=False
                if values['m_fFlags']&1 and actual!=9 and not pulse:
                    stencil=[points.get(t)for t in range(tick-2,tick+3)]
                    if all(v is not None and v[1]['m_iHealth']>0 and v[1]['m_lifeState']==0 for v in stencil):
                        try:motion=estimate([v[1]for v in stencil],body_yaw=body,friction=parameters['friction'],stop_speed=parameters['stop_speed'],intent_deadzone=parameters['intent_deadzone'])
                        except ValueError:discontinuity=True
                    else:
                        proxy=True;now,before=origin(values),origin(previous);velocity=[f32((now[i]-before[i])*64)for i in(0,1)];speed=f32(math.hypot(*velocity));direction=normalized([*velocity,0.])
                        discontinuity=speed>1000;motion=dict(horizontal_speed=speed,velocity_direction=local(direction,body),intent=local(direction,values['m_angEyeAngles'][1]))
                    maximum_value=maximum(weapons[label]['weapon'])
                    if not discontinuity and maximum_value is None and motion['horizontal_speed']>10:discontinuity=True;counts['unresolved_moving_weapon_maximum']+=1
                    if not discontinuity:
                        weapon=weapons[label]['weapon'];reload_proxy=bool(weapon and weapon.get('m_bInReload'))
                        ground=dict(horizontal_speed=motion['horizontal_speed'],maxspeed=maximum_value or 1.,body_tick=tick,
                            weapon_gameplay_state=300 if reload_proxy else 50,intent=motion['intent'],velocity_direction=motion['velocity_direction'],duck_amount=values['m_flDuckAmount'])
                if discontinuity:
                    body=normalize(original[1]);state=seed(tick,aim['yaw'],bool(values['m_fFlags']&1));status='declared_motion_discontinuity_seed'
                else:
                    prediction=update(state,scene_body_yaw=body,aim_yaw=aim['yaw'],on_ground=bool(values['m_fFlags']&1),actual_move_type=actual,
                        air_action_pulse=pulse,ground_inputs=ground);state=prediction['state'];body=prediction['body_yaw'];trace=prediction['trace']
                    status='source_boundary_motion_proxy'if proxy else'continuous_source_estimate';branches.update(trace)
                    if pulse:jump_used.add((wire,label));counts['recorded_jump_pulses']+=1
                angle=[original[0],body,original[2]]
            counts[status]+=1;counts['changed_cells']+=canonical(angle)!=canonical(original)
            rows.append(dict(label=label,original=original,converted=angle,status=status,aim=None if aim is None else dict(pitch=aim['pitch'],yaw=aim['yaw'])))
            digest.update(canonical([label,angle,state])+b'\n');previous=values;previous_tick=tick;previous_alive=alive
        out=a.out/f"pawn-{entry['actor']['pawn']}-{wire>>14}.json";doc=dict(schema='continuous-body-draft-actor.v1',actor=entry['actor'],rows=rows,state_and_angle_digest=digest.hexdigest().upper(),counts=dict(counts))
        with out.open('x',encoding='utf8')as stream:json.dump(doc,stream,separators=(',',':'))
        outputs.append(dict(actor=entry['actor'],catalog=io.pin(out),observations=len(rows),changed=counts['changed_cells'],state_and_angle_digest=doc['state_and_angle_digest'],counts=dict(counts)));totals.update(counts)
        print(json.dumps(dict(pawn=entry['actor']['pawn'],**dict(counts))),flush=True)
    io.require(jump_used==jump_set and sum(v['observations']for v in outputs)==65660,'All source cells and recorded jump pulses required')
    for path,ref in[(a.catalog,cr),(a.audit,ar),(a.movement,mr),(a.friction,fr),(a.jumps,jr),(a.holdout_audit,hr)]:io.require(io.pin(path)==ref,'Pinned continuous input changed')
    report=dict(schema='continuous-body-draft-catalog.v1',producer=io.pin(__file__),selector=io.pin(Path(update.__code__.co_filename)),estimator=io.pin(Path(estimate.__code__.co_filename)),
        original_catalog=cr,original_audit=ar,source=c['source'],movement_data=mr,friction=fr,jumps=jr,holdout_audit=hr,parameters=parameters,item_names=names,actors=outputs,
        source_cells=65660,changed_cells=totals['changed_cells'],decision_counts=dict(totals),branch_counts=dict(branches),recorded_jumps_consumed=len(jump_used),whole_observed_timelines=True,
        unrecorded_entity_friction_assumption=a.unrecorded_entity_friction,
        original_angles_preserved_separately=True,native_seed_used=False,
        declared_assumptions=['Unparented current scenes and private controller noclip disabled; source parent sentinel is separately audited but native resolution/private flag is not recorded.',
            'Old global friction/stop-speed follow the current measured5.2/80domain; only entity friction is recorded.',
            'When checkpoint snapshots lose entity friction,hold its last explicitly recorded value within the same pawn generation; original unknowns remain in the scalar catalog.',
            'Before any recorded friction exists,use the explicit CLI value; this is a constructor-default assumption,not a recovered source field.',
            'Lifecycle/gap/discontinuity states use an explicit neutral seed; exact initialization remains unqualified.',
            'Missing five-packet boundaries use a declared backward-displacement proxy; never cross a source clock gap.',
            'Legacy single-base recoil transfer and reload-bool-to-state300timing are explicit draft mappings.',
            'Native body velocity deceleration filter and full old-source motion domains remain unqualified.'],
        demo_written=False,candidate_changed=False,production_ready=False,native_qualified=False,conversion_qualified=False)
    path=a.out/'draft.json'
    with path.open('x',encoding='utf8')as stream:json.dump(report,stream,indent=2)
    print(json.dumps(dict(report=io.pin(path),cells=65660,jumps=len(jump_used),counts=dict(totals),actor_bytes=sum(v['catalog']['bytes']for v in outputs))))


if __name__=='__main__':main()
