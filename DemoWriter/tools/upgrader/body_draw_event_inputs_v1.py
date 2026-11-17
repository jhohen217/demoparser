"""Harvest deployment templates and derive their task-local Aim event inputs.

Templates are selected by exact compiled clip names, not weapon-by-weapon
overrides. This does not evaluate graph transitions. Marker-free draws need
an explicit source action/completion signal; non-deploy actions are separate.
"""
import math

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import compiled_name
from .clip_metadata_stream_v1 import validate_metadata
from .source_aim_values_v1 import f32


def harvest_deploy_rules(graphs):
    rules={};states=[]
    for graph,g in graphs.items():
        io.require(compiled_name(graph)==graph and graph.endswith('.vnmgraph_c'),'Exact graph identity required')
        nodes=g['m_nodes'];paths=g['m_nodePaths']
        io.require(len(nodes)==len(paths),'Graph node paths differ from definitions')
        for path,node in zip(paths,nodes):
            timed=[e for e in node.get('m_timedElapsedEvents',[])if e['m_ID']=='WPN_DISABLE_HAND_IK']
            if not timed:continue
            io.require(node['_class']=='CNmStateNode::CDefinition'and len(timed)==1
                       and timed[0]['m_comparisionOperator']=='LessThanEqual'
                       and node['m_bUseActualElapsedTimeInStateForTimedEvents']is False,
                       'Unknown timed deployment event template')
            seconds=timed[0]['m_flTimeValueSeconds']
            io.require(type(seconds)in(int,float)and math.isfinite(seconds)and 0<seconds<=60,
                       'Finite timed deployment event required')
            selected=[]
            for child_path,clip in zip(paths,nodes):
                if not(child_path.startswith(path+'/')and clip['_class']=='CNmClipNode::CDefinition'
                       and clip['m_nDataSlotIdx']>=0):continue
                io.require(clip['m_flSpeedMultiplier']==1 and clip['m_bAllowLooping']is False
                           and clip['m_nPlayInReverseValueNodeIdx']==-1,
                           'Deploy clip timing needs a separately resolved template')
                slot=clip['m_nDataSlotIdx'];io.require(slot<len(g['m_resources']),'Deploy data slot outside graph')
                name=compiled_name(g['m_resources'][slot])
                io.require(name.endswith('.vnmclip_c'),'Deploy sampler must reference a clip')
                io.require(name not in rules or rules[name]['disable_until_seconds']==seconds,
                           'Clip has conflicting deployment timing rules')
                rule=rules.setdefault(name,dict(disable_until_seconds=seconds,bindings=[]))
                rule['bindings'].append(dict(graph=graph,state=path,clip_node=clip['m_nNodeIdx']))
                selected.append(name)
            io.require(selected,'Timed deployment state has no resolved clip template')
            states.append(dict(graph=graph,state=path,clips=sorted(set(selected))))
    io.require(rules,'No timed deployment templates found')
    return dict(schema='body-deploy-event-rules.v1',clips=rules,states=states)


class DrawEventInputs:
    def __init__(self,clips,rules):
        io.require(rules['schema']=='body-deploy-event-rules.v1','Bound deployment templates required')
        self.clips=clips;self.rules=rules['clips'];self.windows={}
        io.require(self.rules.keys()<=clips.keys(),'Deployment clip metadata is absent')
        self.marker_free=[]
        for name in self.rules:
            meta=validate_metadata(clips[name])
            events=[e for e in meta['m_events']if e.get('m_ID')=='WPN_IK_ACTION_ENDING']
            io.require(len(events)<=1,'Deployment has multiple unqualified action-ending windows')
            if not events:self.marker_free.append(name);continue
            event=events[0]
            start=event['m_flStartTime']['m_flValue'];duration=event['m_flDuration']['m_flValue']
            io.require(event['_class']=='CNmIDEvent'and type(start)in(int,float)
                       and type(duration)in(int,float)and math.isfinite(start)and math.isfinite(duration)
                       and 0<=start<1 and 0<duration<=1 and 0<f32(start+duration)<=1,
                       'Bound half-open deployment action-ending window required')
            self.windows[name]=(f32(start),f32(start+duration))

    def derive(self,samples,*,source_action_active=None):
        io.require(type(samples)is list and 0<len(samples)<=64,'Bounded exact sampler list required')
        io.require(source_action_active is None or type(source_action_active)is bool,
                   'Explicit source action signal must be boolean')
        disabling=False;active=False;ending=False;selected=[];unresolved=[]
        for name,raw_time in samples:
            io.require(compiled_name(name)==name and name in self.clips and type(raw_time)is int
                       and 0<=raw_time<=65535,'Exact clip identity and normalized sampler time required')
            meta=self.clips[name]
            # A completed non-looping sample can linger while a new draw blends
            # in. Its ending event's half-open interval has already ended.
            if raw_time==65535:continue
            if name not in self.rules:
                io.require(not any(e.get('m_ID')=='WPN_IK_ACTION_ENDING'for e in meta['m_events']),
                           'Active non-deploy action requires its own input template')
                continue
            phase=f32(raw_time/65535)
            elapsed=f32(phase*meta['m_flDuration'])
            disabling|=elapsed<=self.rules[name]['disable_until_seconds']
            selected.append(dict(clip=name,phase=phase,elapsed_seconds=elapsed))
            if name not in self.windows:unresolved.append(name);continue
            start,end=self.windows[name]
            ending|=start<=phase<end
            active|=phase<start
        io.require(not unresolved or source_action_active is not None,
                   'Marker-free deployment requires an explicit source action/completion signal')
        if source_action_active is not None:active=source_action_active
        return dict(hand_enabled=not disabling,action_active=active,action_ending=ending,
                    selected_draws=selected,source_completion_clips=unresolved)
