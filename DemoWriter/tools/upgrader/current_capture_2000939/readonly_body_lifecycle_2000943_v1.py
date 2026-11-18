"""Exact-build paired graph/cache metadata through living and dead intervals.

No active weapon, living pose, graph lookup or native function is required.
Source identity and loaded layout witnesses remain mandatory on every read.
"""
import collections
import re
from pathlib import Path
import struct
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,read,resolve
from .readonly_pose_2000943_v1 import CHUNKS,projected_handle
from .readonly_scene_owner_2000943_v1 import object_rtti
from .readonly_animtask_context_2000943_v1 import PROFILE as CONTEXT,PROFILE_SHA as CONTEXT_SHA
from .readonly_task_pose_cache_2000943_v1 import PROFILE as CACHE,PROFILE_SHA as CACHE_SHA


def profiles(observer):
    if hasattr(observer,'_body_lifecycle_profiles'):return observer._body_lifecycle_profiles
    refs=[];values=[]
    for path,digest in ((CONTEXT,CONTEXT_SHA),(CACHE,CACHE_SHA)):
        ref,p=io.document(path)
        io.require(ref['sha256']==digest and observer.modules['client.dll']['sha256']==p['client']['sha256'],
                   'Exact loaded lifecycle profile required')
        for w in p['witnesses']:
            code=bytes.fromhex(w['bytes'])
            io.require(read(observer,observer.client+int(w['rva'],16),len(code))==code,
                       'Loaded lifecycle instruction witness differs: '+w['name'])
        refs.append(ref);values.append(p)
    observer._body_lifecycle_profiles=(refs,*values)
    return observer._body_lifecycle_profiles


def snapshot(observer,index,wire,*,read_factory=False):
    refs,p,c=profiles(observer)
    def take():
        presence=observer.source_generation_presence(index,wire)
        if not presence['source_generation_present']:return presence
        full=presence['current_native_full_handle'];chunks=pointer(observer,observer.client+CHUNKS)
        entity,_=resolve(observer,chunks,full);rtti=object_rtti(observer,entity)
        io.require(projected_handle(full)==wire and rtti['type_name']=='.?AVC_CSPlayerPawn@@',
                   'Exact source CCSPlayerPawn generation required')
        value=dict(**presence,entity=entity,rtti=rtti,
            health=number(observer,entity+observer.field('C_BaseEntity','m_iHealth'),'i'),
            life_state=number(observer,entity+observer.field('C_BaseEntity','m_lifeState'),'B'))
        body=number(observer,entity+observer.field('C_BaseEntity','m_CBodyComponent'),'Q')
        value['body_component']=body
        if not body:return value
        io.require(body>=0x10000 and body%8==0,'Aligned lifecycle body component required')
        controller=body+p['controller_in_body_component'];context=controller+p['context_in_controller']
        version=number(observer,controller+observer.field('CBaseAnimGraphController','m_nSerializePoseRecipeVersionAG2'),'i')
        dynamic=read(observer,controller+observer.field('CBaseAnimGraphController','m_SerializePoseRecipeAG2Dynamic'),24)
        count,pad,data,capacity=struct.unpack('<IIQQ',dynamic)
        io.require(pad==0 and count<=512 and count<=capacity<=4096,'Bounded lifecycle task vector required')
        instance=number(observer,controller+p['graph_instance_value_in_controller'],'Q')
        value.update(controller=controller,recipe_version=version,dynamic_header_hex=dynamic.hex(),
            dynamic_bytes=count,dynamic_payload_hex=read(observer,data,count).hex()if count else '',
            graph_instance=instance,context_root=number(observer,context,'Q'),
            context_validity_count=number(observer,context+p['validity_count_in_context'],'i'))
        if read_factory:
            from .readonly_task_factory_2000943_v1 import task_factory
            value['task_factory']=task_factory(observer,context)
        if not instance:return value
        io.require(instance>=0x10000 and instance%8==0,'Aligned lifecycle graph instance required')
        system=number(observer,instance+c['task_system_in_graph_instance'],'Q');value['task_system']=system
        if not system:return value
        io.require(system>=0x10000 and system%8==0,'Aligned lifecycle task system required')
        pool=system+c['pose_pool_in_task_system'];bound=number(observer,system+c['frame_pool_pointer_in_task_system'],'Q')
        io.require(bound==pool,'Lifecycle graph/task pool binding differs')
        def vector(at,limit):
            count,flags=struct.unpack('<iI',read(observer,at,8));capacity=flags&0x7fffffff
            io.require(0<=count<=capacity<=limit,'Bounded lifecycle inline vector required')
            data=at+8 if capacity<=c['inline_capacity']else pointer(observer,at+8)
            return dict(count=count,capacity=capacity,data=data)
        cache=vector(pool+c['cache_vector_in_pool'],128);groups=[]
        for i in range(cache['count']):
            group=cache['data']+i*c['cache_group_stride'];status=read(observer,group+c['cache_id_in_group'],4)
            entry=dict(slot=i,address=group,cache_id=status[0],status_hex=status.hex())
            if status[0]<64:
                poses=vector(group,64);entry['poses']=poses;entry['skeletons']=[]
                for j in range(poses['count']):
                    pose=poses['data']+j*c['pose_stride']
                    entry['skeletons'].append(dict(pose=pose,skeleton_data=number(observer,pose,'Q'),
                        state=number(observer,pose+c['pose_state'],'I'),local_header_hex=read(observer,pose+c['pose_local_header'],24).hex()))
            groups.append(entry)
        value.update(pose_pool=pool,cache_vector=cache,cache_groups=groups)
        return value
    before=observer.clock();first=take();second=take();after=observer.clock()
    io.require(first==second and all(before[k]==after[k]for k in ('pointer','tick_candidate','time_candidate')),
               'Body lifecycle metadata changed across paired reads')
    return dict(**first,source_wire_handle=wire,two_pass_equal=True,before_clock=before,after_clock=after,
        profiles=refs,graph_reset_policy_qualified=False,native_pose_qualified=False)


def running(observer,actors,send,read,window,save):
    refused=collections.Counter();begin=time.monotonic();last_save=begin;last=None
    send('demo_timescale '+str(window['timescale']),'demo_resume')
    while time.monotonic()-begin<window['wall_seconds']and len(window['rows'])<window['sample_limit']:
        try:
            before=observer.demo_clock();values=[snapshot(observer,i,w)for i,w in actors.items()];after=observer.demo_clock()
            tick=before['normalized_tick_readonly_candidate']
            io.require(tick==after['normalized_tick_readonly_candidate'],'Demo label changed across lifecycle read')
            if tick!=last:
                window['rows'].append(dict(demo_label=tick,actors=values,elapsed_wall_seconds=time.monotonic()-begin));last=tick
        except (ValueError,OSError)as error:refused[str(error)]+=1
        if time.monotonic()-last_save>=1:window['refusals']=dict(refused);save();last_save=time.monotonic()
        time.sleep(.005)
    send('demo_pause');read(.3)
    before=observer.demo_clock();send('demo_marktick');labels=re.findall(r'Marked tick (\d+) in',read(.3));after=observer.demo_clock()
    window.update(refusals=dict(refused),actual_wall_seconds=time.monotonic()-begin,
        paused_end_clock_before=before,paused_end_clock_after=after,paused_end_console_labels=[int(x)for x in labels],
        paused_end_clock_matches_console=len(labels)==1 and before['normalized_tick_readonly_candidate']==int(labels[0])==after['normalized_tick_readonly_candidate'])
    io.require(window['rows']and window['paused_end_clock_matches_console'],
               'Running lifecycle observations and console-calibrated ending label required');save()
