"""Record genuine running knife draws with independently prescribed view sweeps."""
import collections
import math
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_pose_metrics_v1 import compact_pose
from .owned_fps_limit_2000943_v1 import apply,restore
from .readonly_weapon_identity_2000946_v1 import weapon_identity

RUNWAY=(-1947,-965,-400)
PHOENIX='agents/models/tm_phoenix/tm_phoenix.vmdl'
KNIFE='weapons/models/knife/knife_default_t/weapon_knife_default_t.vmdl'


def view_at(seconds,amplitude):
    io.require(0<=seconds<=3 and amplitude in (1.25,2.5,5.),'Bounded prescribed aim sweep required')
    # At64source ticks/second the maximum yaw rates are approximately
    #0.245,0.491and0.982degrees/tick. Recorded source angles are the evidence;
    # wall scheduling does not assert exact server-command timing.
    return 3+2*math.sin(2*math.pi*1.5*seconds),185+amplitude*math.sin(2*math.pi*2*seconds)


def run(observer,send,read,report,save):
    controls=[];windows=[]
    result=dict(schema='genuine-running-knife-aim-control.2000946.v1',fps_controls=controls,windows=windows,
        runway=RUNWAY,repeats_per_amplitude=3,yaw_amplitudes=[1.25,2.5,5.],yaw_frequency_hz=2,
        pitch_amplitude=2,pitch_frequency_hz=1.5,requested_command_period_seconds=1/64,
        settings_restored=False,conversion_qualified=False,model_changed=False)
    report['running_knife_control']=result;save()
    try:
        apply(send,read,120,controls);save();local=observer.local_player()
        initial=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
        result['source_model']=initial['pawn']['model_name'];save()
        io.require(result['source_model']==PHOENIX,'Explicit source Phoenix rig required')
        send('ent_fire weapon_hkp2000 kill','ent_fire weapon_usp_silencer kill','ent_fire weapon_glock kill',
             'ent_fire weapon_knife kill','ent_fire weapon_knife_t kill');read(.4)
        send('give weapon_knife_t');read(.4)
        for amplitude in (1.25,2.5,5.):
            for repeat in range(3):
                send('-forward','-duck','-sprint','-attack','-attack2');read(.5)
                send(f'setpos {RUNWAY[0]} {RUNWAY[1]} {RUNWAY[2]}','setang 3 185 0','slot1');read(.7)
                send('give weapon_glock');read(.4);send('slot2');read(.8)
                local=observer.local_player();start_pose=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
                identity=weapon_identity(observer,start_pose)
                io.require(identity['values']['m_iItemDefinitionIndex']==4 and
                    start_pose['weapon']['model_name']=='weapons/models/glock18/weapon_pist_glock18.vmdl'and
                    math.dist(start_pose['pawn']['scene_origin'][:2],RUNWAY[:2])<1,
                    'Actual Glock identity and runway placement required')
                send('+forward');read(.7)
                window=dict(repeat=repeat,amplitude=amplitude,phase='running_glock_to_knife_aim_sweep',
                    before_command_clock=observer.clock(),rows=[],commands=[],refusals={})
                windows.append(window);save();send('slot3')
                started=time.monotonic();deadline=started+2;next_command=started;cached=None;previous=None
                refusals=collections.Counter()
                try:
                    while time.monotonic()<deadline:
                        now=time.monotonic()
                        if now>=next_command:
                            elapsed=now-started;pitch,yaw=view_at(elapsed,amplitude)
                            send(f'setang {pitch:.6f} {yaw:.6f} 0')
                            window['commands'].append(dict(elapsed_wall=elapsed,pitch=pitch,yaw=yaw))
                            next_command=now+1/64
                        try:
                            if cached is None:cached=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
                            actor=observer.fast_actor(cached);row=compact_pose(actor,previous)
                            row.update(elapsed_wall=time.monotonic()-started,
                                client_tick_candidate=actor['raw_clock']['tick_candidate'],scene_origin=actor['pawn']['scene_origin'])
                            window['rows'].append(row);previous=actor
                        except(ValueError,OSError)as error:refusals[str(error)]+=1;cached=None
                        read(.006)
                finally:send('-forward')
                read(.2);window['refusals']=dict(refusals);window['after_clock']=observer.clock()
                knives=[r for r in window['rows']if r['weapon_model']==KNIFE]
                io.require(len(knives)>=20,'Insufficient current native knife observations')
                window['knife_observations']=len(knives)
                window['observed_displacement']=math.dist(knives[0]['scene_origin'],knives[-1]['scene_origin'])
                window['vertical_span']=max(r['scene_origin'][2]for r in knives)-min(r['scene_origin'][2]for r in knives)
                io.require(window['observed_displacement']>180 and window['vertical_span']<2,
                    'Unobstructed level forward-running aim control required');save()
    finally:
        send('-forward','-duck','-sprint');read(.2);restore(send,read,controls)
        result['settings_restored']=all(c['restored']for c in controls);save()
    return result
