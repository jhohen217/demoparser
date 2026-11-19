"""Derive source ground context at a packet or actual source-bound body time.

The context contains no measured bones. Missing history, packet gaps and
health/life changes remain unqualified instead of becoming settled ground.
This adds an input description; it never changes a seam classification.
"""
import bisect
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_source_ground_history_v1 import transitions
from .audit_component_state_epochs_v4 import declared_interval
from .demo_file_io_v1 import pin_demo
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry
from .build_landing_source_context_profile_v1 import NAMES


class GroundIntents:
    def __init__(self,points,lookback_server_ticks):
        io.require(type(lookback_server_ticks)is int and 0<lookback_server_ticks<=256 and points,
                   'Positive bounded source context history required')
        io.require(all(len(p)==6 and all(type(v)is int for v in p)for p in points)and
            all(a[0]<b[0]and a[1]<b[1]for a,b in zip(points,points[1:])),
            'Complete ordered original packet/server-clock points required')
        self.points=points;self.ticks=[p[1]for p in points];self.labels={p[0]:p[1]for p in points}
        self.lookback=lookback_server_ticks
        self.landings=[e for e in transitions(points)if e['kind']=='observed_landing']
        self.landing_ticks=[e['server_tick']for e in self.landings]

    def at_server_tick(self,tick):
        io.require(type(tick)in(int,float)and math.isfinite(tick),'Finite actual source server time required')
        index=bisect.bisect_right(self.ticks,tick)-1
        result=dict(source_server_tick=tick,context='unqualified_history',landing=None,
            landing_age_server_ticks=None,measured_bones_used=False,source_clock_added_offset=0)
        if index<0 or tick>self.ticks[-1]+1:
            return dict(result,reason='outside_retained_source_time')
        point=self.points[index];result['source_packet_label']=point[0]
        if point[4]<=0 or point[5]!=0:return dict(result,context='nonliving',reason='source_health_or_life')
        if tick>point[1]+1:return dict(result,reason='source_publication_gap')
        if not point[2]&1:return dict(result,context='airborne',reason='actual_source_flags')
        begin=bisect.bisect_left(self.ticks,tick-self.lookback)
        if tick-self.ticks[0]<self.lookback:return dict(result,reason='opening_history_not_observed')
        for old,new in zip(self.points[max(0,begin-1):index],self.points[max(0,begin-1)+1:index+1]):
            if new[1]-old[1]!=1:return dict(result,reason='recent_source_publication_gap')
            if old[4]!=new[4]or old[5]!=new[5]:return dict(result,reason='recent_health_or_life_change')
        landing_index=bisect.bisect_right(self.landing_ticks,tick)-1
        if landing_index>=0:
            landing=self.landings[landing_index];age=tick-landing['server_tick']
            if age<=self.lookback:
                return dict(result,context='landing_recovery',landing=landing,
                            landing_age_server_ticks=age,reason='source_observed_landing_in_asset_duration_bound')
        return dict(result,context='settled_grounded',reason='complete_source_history_without_recent_landing')

    def at_packet(self,label):
        io.require(label in self.labels,'Actual retained source packet required')
        return self.at_server_tick(self.labels[label])

    def at_body_sample(self,sample,interval):
        io.require(interval==1/64 and sample['classification']in('native_two_snapshot_blend','exact_history_endpoint'),
                   'Actual already source-bound supported body sampler required')
        return self.at_server_tick(sample['effective_time']/interval)


def load(history_path,profile_path):
    hr,history=io.document(history_path);pr,profile=io.document(profile_path)
    io.require(history['schema']=='original-source-ground-history.v1'and
        history['producer']==io.pin(Path(__file__).with_name('audit_source_ground_history_v1.py'))and
        history['all_requested_packets_present']and not history['native_pose_inputs_used']and
        history['source_clock_added_offset']==0 and history['events']==transitions(history['points']),
        'Exact complete original source ground-history proof required')
    io.require(profile['schema']=='source-landing-context-profile.v1'and not profile['pose_outcomes_used']and
        profile['producer']==io.pin(Path(__file__).with_name('build_landing_source_context_profile_v1.py'))and
        profile['metadata_reader']==io.pin(Path(__file__).with_name('clip_metadata_stream_v1.py'))and
        io.pin(profile['exporter']['path'])==profile['exporter']and
        [clip['name']for clip in profile['clips']]==NAMES and
        all(clip['metadata']['m_bIsAdditive']for clip in profile['clips'])and
        profile['maximum_duration_seconds']==max(clip['metadata']['m_flDuration']for clip in profile['clips'])and
        not profile['seam_thresholds_changed']and profile['publication_margin_ticks']==1 and
        profile['lookback_server_ticks']==profile['clip_duration_ceiling_ticks']+1 and
        profile['clip_duration_ceiling_ticks']==math.ceil(profile['maximum_duration_seconds']/profile['declared_server_interval']),
        'Current asset-derived context bound required')
    vpk=Path(profile['vpk']['path']);io.require(io.pin(vpk)==profile['vpk'],'Current landing assets changed')
    entries,start=vpk_entries(vpk.read_bytes())
    for clip in profile['clips']:
        _,proof=read_vpk_entry(vpk,start,entries[clip['name']])
        io.require(proof==clip['source'],'Current landing clip bytes changed')
    source=history['source'];io.require(pin_demo(source['path'])==source,'Original source DEM changed')
    interval,evidence=declared_interval(Path(source['path']).read_bytes())
    io.require(interval==profile['declared_server_interval'],'Source context requires the actual declared server interval')
    return GroundIntents(history['points'],profile['lookback_server_ticks']),dict(
        source_history=hr,landing_profile=pr,original_source=source,declared_interval=interval,
        interval_sources=evidence,source_pose_inputs_used=False,source_clock_added_offset=0)
