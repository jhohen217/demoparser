"""Read either explicit identical paired-observer clock annotation format."""
import math
from .current_capture_2000938 import destination_dockcase_v1 as io
METRICS=('world_root_step', 'root_relative_max_bone_step', 'root_relative_max_angle_degrees', 'root_relative_max_joint_step', 'root_relative_max_joint_angle_degrees')

def clock(row):
    value=row['graph_fields']['_observation_clock']
    io.require(value['schema'] in ('paired-observation-global-clock.2000946.v1','paired-observation-global-clock.2000947.v1')and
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
