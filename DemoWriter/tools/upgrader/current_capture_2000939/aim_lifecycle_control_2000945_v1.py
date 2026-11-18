"""Normal owned-server inputs for Aim context initialization boundaries.

Read-only identity/animation metadata brackets each settled phase. Body task
enums are scored later from SourceTV using exact entity generations; console
commands alone do not prove a reset. No frames, injection or engine calls.
"""
import math
import re
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .owned_frame_time_2000943_v1 import exchange
from .readonly_weapon_identity_2000945_v1 import weapon_identity


SETTINGS={'mp_respawn_on_death_ct':1,'mp_respawnwavetime_ct':0}
PHASES=(
    ('before_restart_awp',['give weapon_awp','slot1'],1.8,'awp'),
    ('before_restart_knife',['slot3'],1.2,'knife'),
    ('before_restart_knife_stripped',['ent_fire weapon_awp kill'],.5,'knife'),
    ('after_restart_default',['mp_restartgame 1'],4.,'spawn_default'),
    ('after_restart_knife',['slot3'],1.2,'knife'),
    ('before_death_awp',['give weapon_awp','slot1'],1.8,'awp'),
    ('before_death_awp_crouch',['+duck'],1.2,'awp'),
    ('before_death_awp_stand',['-duck'],1.2,'awp'),
    ('before_death_knife',['slot3'],1.2,'knife'),
    ('before_death_knife_stripped',['ent_fire weapon_awp kill'],.5,'knife'),
    ('after_respawn_default',['kill'],3.,'spawn_default'),
    ('after_respawn_knife',['slot3'],1.2,'knife'),
)


def cvar_value(text,name):
    values=re.findall(r'(?m)^\s*'+re.escape(name)+r'\s*=\s*(true|false|[-+]?(?:\d+\.?\d*|\.\d+))\s*$',text)
    io.require(len(values)==1,'One numeric/boolean lifecycle cvar readback required: '+name)
    value={'true':1.,'false':0.}.get(values[0])
    if value is None:value=float(values[0])
    io.require(math.isfinite(value),'Finite lifecycle cvar readback required')
    return value


def snapshot(observer):
    before_clock=observer.clock();local=observer.local_player()
    before=observer.bound_actor(local['pawn_index'],local['pawn_wire_handle'])
    identity=weapon_identity(observer,before);first=observer.animation_state(before)
    second=observer.animation_state(before)
    after=observer.bound_actor(local['pawn_index'],local['pawn_wire_handle']);local_after=observer.local_player()
    after_clock=observer.clock()
    io.require(before==after and local==local_after and first==second,'Lifecycle metadata/generation changed across paired reads')
    io.require(identity['weapon_full_handle']==before['active_weapon_full_handle'],'Lifecycle weapon identity differs')
    return dict(local=local,actor=before,weapon_identity=identity,animation=first,
                before_clock=before_clock,after_clock=after_clock,two_pass_equal=True,
                exact_demo_phase_qualified=False)


def run(observer,send,read,report,save):
    result=dict(schema='owned-aim-lifecycle-control.2000945.v1',settings=[],phases=[],refusals=[],
                settings_restored=False,pose_accuracy_qualified=False,conversion_qualified=False)
    report['aim_lifecycle_control']=result;save()
    try:
        for name,requested in SETTINGS.items():
            original=cvar_value(exchange(send,read,[name]),name)
            duty=dict(name=name,original=original,requested=requested,restored=False)
            result['settings'].append(duty);save()
            text=exchange(send,read,[name+' '+str(requested),name])
            io.require(cvar_value(text,name)==requested,'Lifecycle cvar setting differs: '+name)
        for name,commands,settle,role in PHASES:
            row=dict(name=name,commands=commands,settle_seconds=settle,expected_weapon_role=role,
                     before_command_clock=observer.clock())
            result['phases'].append(row);save()
            text=exchange(send,read,commands)
            io.require('Unknown command'not in text,'Unsupported lifecycle command')
            read(settle);deadline=time.monotonic()+8
            while True:
                try:
                    value=snapshot(observer)
                    if role=='awp':
                        io.require(value['weapon_identity']['values']['m_iItemDefinitionIndex']==9,'Lifecycle AWP is not yet held')
                    row['observation']=value;break
                except(ValueError,OSError)as error:
                    result['refusals'].append(dict(phase=name,error=str(error)));save()
                    io.require(time.monotonic()<deadline,'Lifecycle phase did not stabilize: '+name)
                    read(.1)
            save();print('aim lifecycle phase collected: '+name,flush=True)
    finally:
        for duty in reversed(result['settings']):
            text=exchange(send,read,[duty['name']+' '+format(duty['original'],'.12g'),duty['name']])
            duty['restored_value']=cvar_value(text,duty['name'])
            duty['restored']=duty['restored_value']==duty['original'];save()
            io.require(duty['restored'],'Lifecycle cvar restoration differs')
        result['settings_restored']=all(r['restored']for r in result['settings']);save()
    return result
