"""Replace only motion grouping with verified source-scene sample motion.

All historical metrics, eligibility exclusions, identity/stance/action checks,
Aim/ground clocks and numeric constants remain. A distinct group tag prevents
accidental reuse of a resident-packet calibration. This is not pose accuracy.
"""
import bisect

from .current_capture_2000938 import destination_dockcase_v1 as io
from .source_scene_origin_v1 import motion
from .component_source_direction_metrics_2000947_v1 import direction

TAG='motion_clock:original_source_scene_samples.v1'


def recondition(rows,audit,origins,eligibility):
    if origins.get('schema')=='source-sampled-planar-scene-origin-audit.v1':
        io.require(origins['source_planar_motion_qualified'],'Exact applied XY proof required for planar motion grouping')
    if origins.get('schema')=='source-sampled-setter-compatible-motion-audit.v1':
        io.require(origins['source_motion_conditioning_qualified'],'Source/cache exact and physical XY native-floor compatibility required')
    io.require(origins['source_origin_channel_qualified']and origins['all_rows_retained']
        and not origins['native_positions_used_as_input']and origins['observation']==audit['observation']
        and origins['source']==audit['source']and origins['candidate']==audit['candidate'],
        'All-frame verified original-source origin evidence required')
    phases=audit['source_phase_rows'];source=origins['rows']
    io.require(len(phases)==len(source),'Complete paired source origin/angle phases required')
    first={}
    for a,b in zip(phases,source,strict=True):
        io.require((a['label'],a['client_frame'],a['observed_time'])==(b['label'],b['client_frame'],b['observed_time']),
                   'Exact original native observation sample required')
        first.setdefault(a['label'],(a,b))
    interval=audit['epoch_proof']['declared_server_interval'];result=[]
    def kinematics(lo,hi):
        a,sa=first[lo];b,sb=first[hi];return motion(a,b,sa,sb,interval)
    for original in rows:
        row=dict(original);lo,hi=row['previous_demo_label'],row['demo_label']
        row['resident_motion_group']=row['group'];row['motion_clock']=TAG
        current=kinematics(lo,hi);row['source_sampled_motion']=current
        if row['group']is not None:
            io.require(lo-1 in first,'Every eligible source pair needs its preceding direction interval')
            previous=kinematics(lo-1,lo);before=direction(dict(source_kinematics=previous));after=direction(dict(source_kinematics=current))
            io.require(current['elapsed_nominal_ticks']==row['observer_time']['elapsed_nominal_ticks'],
                       'Source motion and unchanged native metrics must share the observed time span')
            parts=row['group'].split('|');io.require(len(parts)>=8 and parts[4].isdigit()and TAG not in parts,'Historical group shape required')
            matching=[i for i,p in enumerate(parts)if p.startswith('direction:')];io.require(len(matching)==1,'One historical movement-sector descriptor required')
            index,=matching;parts[4]=str(bisect.bisect_left(eligibility['root_step_bins'],current['planar_step_per_server_tick']))
            row.update(resident_motion_direction_transition=row['movement_direction_transition'],movement_direction_transition=before!=after,
                sampled_direction_sector=after,sampled_previous_direction_sector=before)
            parts[index]='direction:'+after;parts.insert(index,TAG);row['group']='|'.join(parts)
        io.require(row['metrics']==original['metrics']and row['exclusion']==original['exclusion']
            and row['source_motion']==original['source_motion']and row['source_kinematics']==original['source_kinematics'],
            'Source packet facts, all native metrics and every historical eligibility exclusion must remain unchanged')
        result.append(row)
    io.require(len(result)==len(rows),'Every original boundary row required')
    return result
