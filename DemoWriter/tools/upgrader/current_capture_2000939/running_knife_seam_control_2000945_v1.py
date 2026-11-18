"""Matched-agent setup through the built-in setmodel command and normal input.

Refuse before collecting a reference unless the requested Balkan rig is
actually observed through paired reads. The console IO SetModel input takes
a typed resource, unlike the built-in single-player setmodel filename command.
"""
import collections
import math
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_pose_metrics_v1 import compact_pose
from ..readonly_scene_metadata_v1 import number,pointer,resolve
from .readonly_pose_2000945_v1 import CHUNKS,projected_handle
from .readonly_weapon_identity_2000945_v1 import weapon_identity
from .owned_frame_time_2000943_v1 import exchange
from .owned_fps_limit_2000943_v1 import apply,restore

RUNWAY=(-1947,-965,-400)


def prepare_agent(observer,send,read,report,save,*,model_method='builtin'):
    io.require('recording_command_path'not in report,'Agent setup must precede recording')
    io.require(model_method in ('builtin','resource-literal'),'Explicit model setup method required')
    controls=[];windows=[]
    result=dict(schema='genuine-running-knife-draw-control.2000945.v1',fps_controls=controls,
        windows=windows,runway=RUNWAY,repeats=3,settings_restored=False,
        expected_context_history=['AK(category3/type15)','Glock(category2/type15)','Tknife(category1/type15)'],
        conversion_qualified=False)
    report['running_knife_control']=result;save()
    try:
        apply(send,read,120,controls);save()
        local=observer.local_player();actor=observer.bound_actor(local['pawn_index'],local['pawn_wire_handle'])
        result['observed_team']=number(observer,actor['pawn_entity']+observer.field('C_BaseEntity','m_iTeamNum'),'B');save()
        io.require(result['observed_team']==2,'Matched control requires an actual T pawn')
        expected_model='agents/models/tm_balkan/tm_balkan_variantg.vmdl'
        actor=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
        result['model_setup']=dict(before=actor['pawn']['model_name'],requested=expected_model)
        result['model_setup']['precache_reply']=exchange(send,read,[
            'ent_create prop_dynamic { "model" "'+expected_model+'" "targetname" "codex_seam_agent_precache" }'])
        read(1.)
        # The current built-in command adds models/ and .vmdl. Request the
        # installed agent by relative resource path, then verify its name.
        command=('setmodel ../agents/models/tm_balkan/tm_balkan_variantg'if model_method=='builtin'else
                 'ent_fire !player SetModel resource:"'+expected_model+'"')
        result['model_setup'].update(method=model_method,console_command=command)
        result['model_setup']['reply']=exchange(send,read,[command])
        refusals=collections.Counter();deadline=time.monotonic()+5;actor=None
        while time.monotonic()<deadline:
            read(.2)
            try:
                local=observer.local_player();actor=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
                if actor['pawn']['model_name']==expected_model:break
            except(ValueError,OSError)as error:refusals[str(error)]+=1
        result['model_setup']['refusals']=dict(refusals)
        io.require(actor is not None,'No paired pawn pose after requested agent model load')
        result['model_setup']['observed']=actor['pawn']['model_name'];save()
        io.require(actor['pawn']['model_name']==expected_model,'Matching Balkan agent model was not observed')
        result['prepared_before_recording']=True;save()
        return result
    finally:
        send('ent_fire codex_seam_agent_precache Kill');read(.2)
        restore(send,read,controls);result['settings_restored']=all(c['restored']for c in controls);save()


def prepare_agent_resource_literal(observer,send,read,report,save):
    return prepare_agent(observer,send,read,report,save,model_method='resource-literal')


def prepare_agent_from_map(observer,send,read,report,save):
    from .owned_nuke_agent_config_2000945_v1 import CONFIG
    local=observer.local_player();actor=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
    expected='agents/models/tm_balkan/tm_balkan_variantg.vmdl'
    result=dict(schema='genuine-running-knife-draw-control.2000945.v1',fps_controls=[],windows=[],
        runway=RUNWAY,repeats=3,settings_restored=True,conversion_qualified=False,
        observed_team=number(observer,actor['pawn_entity']+observer.field('C_BaseEntity','m_iTeamNum'),'B'),
        model_setup=dict(method='map-default',requested=expected,observed=actor['pawn']['model_name'],config=io.pin(CONFIG)))
    report['running_knife_control']=result;save()
    if actor['pawn']['model_name']!=expected:
        # Distinguish inventory-selected human agents from map-default bots.
        # This is a bounded diagnostic, not a substitute reference actor.
        result['bot_probe_reply']=exchange(send,read,['bot_add_t expert']);read(1.5)
        chunks=pointer(observer,observer.client+CHUNKS);chunk=pointer(observer,chunks)
        profile=observer.runtime_profile();probes=[];refusals=[]
        for index in range(1,65):
            record=chunk+112*index;entity=number(observer,record,'Q')
            if not entity or pointer(observer,entity)!=observer.client+profile['controller_vtable_rva']:
                continue
            if number(observer,entity+0x790,'B'):continue
            full=number(observer,record+16,'I')
            io.require(resolve(observer,chunks,full)==(entity,record),'Probe controller generation changed')
            pawn=number(observer,entity+0x6bc,'I')
            if not 0<pawn<0xfffffffe:continue
            try:
                bound=observer.actor_once(pawn&0x7fff,projected_handle(pawn))
                probes.append(dict(index=bound['index'],source_wire_handle=bound['source_wire_handle'],
                    health=bound['health'],model=bound['pawn']['model_name'],
                    bone_order_sha256=bound['pawn']['bone_order_sha256']))
            except(ValueError,OSError)as error:refusals.append(str(error))
        result.update(bot_model_probes=probes,bot_probe_refusals=refusals);save()
    io.require(result['observed_team']==2 and actor['pawn']['model_name']==expected,
               'Server map defaults did not select the requested Balkan agent')
    result['prepared_before_recording']=True;save()


