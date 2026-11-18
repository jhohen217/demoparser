"""Source-conditioned outlier screen for first accepted poses across demo labels.

This compares continuity with a genuine playback envelope. It does not establish
the original animation's pose accuracy, exact animation phase or visibility.
"""
import argparse
import bisect
import collections
import json
import time
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document as numeric_document
from .demo_file_io_v1 import pin_demo

GENUINE_SCHEMAS={'owned-readonly-genuine-control-playback.'+version+'.v1'
                 for version in ('2000943','2000945','2000946')}


def reference_recording(plan):
    if 'reference_recording'in plan:return plan['reference_recording']
    return plan['genuine_recording']


def validate_reference(plan,audit_ref,audit,observation):
    """Keep derived references distinct and require their independent native proof."""
    if plan.get('reference_kind','genuine')=='genuine':
        io.require(observation['schema']in GENUINE_SCHEMAS and audit['source']==audit['candidate'],
            'Genuine calibration requires untouched genuine playback')
        return None
    io.require(plan['reference_kind']=='derived_model_only'and
        observation['schema']=='owned-readonly-derived-control-playback.2000946.v1',
        'Explicit qualified derived playback reference required')
    provenance=observation['recording_provenance']
    ref,qualification=io.document(plan['reference_qualification']['path'])
    io.require(ref==plan['reference_qualification']and
        qualification['schema']=='model-only-reference-native-qualification.2000946.v1'and
        qualification['native_model_resource_cache_checks_passed']and
        qualification['all_source_weapon_handles_match']and
        qualification['observation']==audit['observation']and qualification['source_weapon_audit']==audit_ref and
        qualification['derivation']==provenance['derivation']and
        qualification['reference']==audit['candidate']==reference_recording(plan)and
        qualification['parent_source']==audit['source']==provenance['parent_source'],
        'Derived reference qualification or provenance differs')
    current,derivation=io.document(provenance['derivation']['path'])
    io.require(current==provenance['derivation'],'Derived control receipt changed')
    if derivation['schema']=='model-only-derived-agent-control.v2':
        from .current_capture_2000939.validate_recorded_reference_2000946_v2 import validate
    else:
        from .current_capture_2000939.validate_recorded_reference_2000946_v1 import validate
    validated=validate(derivation,current)
    normalized=dict(provenance)
    normalized['actors']={int(k):v for k,v in provenance['actors'].items()}
    io.require(validated==normalized,'Derived control admission changed')
    return ref


def wrapped_step(a,b):
    return abs((a-b+180)%360-180)


def context(row,previous,rules):
    boundary=row['label_boundary']
    if boundary['label_delta']!=1:return None,'skipped_labels'
    if not boundary.get('previous_pawn_lifetime_and_model_match'):return None,'pawn_lifetime_or_model'
    if previous is None:return None,'missing_previous_source_label'
    if row['active_weapon_wire_handle']!=previous['active_weapon_wire_handle']:return None,'weapon_switch'
    if row.get('recorded_weapon_class')!=rules['weapon_class'] or previous.get('recorded_weapon_class')!=rules['weapon_class']:
        return None,'other_weapon_class'
    states=(previous.get('recorded_weapon_gameplay_state'),row.get('recorded_weapon_gameplay_state'))
    allowed=rules.get('state_pairs')
    if allowed is not None:
        if list(states) not in allowed:return None,'action_or_action_transition'
    elif states!=(rules['previous_gameplay_state'],rules['gameplay_state']):return None,'action_or_action_transition'
    a,b=row.get('source_motion',{}),previous.get('source_motion',{})
    required={'m_angEyeAngles','m_fFlags','m_flDuckAmount','m_iHealth'}
    if not required<=a.keys() or not required<=b.keys():return None,'missing_source_motion'
    if not (a['m_fFlags']&1 and b['m_fFlags']&1):return None,'airborne'
    if a['m_iHealth']<=0 or a['m_iHealth']!=b['m_iHealth']:return None,'health_change'
    if max(wrapped_step(x,y) for x,y in zip(a['m_angEyeAngles'][:2],b['m_angEyeAngles'][:2]))>rules['maximum_eye_angle_step_degrees']:
        return None,'eye_angle_jump'
    low,high=sorted([a['m_flDuckAmount'],b['m_flDuckAmount']])
    change=a['m_flDuckAmount']-b['m_flDuckAmount']
    if rules.get('stance_clock')=='source_packet_origins':
        change=(row.get('source_kinematics') or {}).get('duck_amount_change')
        if change is None:return None,'missing_source_stance_delta'
    if rules.get('include_stance_transitions') and abs(change)>rules['duck_direction_epsilon']:
        stance='crouch_enter' if change>0 else 'crouch_exit'
    elif high-low>rules['maximum_duck_amount_change']:return None,'stance_transition'
    elif high<=rules['standing_duck_maximum']:stance='standing'
    elif low>=rules['crouched_duck_minimum']:stance='crouched'
    else:return None,'intermediate_stance'
    if not all(k in boundary for k in ['root_relative_max_joint_step','root_relative_max_joint_angle_degrees','world_root_step']):
        return None,'missing_joint_metrics'
    if rules.get('movement_clock')=='source_packet_origins':
        motion=row.get('source_kinematics')
        if not motion:return None,'missing_source_kinematics'
        speed=bisect.bisect_left(rules['root_step_bins'],motion['planar_step_per_server_tick'])
    else:speed=bisect.bisect_left(rules['root_step_bins'],boundary['world_root_step'])
    key='|'.join([row['pawn_model'],row['weapon_model'],row['bone_order_sha256'],stance,str(speed)])
    if allowed is not None:key+='|state:'+str(states[0])+'>'+str(states[1])
    if rules.get('eye_step_bins')is not None:
        bins=rules['eye_step_bins']
        io.require(isinstance(bins,list)and bins and all(type(v)in(int,float)and 0<=v<=5 for v in bins)and
            bins==sorted(set(bins)),'Strict bounded eye-step bins required')
        motion=row.get('source_kinematics')or{};step=motion.get('eye_angle_max_step_per_server_tick')
        if step is None:return None,'missing_source_eye_step'
        key+='|eye_step:'+str(bisect.bisect_left(bins,step))
    return key,None


