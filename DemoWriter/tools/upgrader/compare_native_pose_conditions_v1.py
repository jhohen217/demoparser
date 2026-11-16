"""Compare a repeated baseline with an isolated cached-pose intervention."""
import argparse
import collections
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .readonly_pose_metrics_v1 import JOINTS,unit,conjugate,multiply,rotate,angle
from .current_capture_2000939.readonly_observer_modes_2000943_v1 import require_follow_target


def actor_difference(a,b,role):
    old,new=a[role],b[role]
    io.require(old['bone_order_sha256']==new['bone_order_sha256'] and old['names']==new['names'] and
               old['model_name']==new['model_name'],'Matching model and bone order required')
    def relative(actor):
        root=actor['pawn']['records'][0];inverse=conjugate(unit(root[4:8]))
        return [(rotate(inverse,[v[i]-root[i] for i in range(3)]),multiply(inverse,unit(v[4:8]))) for v in actor[role]['records']]
    x,y=relative(a),relative(b)
    io.require(len(x)==len(y)==len(old['names']) and x,'Complete paired bone arrays required')
    distances=[math.dist(u[0],v[0]) for u,v in zip(x,y)]
    rotations=[angle(u[1],v[1]) for u,v in zip(x,y)]
    at=max(range(len(distances)),key=distances.__getitem__)
    result=dict(bones=len(x),maximum_position=max(distances),rms_position=math.sqrt(sum(v*v for v in distances)/len(x)),
                maximum_position_bone=old['names'][at],maximum_angle=max(rotations),
                world_root_distance=math.dist(old['records'][0][:3],new['records'][0][:3]),
                fourth_component_maximum=max(abs(u[3]-v[3]) for u,v in zip(old['records'],new['records'])),
                records_exactly_equal=old['records']==new['records'])
    selected=[i for i,n in enumerate(old['names']) if n in JOINTS] if role=='pawn' else list(range(len(x)))
    io.require(selected,'Named-joint measurement subset is empty')
    result.update(measured_joint_count=len(selected),joint_maximum_position=max(distances[i] for i in selected),
                  joint_maximum_angle=max(rotations[i] for i in selected))
    return result


def effect(noise,change,thresholds):
    reliable=(noise['joint_maximum_position']<=thresholds['repeat_noise_position_ceiling'] and
              noise['joint_maximum_angle']<=thresholds['repeat_noise_angle_ceiling'] and
              noise['world_root_distance']<=thresholds['repeat_noise_position_ceiling'])
    position=max(thresholds['position_floor_units'],noise['joint_maximum_position']*thresholds['repeat_noise_multiplier'])
    rotation=max(thresholds['rotation_floor_degrees'],noise['joint_maximum_angle']*thresholds['repeat_noise_multiplier'])
    different=change['joint_maximum_position']>position or change['joint_maximum_angle']>rotation
    return dict(baseline_repeat_sensitive_enough=reliable,position_limit=position,angle_limit=rotation,
                change_exceeds_limit=different,classification='inconclusive_repeat_noise' if not reliable else
                'difference_detected' if different else 'no_material_difference_in_measured_joints')


