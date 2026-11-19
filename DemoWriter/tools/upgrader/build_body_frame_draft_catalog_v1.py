"""Build whole-pawn draft target orientations from the complete original catalog.

Every observed cell is retained with an explicit decision. No demo is edited,
no recipe copied and no frozen qualification policy or candidate changed.
"""
import argparse
import collections
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .source_state_deltas_v1 import expand
from .timing_signal_deltas_v1 import expand_signals
from .source_scene_origin_v1 import origin
from .source_aim_values_v1 import f32
from .installed_item_models_v1 import item_models
from .body_frame_draft_policy_v1 import target_aim,step,wrap

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('catalog','audit','movement','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);cr,c=document(a.catalog);ar,audit=document(a.audit);mr,movement=document(a.movement)
    io.require(audit['catalog']==cr and audit['all_fresh_field_witnesses_exact']and pin_demo(c['source']['path'])==c['source'],'Qualified complete original input catalog required')
    sr,signals=document(Path(c['signals']['path']));io.require(sr==c['signals'],'Original timing inputs changed')
    clocks=[(r['label'],r['server_tick'])for r in c['clock']];labels=[t for t,_ in clocks];rules={t:v for t,_,v in expand(c['rules_records'],clocks)}
    io.require(all(not v['m_bGamePaused']and not v['m_bServerPaused']and v['m_nTotalPausedTicks']==v['m_nPauseStartTick']==0 for v in rules.values()),'This draft requires the observed unpaused source domain')
    loaded=[];items=set();timing_by_wire={r['actor']['pawn_wire']:r for r in signals['actors']}
    for entry in c['actors']:
        rr,actor=document(Path(entry['catalog']['path']));io.require(rr==entry['catalog'],'Original body input actor changed')
        timing_entry=timing_by_wire[entry['actor']['pawn_wire']];tr,timing=document(Path(timing_entry['signals']['path']));io.require(tr==timing_entry['signals'],'Original weapon timeline changed')
        for r in timing['changes']:
            if r.get('weapon'):items.add(r['weapon'].get('m_iItemDefinitionIndex'))
        loaded.append((entry,actor,timing))
    items.discard(None);names=item_models(sorted(items));by_item={r['item_def_index']:r['name']for r in names['items']}
    data=collections.defaultdict(list)
    for e in movement['entries']:
        if e.get('name'):data[e['name']].append(e)
        if e['root']!=e.get('name'):data[e['root']].append(e)
    def maximum(weapon):
        if not weapon:return None
        name=by_item.get(weapon.get('m_iItemDefinitionIndex'));entries=data.get(name,[]);values=set()
        for e in entries:
            pair=e['maxspeed_by_mode'];mode=weapon.get('m_weaponMode')
            if pair is not None:
                if pair[0]==pair[1]:values.add(pair[0])
                elif mode in(0,1):values.add(pair[mode])
            elif e['maxspeed_scalar']is not None:values.add(e['maxspeed_scalar'])
        return next(iter(values))if len(values)==1 else None
    a.out.mkdir();outputs=[];counts=collections.Counter();cells=0;changed=0
    for entry,actor,timing in loaded:
        rows=[];previous=None;previous_label=None;previous_tick=None;previous_alive=False;converted=None
        source_states=expand(actor['records'],clocks);weapon_states=expand_signals(timing['changes'],labels)
        for (label,tick,values),weapon in zip(source_states,weapon_states):
            cells+=1;io.require(label==weapon['tick'],'Exact original weapon/body label join required')
            body=values['m_angRotation'];alive=values['m_iHealth']>0 and values['m_lifeState']==0;aim=None;decision={}
            if not alive:angle=list(body);status='inactive_original';converted=wrap(body[1])
            elif previous is None or not previous_alive or previous_tick!=tick-1:
                angle=list(body);converted=wrap(body[1]);status='source_seed_or_missing_prior_tick'
            elif any(v is None for v in(body,previous['m_angRotation'],values['m_angEyeAngles'])):
                raise ValueError('Core angle state absent on a live source cell')
            else:
                aim=target_aim(values,previous,tick);now=origin(values);before=origin(previous)
                decision=step(source_body=body,previous_source_body=previous['m_angRotation'],previous_converted_yaw=converted,
                    aim_yaw=aim['yaw'],displacement_xy=[f32(now[i]-before[i])for i in(0,1)],maxspeed=maximum(weapon['weapon']),
                    on_ground=bool(values['m_fFlags']&1),move_type=values['m_MoveType'])
                converted=decision['yaw'];angle=[body[0],converted,body[2]];status=decision['branch']
            differs=angle!=body;changed+=differs;counts[status]+=1
            rows.append(dict(label=label,server_tick=tick,original=body,converted=angle,status=status,changed=differs,aim=aim,decision=decision))
            previous=values;previous_label=label;previous_tick=tick;previous_alive=alive
        path=a.out/f"pawn-{entry['actor']['pawn']}-{entry['actor']['pawn_wire']>>14}.json"
        doc=dict(schema='body-frame-draft-actor.v1',actor=entry['actor'],rows=rows,native_qualified=False,production_ready=False)
        with path.open('x',encoding='utf8')as f:json.dump(doc,f,separators=(',',':'))
        outputs.append(dict(actor=entry['actor'],catalog=io.pin(path),observations=len(rows),changed=sum(r['changed']for r in rows)))
        print(json.dumps(dict(pawn=entry['actor']['pawn'],cells=len(rows),changed=outputs[-1]['changed'])),flush=True)
    io.require(cells==c['actor_packet_cells']==65660 and io.pin(a.catalog)==cr and io.pin(a.movement)==mr,'Complete unchanged source coverage required')
    result=dict(schema='body-frame-draft-catalog.v1',producer=io.pin(__file__),policy=io.pin(Path(step.__code__.co_filename)),source=c['source'],original_catalog=cr,original_audit=ar,
        movement_data=mr,item_names=names,actors=outputs,source_cells=cells,changed_cells=changed,decision_counts=dict(counts),whole_observed_timelines=True,
        ordinary_and_checkpoint_angle_policy='One converted orientation per source label; apply to both original physical copies only after checking that their original angle values agree.',
        motion_input='Original packet displacement per1/64s, proven to affect the public converter by the separate causal experiment. Not asserted physical velocity.',
        recoil_role='Declared old single-base to current predictable translation, prior source snapshot with current server_tick+1; old physics equivalence unqualified.',
        stationary_policy='Retain original stationary/nonwalking angular motion in the converted frame; not claimed to implement current idle/turn-on-spot branches.',
        limitations=['Source branch selection/initialization is inferred.','Physical speed, dynamic weapon modes and old recoil transfer remain unqualified.','Source gaps/inactive/respawn cells retain original angles.','Current idle/grounded/turn/ladder transitions still need their complete implementation and native checks.'],
        demo_written=False,candidate_changed=False,native_qualified=False,production_ready=False,conversion_qualified=False)
    path=a.out/'draft.json';path.write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(dict(report=io.pin(path),cells=cells,changed=changed,decisions=dict(counts))))

if __name__=='__main__':main()
