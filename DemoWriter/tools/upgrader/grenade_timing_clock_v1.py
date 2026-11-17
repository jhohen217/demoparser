"""Source-driven shared grenade draw, charge, ready and throw timing."""
import math

from .build_viewmodel_draw_timing_v1 import sync_time
from .source_action_timing_v1 import select_action_clip,SingleEventClipClock,make_recipe
from .viewmodel_sync_catalog_v1 import layer_records
from .viewmodel_timing_sequence_v1 import DrawIdleClock


def grenade_profile(graph,clips):
    if layer_records(graph):raise ValueError('Grenade overlay tracks need explicit qualification')
    pairs=list(zip(graph['m_nodePaths'],graph['m_nodes']))
    def node(path,kind):
        rows=[n for p,n in pairs if p==path and n['_class']==kind]
        if len(rows)!=1:raise ValueError('One compiled grenade template node required: '+path)
        return rows[0]
    def transition(path,duration=None):
        n=node(path,'CNmTransitionNode::CDefinition')
        if (n['m_blendWeightEasing']!='Linear' or n['m_transitionOptions']['m_flags']!=0
            or n['m_nDurationOverrideNodeIdx']!=-1 or n['m_timeOffsetOverrideNodeIdx']!=-1
            or n['m_flTimeOffset']!=0 or duration is not None and n['m_flDuration']!=duration):
            raise ValueError('Unqualified grenade transition')
        return n
    pose_nodes=[n for p,n in pairs if p.startswith('actions/Attack/SM/ReadyToThrow/')
                and n['_class']=='CNmAnimationPoseNode::CDefinition']
    if len(pose_nodes)!=3:raise ValueError('Three installed static grenade ready poses required')
    poses=[]
    for n in pose_nodes:
        if n['m_nDataSlotIdx']<0 or n['m_nPoseTimeValueNodeIdx']!=-1 or n['m_flUserSpecifiedTime']!=0 or n['m_bUseFramesAsInput']:
            raise ValueError('Grenade ready pose time needs an explicit input')
        value=clips[graph['m_resources'][n['m_nDataSlotIdx']]]
        if value['m_skeleton']!=graph['m_skeleton'] or value['m_flDuration']<0 or value['m_nNumFrames']<1:
            raise ValueError('Grenade ready pose resource is invalid')
        poses.append(value)
    # AnimationPoseNode has evaluated duration zero, including when its source
    # resource contains many frames. All three nodes sample the fixed time0;
    # their blend uses the default sync track rather than advancing the clip.
    ready=dict(m_skeleton=graph['m_skeleton'],m_flDuration=0,m_nNumFrames=1,
        m_syncTrack=dict(m_nStartEventOffset=0,m_syncEvents=[dict(m_ID='',
            m_startTime=dict(m_flValue=0),m_duration=dict(m_flValue=1))]))
    comparisons=[n for p,n in pairs if p.startswith('actions/Attack/SM/Throw/SM/')
                 and n['_class']=='CNmFloatComparisonNode::CDefinition']
    if (len(comparisons)!=2 or any(n['m_comparison']!='LessThanEqual' for n in comparisons)
        or any(graph['m_controlParameterIDs'][n['m_nInputValueNodeIdx']]!='attack_throw_strength'
            or n['m_nComparandValueNodeIdx']!=-1 or n['m_flEpsilon']!=0 for n in comparisons)
        or comparisons[0]['m_flComparisonValue']!=comparisons[1]['m_flComparisonValue']):
        raise ValueError('Unqualified grenade strength selection')
    negations=[n for path,n in pairs if path.startswith('actions/Attack/SM/Throw/SM/')
               and n['_class']=='CNmNotNode::CDefinition']
    if (len(negations)!=2 or {n['m_nInputValueNodeIdx'] for n in negations}!=
        {n['m_nNodeIdx'] for n in comparisons}):
        raise ValueError('Grenade overhand selection is not the declared complement')
    selected={name:select_action_clip(graph,clips,path)[1] for name,path in (
        ('draw','actions/Deploying'),('idle','actions/Idle'),('charge','actions/Attack/SM/Charge'),
        ('underhand','actions/Attack/SM/Throw/SM/Underhand'),('overhand','actions/Attack/SM/Throw/SM/Overhand'))}
    for key in ('draw','charge','underhand','overhand'):sync_time(selected[key],0)
    for path in ('actions/Global Transitions/Attack','actions/Attack/SM/Global Transitions/Throw',
        'actions/Attack/SM/Throw/SM/Global Transitions/Overhand','actions/Attack/SM/Throw/SM/Global Transitions/Underhand'):
        transition(path,0)
    return dict(**selected,ready=ready,draw_state=node('actions/Deploying','CNmStateNode::CDefinition'),
        charge_state=node('actions/Attack/SM/Charge','CNmStateNode::CDefinition'),
        idle_transition=transition('actions/Global Transitions/Idle'),
        ready_transition=transition('actions/Attack/SM/Global Transitions/ReadyToThrow'),
        attack_state=node('actions/Attack','CNmStateNode::CDefinition')['m_nNodeIdx'],
        throw_state=node('actions/Attack/SM/Throw','CNmStateNode::CDefinition')['m_nNodeIdx'],
        strength_threshold=comparisons[0]['m_flComparisonValue'])