def boundary_rows(audit,rules,starts=()):
    first={}
    for row in audit['rows']:first.setdefault(row['demo_label'],row)
    jumps=[]
    for label,row in first.items():
        previous=first.get(label-1)
        if previous and 'm_angEyeAngles' in row.get('source_motion',{}) and 'm_angEyeAngles' in previous.get('source_motion',{}):
            if max(wrapped_step(x,y) for x,y in zip(row['source_motion']['m_angEyeAngles'][:2],previous['source_motion']['m_angEyeAngles'][:2]))>rules['maximum_eye_angle_step_degrees']:
                jumps.append(label)
    rows=[]
    for row in audit['rows']:
        if 'label_boundary' not in row:continue
        step=row['label_boundary']
        io.require(step['demo_label']==row['demo_label'],'Boundary and sampled label differ')
        previous=first.get(step['previous_demo_label'])
        key,reason=context(row,previous,rules)
        if any(start<=row['demo_label']<=start+rules.get('seek_warmup_labels',0) for start in starts):
            key,reason=None,'post_seek_settling'
        elif any(0<=row['demo_label']-jump<=rules.get('source_angle_jump_lookback_labels',0) for jump in jumps):
            key,reason=None,'recent_eye_angle_jump'
        rows.append(dict(demo_label=row['demo_label'],previous_demo_label=step['previous_demo_label'],group=key,
                         exclusion=reason,metrics=step,source_motion=row.get('source_motion'),
                         source_kinematics=row.get('source_kinematics'),
                         gameplay_state=row.get('recorded_weapon_gameplay_state'),
                         all_bone_metrics_retained=True))
    io.require(rows,'Label-boundary observations required')
    return rows


