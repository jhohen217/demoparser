"""Run a bounded declarative weapon-control schedule on an owned local server.

Commands use the normal console. Requested wall times never claim exact tick
replay: the untouched SourceTV recording is the authoritative action timeline.
Live numeric traces check identity and movement without retaining pose dumps.
"""
import collections
import math
import re
import time
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from .owned_fps_limit_2000943_v1 import apply,restore
from .readonly_weapon_identity_2000946_v1 import weapon_identity
from .readonly_control_trace_2000946_v1 import snapshot

RELEASE=('-forward','-back','-left','-right','-duck','-sprint','-attack','-attack2','-reload','-turnleft','-turnright')
COMMANDS=set(RELEASE)|{x.replace('-','+',1)for x in RELEASE}|{'slot1','slot2','slot3'}
MODELS={2:'agents/models/tm_phoenix/tm_phoenix.vmdl',3:'agents/models/ctm_sas/ctm_sas.vmdl'}


def valid_command(command):
    if command in COMMANDS:return True
    match=re.fullmatch(r'yaw (-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)) 1 1',command)
    return bool(match)and math.isfinite(float(match[1]))and abs(float(match[1]))<=128


def validate(plan):
    io.require(plan.get('view_input')=='ordinary_relative_yaw_axis', 'Ordinary relative yaw-axis input policy required')
    io.require(plan['schema']=='planned-genuine-weapon-control.2000946.v1'and plan['team']in MODELS,
               'Explicit current owned-server control plan required')
    io.require(plan['agent_model']==MODELS[plan['team']],'Unmodified team default agent required')
    io.require(re.fullmatch(r'[a-z][a-z0-9_]{0,31}',plan['weapon'])is not None,'One console weapon suffix required')
    io.require(type(plan['expected_primary_item'])is int and 0<plan['expected_primary_item']<65536,
               'Explicit primary identity required')
    io.require(type(plan['repeats'])is int and 3<=plan['repeats']<=8,'Three to eight prescribed repeats required')
    io.require(1<=len(plan['cases'])<=6 and len({c['name']for c in plan['cases']})==len(plan['cases']),
               'Distinct bounded case names required')
    for case in plan['cases']:
        io.require(re.fullmatch(r'[a-z][a-z0-9_]{0,63}',case['name'])is not None,'Named control case required')
        position=case['position'];view=case['view']
        io.require(len(position)==3 and all(type(v)in(int,float)and math.isfinite(v)and abs(v)<=8192 for v in position),
                   'Bounded owned map position required')
        io.require(view['yaw_amplitude']==view['pitch_amplitude']==0, 'No timed absolute view sweep permitted')
        io.require(set(view)=={'pitch','yaw','yaw_amplitude','pitch_amplitude','frequency_hz'},'Explicit view policy required')
        io.require(all(type(v)in(int,float)and math.isfinite(v)for v in view.values())and
            abs(view['pitch'])<=60 and abs(view['yaw'])<=360 and 0<=view['yaw_amplitude']<=15 and
            0<=view['pitch_amplitude']<=5 and .1<=view['frequency_hz']<=4,'Bounded prescribed view sweep required')
        io.require(.5<=case['settle_seconds']<=3 and .5<=case['duration_seconds']<=3,
                   'Bounded setup and observation durations required')
        for phase,duration in (('warmup',3.),('actions',case['duration_seconds'])):
            steps=case[phase]
            io.require(1<=len(steps)<=32 and steps[0]['at_seconds']==0,'Explicit initial step required')
            times=[s['at_seconds']for s in steps]
            io.require(times==sorted(set(times))and all(type(t)in(int,float)and math.isfinite(t)and 0<=t<duration for t in times),
                       'Strict bounded command times required')
            for step in steps:
                io.require(set(step)=={'at_seconds','commands'}and 1<=len(step['commands'])<=8 and
                    all(valid_command(c)for c in step['commands']),'Only ordinary movement/slot/attack commands allowed')
        io.require(case['warmup_seconds']>.0 and case['warmup_seconds']<=3 and
            case['warmup'][-1]['at_seconds']<case['warmup_seconds'],'Complete bounded warmup required')
    return plan


def view_at(view,seconds):
    phase=2*math.pi*view['frequency_hz']*seconds
    return view['pitch']+view['pitch_amplitude']*math.sin(phase),view['yaw']+view['yaw_amplitude']*math.sin(phase)