class GrenadeTimingClock:
    def __init__(self,bank,weapon,*,first_tick,interval,action_scale):
        self.root,self.graph,clips=bank.weapon(weapon);self.weapon=weapon
        self.profile=grenade_profile(self.graph,clips);self.interval,self.scale=interval,action_scale
        p=self.profile;self.clock=DrawIdleClock(self.root,self.graph,p['draw'],p['idle'],
            p['draw_state'],p['idle_transition'],weapon,first_held_tick=first_tick,
            interval=interval,action_scale=action_scale,static_target_sample=1 if p['idle']['m_flDuration']==0 else None)
        self.next_tick=first_tick;self.mode='draw';self.band=None;self.last=None

    def advance(self,tick,*,action=None,strength=None):
        if tick!=self.next_tick:raise ValueError('One consecutive grenade source update required')
        if type(strength) not in (int,float) or not math.isfinite(strength) or not 0<=strength<=1:
            raise ValueError('Source grenade throw strength required')
        p=self.profile
        if action=='grenade_charge':
            if self.mode=='throw':raise ValueError('Grenade charge interrupts an unfinished throw')
            self.clock=DrawIdleClock(self.root,self.graph,p['charge'],p['ready'],p['charge_state'],
                p['ready_transition'],self.weapon,first_held_tick=tick,interval=self.interval,
                action_scale=self.scale,static_target_sample=0);self.mode='charge'
        elif action=='grenade_throw':
            if self.mode!='charge':raise ValueError('Grenade throw lacks a source charge/ready phase')
            self.mode='throw';self.band=None
        elif action is not None:raise ValueError('Unknown source grenade intent')
        if self.mode=='throw':
            band='underhand' if strength<=p['strength_threshold'] else 'overhand'
            if band!=self.band:
                self.clock=SingleEventClipClock(p[band],first_tick=tick,interval=self.interval,
                    action_scale=self.scale,initial_time=0);self.band=band
            previous,current=self.clock.advance(tick)
            payload=make_recipe(self.root,self.graph,self.weapon,previous=previous,current=current,
                evaluated_states=[p['attack_state'],p['throw_state']],empty_overlay_tracks=True)
            row=dict(phase='throw',current_time=current,gameplay_state=202)
        else:
            payload=self.clock.advance(tick);current=self.clock.output_time
            complete=tick>=self.clock.completion
            if self.mode=='charge':
                row=dict(phase=dict(draw='charge',transition='charge_return',idle='ready')[self.clock.phase],
                    current_time=current,gameplay_state=201 if complete else 200)
            else:row=dict(phase=self.clock.phase,current_time=current,gameplay_state=50 if complete else 11)
        self.next_tick+=1;self.last=dict(tick=tick,payload=payload,**row);return dict(self.last)
