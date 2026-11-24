"""Derive task-local Aim event flags from explicit source action and samplers.

The caller supplies the evaluated source action ID and relevant clip samples.
This module does not choose graph branches or guess an action from a filename.
The five action IDs come from the current Aim updater's action filter. Timed
deployment-state events remain bound to separately harvested exact templates.
"""
import math

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import compiled_name
from .clip_metadata_stream_v1 import validate_metadata
from .source_aim_values_v1 import f32

ACTION_BLEND_IDS=frozenset(('action_reload','action_reload_silent','action_deploy',
                           'action_silencer_attach','action_silencer_detach'))
EVENT_IDS=frozenset(('WPN_IK_ACTION_ENDING','WPN_DISABLE_HAND_IK'))


def event_window(event):
    io.require(event['_class']=='CNmIDEvent','Aim event must be an ID event')
    start=event['m_flStartTime']['m_flValue'];duration=event['m_flDuration']['m_flValue']
    io.require(type(start)in(int,float) and type(duration)in(int,float) and
               math.isfinite(start) and math.isfinite(duration) and 0<=start<1 and
               0<duration<=1 and 0<f32(start+duration)<=1,'Bound half-open Aim event window required')
    return f32(start),f32(start+duration)


class AimEventInputs:
    def __init__(self,clips,deploy_rules):
        io.require(type(clips)is dict and 0<len(clips)<=4096,'Bound exact clip catalog required')
        io.require(deploy_rules['schema']=='body-deploy-event-rules.v1' and
                   deploy_rules['clips'].keys()<=clips.keys(),'Bound deployment templates required')
        self.clips=clips;self.deploy=deploy_rules['clips'];self.windows={}
        for name,meta in clips.items():
            io.require(compiled_name(name)==name,'Exact compiled clip identity required')
            validate_metadata(meta)
            self.windows[name]=[(e['m_ID'],event_window(e))for e in meta['m_events']if e.get('m_ID')in EVENT_IDS]
        for rule in self.deploy.values():
            seconds=rule['disable_until_seconds']
            io.require(type(seconds)in(int,float)and math.isfinite(seconds)and 0<seconds<=60,
                       'Finite timed hand-disable deployment rule required')

    def derive(self,action_id,samples,*,active_deploy_clip=None):
        io.require(type(action_id)is str and len(action_id)<=128 and '\0'not in action_id,
                   'Explicit bounded source action ID required')
        io.require(type(samples)is list and 0<len(samples)<=64,'Bound exact evaluated sampler list required')
        if active_deploy_clip is not None:
            io.require(action_id == 'action_deploy' and type(active_deploy_clip) is str
                       and active_deploy_clip in self.deploy,
                       'Explicit active deployment clip must be bound to the graph')
        active_phases = set()
        active_events=[];disabling=False;ending=False
        for name,raw_time in samples:
            io.require(name in self.clips and type(raw_time)is int and 0<=raw_time<=65535,
                       'Bound known clip and normalized sampler time required')
            if name == active_deploy_clip:
                active_phases.add(raw_time)
            if raw_time==65535:continue
            phase=f32(raw_time/65535)
            if name in self.deploy:
                elapsed=f32(phase*self.clips[name]['m_flDuration'])
                disabling|=elapsed<=self.deploy[name]['disable_until_seconds']
            for event,(start,end)in self.windows[name]:
                if not start<=phase<end:continue
                active_events.append(dict(clip=name,event=event,phase=phase))
                disabling|=event=='WPN_DISABLE_HAND_IK'
                if active_deploy_clip is None or name == active_deploy_clip:
                    ending |= event == 'WPN_IK_ACTION_ENDING'
        if active_deploy_clip is not None:
            io.require(len(active_phases) == 1, 'One evaluated phase for the active deployment clip required')
        completed = active_phases == {65535}
        return dict(hand_enabled=not disabling,action_active=action_id in ACTION_BLEND_IDS and not ending and not completed,
                    action_ending=ending,active_events=active_events)