def run(observer,send,read,report,save):
    result=report['running_knife_control'];controls=result['fps_controls'];windows=result['windows']
    io.require(result.get('prepared_before_recording')and not windows,'Fresh prepared Balkan control required')
    try:
        result['settings_restored']=False;apply(send,read,120,controls);save()
        local=observer.local_player();actor=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
        result['post_record_model']=actor['pawn']['model_name'];save()
        io.require(result['post_record_model']==result['model_setup']['requested'],
                   'Recording did not retain the prepared Balkan model')
        exchange(send,read,['ent_fire weapon_hkp2000 kill','ent_fire weapon_usp_silencer kill',
            'ent_fire weapon_glock kill','ent_fire weapon_knife kill','ent_fire weapon_knife_t kill'])
        read(.4);exchange(send,read,['give weapon_knife_t']);read(.4)
        for repeat in range(3):
            # Releases reach the server asynchronously too. Let the old run
            # stop before teleporting, rather than carrying its velocity into
            # the next starting position.
            exchange(send,read,['-forward','-duck','-sprint','-attack','-attack2']);read(.5)
            text=exchange(send,read,[f'setpos {RUNWAY[0]} {RUNWAY[1]} {RUNWAY[2]}',
                'setang 3 180 0','slot1'])
            io.require('Unknown command'not in text,'Supported runway/input commands required');read(.7)
            # Give reaches the server asynchronously; selecting in the same
            # client command batch can run before the pistol enters inventory.
            text=exchange(send,read,['give weapon_glock']);read(.4)
            exchange(send,read,['slot2']);read(.8)
            io.require('Unknown command'not in text,'Supported Glock supply required')
            local=observer.local_player();bound=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
            observed=weapon_identity(observer,bound)
            result.setdefault('pistol_setup',[]).append(dict(repeat=repeat,model=bound['weapon']['model_name'],
                identity=observed,scene_origin=bound['pawn']['scene_origin'],
                runway_xy_error=math.dist(bound['pawn']['scene_origin'][:2],RUNWAY[:2])));save()
            io.require(bound['weapon']['model_name']=='weapons/models/glock18/weapon_pist_glock18.vmdl',
                       'Expected Glock before running knife draw')
            io.require(math.dist(bound['pawn']['scene_origin'][:2],RUNWAY[:2])<1,'Runway placement was not observed')
            send('+forward');read(.7)
            window=dict(repeat=repeat,phase='running_glock_to_knife',
                before_command_clock=observer.clock(),rows=[],refusals={})
            windows.append(window);save();send('slot3');start=time.monotonic();deadline=start+2.
            cached=None;previous=None;refused=collections.Counter()
            try:
                while time.monotonic()<deadline:
                    try:
                        if cached is None:cached=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
                        actor=observer.fast_actor(cached)
                        row=compact_pose(actor,previous);row.update(elapsed_wall=time.monotonic()-start,
                            client_tick_candidate=actor['raw_clock']['tick_candidate'],scene_origin=actor['pawn']['scene_origin'])
                        window['rows'].append(row);previous=actor
                    except(ValueError,OSError)as error:refused[str(error)]+=1;cached=None
                    read(.015)
            finally:send('-forward')
            read(.2);window.update(refusals=dict(refused),after_clock=observer.clock())
            knives=[r for r in window['rows']if r['weapon_model']=='weapons/models/knife/knife_default_t/weapon_knife_default_t.vmdl']
            io.require(len(knives)>=20,'Insufficient genuine Tknife motion observations')
            window['native_knife_rows']=len(knives)
            window['observed_knife_displacement']=math.dist(knives[0]['scene_origin'],knives[-1]['scene_origin'])
            io.require(window['observed_knife_displacement']>180,'Knife running was obstructed')
            window['vertical_span']=max(r['scene_origin'][2]for r in knives)-min(r['scene_origin'][2]for r in knives)
            io.require(window['vertical_span']<2,'Level grounded knife control required');save()
    finally:
        send('-forward','-duck','-sprint','ent_fire codex_seam_agent_precache Kill');read(.2)
        restore(send,read,controls);result['settings_restored']=all(c['restored']for c in controls);save()
    return result