def scheduled_view(spec,phase_elapsed,elapsed_before_phase):
    io.require(phase_elapsed>=0 and elapsed_before_phase>=0,'Nonnegative view phase times required')
    return view_at(spec,phase_elapsed+elapsed_before_phase)


def run(observer,send,read,report,save,plan,plan_ref):
    validate(plan);io.require(io.pin(plan_ref['path'])==plan_ref,'Control plan changed')
    controls=[];windows=[]
    result=dict(schema='planned-genuine-weapon-control-result.2000946.v1',plan=plan_ref,producer=io.pin(__file__),
        trace_source=io.pin(Path(__file__).with_name('readonly_control_trace_2000946_v1.py')),
        fps_controls=controls,windows=windows,settings_restored=False,model_changed=False,
        view_clock='initial_placement_only_then_relative_yaw_axis',
        exact_command_ticks_qualified=False,frames_saved=0,conversion_qualified=False)
    report['planned_weapon_control']=result;save()
    try:
        apply(send,read,120,controls);save()
        for case in plan['cases']:
            for repeat in range(plan['repeats']):
                send(*RELEASE);read(.15)
                send('slot1');read(.3)
                pitch,yaw=view_at(case['view'],0)
                send('setpos '+' '.join(format(v,'.6f')for v in case['position']),f'setang {pitch:.6f} {yaw:.6f} 0')
                read(case['settle_seconds']);local=observer.local_player()
                initial=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
                identity=weapon_identity(observer,initial)
                io.require(initial['pawn']['model_name']==plan['agent_model']and
                    identity['values']['m_iItemDefinitionIndex']==plan['expected_primary_item']and
                    math.dist(initial['pawn']['scene_origin'][:2],case['position'][:2])<1,
                    'Actual unmodified agent,primary identity and placement required')
                window=dict(case=case['name'],repeat=repeat,initial_identity=identity,initial_clock=observer.clock(),
                    commands=[],rows=[],refusals={})
                windows.append(window);save()
                refusals=collections.Counter();previous_tick=None
                try:
                    view_offset=0.
                    for phase,duration in (('warmup',case['warmup_seconds']),('actions',case['duration_seconds'])):
                        steps=case[phase];at=0;started=time.monotonic();next_view=started
                        while time.monotonic()-started<duration:
                            now=time.monotonic();elapsed=now-started
                            while at<len(steps)and steps[at]['at_seconds']<=elapsed:
                                step=steps[at];send(*step['commands'])
                                window['commands'].append(dict(phase=phase,requested_seconds=step['at_seconds'],
                                    sent_elapsed_wall=time.monotonic()-started,commands=step['commands'],
                                    clock_before_or_after_is_not_command_execution=True,observed_clock=observer.clock()))
                                at+=1
                            # Leave view evolution to ordinary turn inputs/user commands.
                            try:
                                actor=snapshot(observer,local);tick=actor['raw_clock']['tick_candidate']
                                if tick!=previous_tick:
                                    window['rows'].append(dict(phase=phase,elapsed_wall=time.monotonic()-started,
                                        client_tick_candidate=tick,active_wire_handle=actor['active_weapon_wire_handle'],
                                        agent_model=actor['pawn']['model_name'],weapon_model=actor['weapon']['model_name'],
                                        scene_origin=actor['pawn']['scene_origin']))
                                    previous_tick=tick
                            except(ValueError,OSError)as error:refusals[str(error)]+=1
                            read(.002)
                        io.require(at==len(steps),'All prescribed commands must be sent')
                        view_offset+=duration
                finally:send(*RELEASE,'yaw 0 1 1')
                window['refusals']=dict(refusals);window['after_clock']=observer.clock()
                observed=[r for r in window['rows']if r['phase']=='actions']
                io.require(len(observed)>=20 and all(r['agent_model']==plan['agent_model']for r in observed),
                           'Sufficient unchanged-agent numeric observations required')
                window['weapon_models']=dict(collections.Counter(r['weapon_model']for r in observed))
                window['observed_displacement']=math.dist(observed[0]['scene_origin'],observed[-1]['scene_origin'])
                save()
    finally:
        send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls)
        result['settings_restored']=all(c['restored']for c in controls)
        result['plan_unchanged']=io.pin(plan_ref['path'])==plan_ref
        result['producer_unchanged']=io.pin(__file__)==result['producer']
        result['trace_source_unchanged']=io.pin(result['trace_source']['path'])==result['trace_source'];save()
    io.require(result['plan_unchanged']and result['producer_unchanged']and result['trace_source_unchanged'],'Prescribed control inputs changed')
    return result