def calibrate(rows,rule):
    groups=collections.defaultdict(list)
    for row in rows:
        if row['group'] is not None:groups[row['group']].append(row['metrics'])
    result={}
    for name,values in groups.items():
        position=max(v['root_relative_max_joint_step'] for v in values)
        angle=max(v['root_relative_max_joint_angle_degrees'] for v in values)
        result[name]=dict(pairs=len(values),covered=len(values)>=rule['minimum_pairs_per_group'],
            reference_maximum_joint_step=position,reference_maximum_joint_angle=angle,
            position_limit=max(rule['position_floor_units'],rule['limit_factor']*position),
            angle_limit=max(rule['angle_floor_degrees'],rule['limit_factor']*angle))
        if rule.get('metric_limits'):
            limits={}
            for metric,setting in rule['metric_limits'].items():
                samples=sorted(v[metric] for v in values)
                maximum=samples[-1]
                limits[metric]=dict(reference_maximum=maximum,
                    reference_p95=samples[max(0,(95*len(samples)+99)//100-1)],
                    limit=maximum*setting['factor']+setting['absolute_allowance'])
            result[name]['metric_limits']=limits
    return result


def classify(row,groups):
    if row['exclusion'] is not None:return 'excluded_from_locomotion_screen'
    group=groups.get(row['group'])
    if group is None or not group['covered']:return 'uncovered_reference_group'
    step=row['metrics']
    if group.get('metric_limits'):
        if any(step[metric]>setting['limit'] for metric,setting in group['metric_limits'].items()):
            return 'outside_genuine_reference_envelope'
        return 'within_genuine_reference_envelope'
    if step['root_relative_max_joint_step']>group['position_limit'] or step['root_relative_max_joint_angle_degrees']>group['angle_limit']:
        return 'outside_genuine_reference_envelope'
    return 'within_genuine_reference_envelope'


def focus_gate(rows,capture):
    lo,hi=capture['focus_labels']
    focus=[r for r in rows if lo<=r['demo_label']<=hi]
    accepted_label=capture.get('within_reference_classification','within_genuine_reference_envelope')
    io.require(accepted_label in ('within_reference_envelope','within_genuine_reference_envelope'),
        'An explicit within-reference classification is required')
    passed=[r for r in focus if r['classification']==accepted_label]
    observed={(r['previous_demo_label'],r['demo_label'])for r in focus}
    accepted={(r['previous_demo_label'],r['demo_label'])for r in passed}
    missing=[pair for pair in capture['required_focus_pairs']if tuple(pair)not in observed]
    not_passed=[pair for pair in capture['required_focus_pairs']if tuple(pair)not in accepted]
    return dict(required_pairs_missing=missing,required_pairs_not_passed=not_passed,
        within_envelope=len(passed),eligible_pairs=sum(r['group']is not None for r in focus),
        passed=not not_passed and len(passed)>=capture['minimum_focus_pairs']and
               all(r['classification']==accepted_label for r in focus))


def load_audit(path):
    ref,audit=numeric_document(path)
    io.require(audit['schema']=='running-native-source-weapon-audit.v1' and audit['rows'] and
               not audit.get('missing_source_motion_fields') and all(row['source_active_weapon_matches'] for row in audit['rows']),
               'Source-motion audit with exact weapon identity required')
    observation_ref,observation=numeric_document(Path(audit['observation']['path']))
    io.require(observation_ref==audit['observation'] and observation['state']=='observations_collected' and
               observation['owned_process_closed'] and observation['process_exit_code']==0 and observation['source_unchanged'] and
               observation['runtime_unchanged'] and observation['alias_removed'] and observation['label_boundaries'] and
               all(w['paused_end_clock_matches_console'] for w in observation['running_windows']),
               'Closed source-pinned running observations required')
    io.require(pin_demo(audit['source']['path'])==audit['source'] and pin_demo(audit['candidate']['path'])==audit['candidate'],
               'Audited demos changed')
    return ref,audit,observation


def same_capture(reference,observation):
    io.require(reference.get('run_sample_limit',1000)==observation.get('run_sample_limit',1000),
               'Same running observation budget required')
    io.require(all(reference[k]==observation[k] for k in
                   ('producer','reader','runtime','running_metrics','requested_observer_modes','fast_mode')),
               'Same capture program, metrics, camera, read mode and runtime required')
    io.require(reference.get('observer_preroll_ticks',0)==observation.get('observer_preroll_ticks',0),
               'Same observer preroll required')
    io.require(reference.get('fixed_frame_time')==observation.get('fixed_frame_time'),
               'Same fixed frame-time setting required')
    io.require(reference.get('fps_limit')==observation.get('fps_limit')and
               reference.get('fps_limit_control_source')==observation.get('fps_limit_control_source'),
               'Same owned FPS limit and control producer required')
    io.require(reference.get('shutdown_control_source')==observation.get('shutdown_control_source'),
               'Same owned shutdown control required')
    io.require(all(reference.get(k)==observation.get(k)for k in('observer_preroll_source','frame_time_control_source')),
               'Same observation-control producers required')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['calibrate','compare'])
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--audit',type=Path,required=True)
    parser.add_argument('--calibration',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase seam report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    plan_ref,plan=io.document(args.plan);audit_ref,audit,observation=load_audit(args.audit)
    if plan['capture'].get('source_clock_kind'):
        io.require(audit.get('source_clock_kind')==plan['capture']['source_clock_kind'] and
                   audit.get('source_clock_added_offset')==0,'Planned source-state clock differs')
    io.require(observation['requested_observer_modes']==[plan['capture']['camera_mode']] and
               all(w['timescale']==plan['capture']['run_timescale'] for w in observation['running_windows']),
               'Camera and playback rate differ from the plan')
    starts=plan['capture']['reference_starts'] if args.mode=='calibrate' else [plan['capture']['candidate_start']]
    rows=boundary_rows(audit,plan['eligibility'],starts)
    extra_refs=[]
    if args.mode=='calibrate':
        extra=plan.get('additional_references',[])
        io.require(isinstance(extra,list) and len(extra)<=8,'Bounded additional genuine references required')
        for entry in extra:
            ref,extra_audit,extra_observation=load_audit(Path(entry['audit']['path']))
            io.require(ref==entry['audit'] and extra_audit['candidate']==reference_recording(entry),
                       'Additional planned reference changed')
            validate_reference(entry,ref,extra_audit,extra_observation)
            io.require(extra_audit.get('source_clock_kind')==audit.get('source_clock_kind') and
                       extra_audit.get('source_clock_added_offset')==0,
                       'Additional reference source-state clock differs')
            io.require(all(w['timescale']==plan['capture']['run_timescale'] for w in extra_observation['running_windows']),
                       'Additional reference playback rate differs')
            same_capture(extra_observation,observation)
            additional=boundary_rows(extra_audit,plan['eligibility'],entry['starts'])
            for row in additional:row['reference_audit']=ref
            rows.extend(additional);extra_refs.append(ref)
    result=dict(schema='source-conditioned-native-seam-screen.v1',mode=args.mode,producer=io.pin(__file__),plan=plan_ref,
                audit=audit_ref,rows=rows,excluded=dict(collections.Counter(r['exclusion'] for r in rows if r['exclusion'])),
                phase_qualified=False,renderer_qualified=False,conversion_qualified=False,promoted=False,frames_saved=0,
                limitations=plan['limitations'])
    if args.mode=='calibrate':
        io.require(args.calibration is None and audit['candidate']==reference_recording(plan),'Planned reference calibration required')
        qualification=validate_reference(plan,audit_ref,audit,observation)
        result['reference_kind']=plan.get('reference_kind','genuine')
        result['reference_qualification']=qualification
        result['groups']=calibrate(rows,plan['calibration'])
        io.require(any(g['covered'] for g in result['groups'].values()),'No reference group has enough pairs')
        io.require(sum(g['pairs'] for g in result['groups'].values() if g['covered'])>=
                   plan['calibration'].get('minimum_total_covered_pairs',0),
                   'Insufficient total covered genuine pairs')
        io.require(not Path(plan['capture']['candidate_observation']).exists(),'Calibration must precede the candidate observation')
        result['frozen_before_candidate_observation']=True
        result['additional_reference_audits']=extra_refs
        result['sealed_at_unix_ns']=time.time_ns()
    else:
        io.require(args.calibration is not None and audit['candidate']==plan['candidate'],'Planned candidate and calibration required')
        calibration_ref,calibration=numeric_document(args.calibration)
        io.require(calibration['mode']=='calibrate' and calibration['plan']==plan_ref,'Calibration plan differs')
        reference_ref,reference_audit,reference=load_audit(Path(calibration['audit']['path']))
        qualification=validate_reference(plan,reference_ref,reference_audit,reference)
        io.require(qualification==calibration.get('reference_qualification')and
            calibration.get('reference_kind','genuine')==plan.get('reference_kind','genuine'),
            'Frozen reference provenance changed')
        result['reference_kind']=plan.get('reference_kind','genuine')
        result['reference_qualification']=qualification
        io.require(calibration.get('additional_reference_audits',[])==
                   [entry['audit'] for entry in plan.get('additional_references',[])],
                   'Calibration additional references differ from plan')
        for entry,ref in zip(plan.get('additional_references',[]),calibration.get('additional_reference_audits',[])):
            current,extra_audit,extra_observation=load_audit(Path(ref['path']))
            io.require(current==ref,'Additional calibration audit changed')
            validate_reference(entry,current,extra_audit,extra_observation)
            same_capture(extra_observation,observation)
        io.require(audit['observation']['path']==plan['capture']['candidate_observation'] and
                   (observation['process_birth_filetime']-116444736000000000)*100>calibration['sealed_at_unix_ns'],
                   'Owned candidate process must start after the frozen calibration')
        same_capture(reference,observation)
        result['calibration']=calibration_ref
        for row in rows:
            row['classification']=classify(row,calibration['groups'])
            if plan.get('reference_kind')=='derived_model_only':
                row['classification']=row['classification'].replace('_genuine_reference_envelope','_reference_envelope')
        result['classifications']=dict(collections.Counter(r['classification'] for r in rows))
        lo,hi=plan['capture']['focus_labels']
        result['focus_classifications']=dict(collections.Counter(r['classification'] for r in rows if lo<=r['demo_label']<=hi))
        if plan['capture'].get('required_focus_pairs'):
            result['focus_gate']=focus_gate(rows,plan['capture'])
    io.require(io.pin(args.audit)==audit_ref and io.pin(args.plan)==plan_ref,'Seam inputs changed')
    args.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(report=io.pin(args.out),groups=result.get('groups'),classifications=result.get('classifications'),
                         focus=result.get('focus_classifications'),focus_gate=result.get('focus_gate'))))
    return 1 if result.get('focus_gate',{}).get('passed')is False else 0


if __name__=='__main__':raise SystemExit(main())
