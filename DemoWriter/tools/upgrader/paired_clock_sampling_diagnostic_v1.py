"""Describe actual first-pose sampling intervals without changing seam gates.

Raw distance/angle metrics are preserved. No rate-normalized seam metric,
classification, fitted clock offset or bone-evaluation timestamp is produced.
"""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .native_label_seam_screen_v1 import same_capture

METRICS=('world_root_step','root_relative_max_bone_step','root_relative_max_angle_degrees',
         'root_relative_max_joint_step','root_relative_max_joint_angle_degrees')


def clock(row):
    value=row['graph_fields']['_observation_clock']
    io.require(value['schema']=='paired-observation-global-clock.2000946.v1'and
        value['native_graph_member']is False and value['bone_evaluation_timestamp_qualified']is False,
        'Explicit observer clock metadata required')
    before=value['before'];after=value['after']
    io.require(before==after and type(before['time_candidate'])in (int,float)and math.isfinite(before['time_candidate']),
               'Stable finite paired observation clock required')
    return before


def describe_pair(previous,row):
    boundary=row['label_boundary'];a=clock(previous);b=clock(row)
    io.require(boundary['previous_demo_label']==previous['demo_label']and boundary['demo_label']==row['demo_label'],
               'Exact first accepted label pair required')
    io.require(row['client_frame']==b['frame_candidate']and previous['client_frame']==a['frame_candidate'],
               'Compact row and paired native frame differ')
    native_delta=b['time_candidate']-a['time_candidate'];wall_delta=row['elapsed_wall_seconds']-previous['elapsed_wall_seconds']
    reasons=[]
    if b['pointer']!=a['pointer']:reasons.append('global_clock_pointer_changed')
    if native_delta<=0:reasons.append('nonpositive_global_time_delta')
    if wall_delta<=0:reasons.append('nonpositive_wall_time_delta')
    if b['frame_candidate']<=a['frame_candidate']:reasons.append('nonpositive_frame_delta')
    return dict(previous_demo_label=previous['demo_label'],demo_label=row['demo_label'],
        label_delta=row['demo_label']-previous['demo_label'],native_global_time_delta_seconds=native_delta,
        wall_time_delta_seconds=wall_delta,native_frame_delta=b['frame_candidate']-a['frame_candidate'],
        native_tick_delta=b['tick_candidate']-a['tick_candidate'],
        raw_metrics={key:boundary[key]for key in METRICS},maximum_bone=boundary['root_relative_max_bone'],
        clock_interval_usable=not reasons,clock_interval_refusals=reasons,
        native_clock_before=a,native_clock_after=b,
        bone_evaluation_time_qualified=False,normalized_seam_gate_produced=False)


def pairs(record,focus):
    result=[]
    for window_index,window in enumerate(record['running_windows']):
        first={}
        for row in window['rows']:
            label=row['demo_label']
            if label in first:continue
            first[label]=row
            boundary=row.get('label_boundary')
            if boundary is None or not focus[0]<=label<=focus[1]:continue
            previous=first.get(boundary['previous_demo_label'])
            io.require(previous is not None,'Previous first accepted pose is missing')
            result.append(dict(window=window_index,**describe_pair(previous,row)))
    io.require(result,'Clocked first-pose pairs required')
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);pr,plan=io.document(a.plan)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase diagnostic report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));runs=[];reference=None
    for tag in plan['capture']['order']:
        ref,record=document(io.SCRATCH/f'clock-diagnostic-{tag}-2000946-v2/result.json')
        audit_ref,audit=document(io.SCRATCH/f'clock-diagnostic-{tag}-2000946-v2.focus-audit.json')
        io.require(audit['observation']==ref and audit['source_clock_kind']=='native_global_tick_via_recorded_packet_tick'
            and audit['source_clock_added_offset']==0 and audit['rows']and
            all(row['source_active_weapon_matches']for row in audit['rows']),
            'Complete original-source held-weapon audit without fitted offset required')
        expected=plan['candidate']if tag.startswith('candidate')else plan['baseline']
        io.require(record['demo']==expected and record['reader']==plan['clock_reader']and
            record['adapter_sources'].count(plan['wrapper'])==1,
                   'Planned exact candidate/clock instrumentation required')
        io.require(record['state']=='observations_collected'and not record['failures']and record['process_exit_code']==0
            and all(record[k]for k in ('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed',
                'fps_limit_controls_restored','adapter_sources_unchanged')),'Closed successful clock diagnostic observation required')
        if reference is not None:same_capture(reference,record)
        else:reference=record
        io.require(all(window['timescale']==plan['capture']['run_timescale']and window['paused_end_clock_matches_console']
            for window in record['running_windows']),'Planned rate and stable console-calibrated endpoints required')
        data=pairs(record,plan['capture']['focus']);wanted=plan['capture']['diagnostic_pair']
        diagnostic=[row for row in data if [row['previous_demo_label'],row['demo_label']]==wanted]
        io.require(len(diagnostic)==1,'Predeclared diagnostic pair must be present exactly once')
        runs.append(dict(tag=tag,observation=ref,source_audit=audit_ref,source=audit['source'],
            exact_source_handle_observations=audit['accepted_frames'],candidate=expected,accepted_frames=sum(len(w['rows'])for w in record['running_windows']),
            pairs=data,diagnostic_pair=diagnostic[0],refusal_counts=[w['refusals']for w in record['running_windows']]))
    io.require(all(io.pin(row[key]['path'])==row[key]for row in runs for key in ('observation','source_audit'))and io.pin(a.plan)==pr,
               'Clock diagnostic inputs changed')
    baseline=next(row['diagnostic_pair']for row in runs if row['tag']=='baseline1');ratios=[]
    for row in runs:
        current=row['diagnostic_pair']
        ratios.append(dict(tag=row['tag'],relative_to='baseline1',
            native_elapsed_ratio=current['native_global_time_delta_seconds']/baseline['native_global_time_delta_seconds']
                if baseline['native_global_time_delta_seconds']>0 else None,
            wall_elapsed_ratio=current['wall_time_delta_seconds']/baseline['wall_time_delta_seconds'],
            raw_metric_ratios={key:current['raw_metrics'][key]/value if value>0 else None for key,value in baseline['raw_metrics'].items()}))
    result=dict(schema='paired-clock-sampling-diagnostic.2000946.v1',producer=io.pin(__file__),plan=pr,runs=runs,
        predeclared_pair_ratios=ratios,prior_failed_gate=plan['preserved_failed_gate'],
        raw_metrics_preserved=True,thresholds_changed=False,normalized_seam_gate_produced=False,
        source_clock_offset_fitted=False,bone_evaluation_time_qualified=False,
        scope='Observed global/wall/frame intervals between first accepted poses. Ratio comparisons are diagnostic;no pose interpolation,time normalization,new threshold,reference exclusion or seam pass is inferred.',
        frames_saved=0,conversion_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),diagnostic_pair_ratios=ratios)))


if __name__=='__main__':main()