def indexed(report):
    seen=collections.Counter();result={}
    for sample in report['samples']:
        key=(sample['requested_observer_mode'],sample['requested_tick']);ordinal=seen[key];seen[key]+=1
        io.require(sample['console_label_stable'] and sample['actual_paused_console_label']==sample['requested_tick'] and
                   sample.get('demo_player_before',{}).get('normalized_tick_readonly_candidate')==sample['requested_tick']==
                   sample.get('demo_player_after',{}).get('normalized_tick_readonly_candidate'),'Exact console/read-only labels required')
        io.require(sample.get('observer_target',{}).get('mode')==key[0] and len(sample['actors'])==1 and not sample['errors'],
                   'One exact camera-qualified actor required')
        actor=sample['actors'][0]
        io.require(sample.get('observer_target_bracketed'),'Paired observer target witnesses required')
        require_follow_target(sample['observer_target'],sample.get('observer_target_after',{}),key[0],actor)
        io.require(sample['observer_target']['target_wire_handle']==actor['source_wire_handle'] and
                   actor['native_weapon_state']['two_pass_equal'],'Exact followed actor and native state witness required')
        result[(*key,ordinal)]=(sample,actor)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True);parser.add_argument('--baseline',type=Path,required=True)
    parser.add_argument('--repeat',type=Path,required=True);parser.add_argument('--treatment',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase report required')
    _,plan=io.document(args.plan);refs={};reports={}
    for role,path in [('baseline',args.baseline),('repeat',args.repeat),('treatment',args.treatment)]:
        refs[role]=io.pin(path);io.require(refs[role]['bytes']<=16*1024**2,'Bounded pose observation required')
        report=json.loads(path.read_text(encoding='utf8'))
        io.require(report['state']=='observations_collected' and not report['failures'] and report['owned_process_closed'] and
                   report['process_exit_code']==0 and report['source_unchanged'] and report['runtime_unchanged'] and report['alias_removed'],
                   'Successful closed observations required')
        expected=plan['candidate'] if role=='treatment' else plan['source']
        io.require(report['demo']==expected,'Condition demo differs from plan')
        reports[role]=report
    io.require(reports['baseline']['runtime']==reports['repeat']['runtime']==reports['treatment']['runtime'] and
               reports['baseline']['producer']==reports['repeat']['producer']==reports['treatment']['producer'] and
               reports['baseline']['reader']==reports['repeat']['reader']==reports['treatment']['reader'] and
               reports['baseline']['observer_mode_witness']==reports['repeat']['observer_mode_witness']==reports['treatment']['observer_mode_witness'],
               'Same capture program/runtime required across conditions')
    indices={role:indexed(report) for role,report in reports.items()}
    io.require(indices['baseline'].keys()==indices['repeat'].keys()==indices['treatment'].keys(),'Complete matched sample keys required')
    expected=collections.Counter((mode,tick) for mode in plan['native_plan']['observer_modes'] for tick in plan['native_plan']['ticks'])
    actual=collections.Counter((mode,tick) for mode,tick,_ in indices['baseline'])
    io.require(actual==expected,'Every planned control, treatment and repeated label is required')
    rows=[]
    for key,(sample_a,a) in indices['baseline'].items():
        sample_repeat,repeat=indices['repeat'][key];sample_b,b=indices['treatment'][key]
        io.require(a['native_weapon_state']['profile']==repeat['native_weapon_state']['profile']==b['native_weapon_state']['profile'],
                   'Matching weapon-state schema witness required')
        states=[v['native_weapon_state']['values']['m_iWeaponGameplayAnimState'] for v in [a,repeat,b]]
        exposed=134<=key[1]<157
        io.require(states[:2]==[50,50] and states[2]==11 if exposed else states[0]==states[1]==states[2],
                   'Native treatment was not observed as planned')
        roles={}
        for role in ['pawn','weapon']:
            aa=actor_difference(a,repeat,role);ab=actor_difference(a,b,role)
            roles[role]=dict(baseline_repeat=aa,baseline_treatment=ab,effect=effect(aa,ab,plan['thresholds']))
        rows.append(dict(key=list(key),native_states=states,exposed=exposed,roles=roles,
                         clock_candidate_times=[s['before_clock']['time_candidate'] for s in [sample_a,sample_repeat,sample_b]],
                         native_weapon_state_values=[v['native_weapon_state']['values'] for v in [a,repeat,b]]))
    exposed=[r for r in rows if r['exposed']]
    io.require(len(exposed)>=6 and {r['key'][0] for r in exposed}=={2,3},'Replicated treated labels in both cameras required')
    result=dict(schema='native-cached-pose-causal-comparison.v1',producer=io.pin(__file__),plan=io.pin(args.plan),
                observations=refs,thresholds=plan['thresholds'],rows=rows,exposed_comparisons=len(exposed),
                classifications=dict(collections.Counter(v['effect']['classification'] for r in exposed for v in r['roles'].values())),
                all_bone_diagnostics_retained=True,frames_saved=0,conversion_qualified=False,promoted=False,
                limitations='Exact paused demo labels and paired cached model/pose reads. This does not qualify renderer submission, all playback phases, full animation accuracy or all weapon actions.')
    args.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(json.dumps(result['classifications']))
    return 0


if __name__=='__main__':raise SystemExit(main())
