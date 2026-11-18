"""Observe persistent task pose caches without calling the native lookup.

That lookup marks a group as used; invoking it would change engine state.
Here bounded reads reproduce only its container and ID scan. Transform
components remain uninterpreted; bitwise reference-pose equality is diagnostic.
"""
import hashlib
import math
from pathlib import Path
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,number,pointer

PROFILE=Path(__file__).parents[1]/'profiles/task_pose_cache_2000945.json'
PROFILE_SHA='B21530E13ACEF831D373C6C0C4007B058CFEC6E90B8AB709736D8476C0E686D4'


def task_pose_cache(observer,actor,context):
    ref,p=io.document(PROFILE)
    io.require(ref['sha256']==PROFILE_SHA and p['schema']=='readonly-task-pose-cache-profile.2000945.v1',
               'Exact task pose-cache profile required')
    io.require(observer.modules['client.dll']['sha256']==p['client']['sha256'],'Task pose-cache client differs')
    for w in p['witnesses']:
        code=bytes.fromhex(w['bytes'])
        io.require(read(observer,observer.client+int(w['rva'],16),len(code))==code,
                   'Loaded task pose-cache code differs: '+w['name'])
    io.require(context['two_pass_equal'],'Paired bound task context required')
    identity_keys=('index','source_wire_handle','pawn_full_handle','pawn_entity','weapon_entity',
                   'active_weapon_full_handle','active_weapon_wire_handle')
    def identity():
        current=observer.bound_actor(actor['index'],actor['source_wire_handle'])
        io.require(all(current[k]==actor[k]for k in identity_keys),'Task pose-cache actor generation changed')
    def inline_vector(at,limit):
        count,flags=struct.unpack('<iI',read(observer,at,8));capacity=flags&0x7fffffff
        io.require(0<=count<=capacity<=limit,'Bounded task pose-cache inline vector required')
        data=at+8 if capacity<=p['inline_capacity'] else pointer(observer,at+8,field='task pose-cache heap vector')
        return dict(count=count,capacity=capacity,data=data,header_hex=read(observer,at,8).hex())
    def transform_vector(at,bones,optional=False):
        raw=read(observer,at,24);count,pad,data,capacity,flags=struct.unpack('<iIQII',raw)
        io.require((optional and count==0 or count==bones)and count<=capacity<=4096,
                   'Bounded bone-matched task transform vector required')
        if not count:return dict(count=0,header_hex=raw.hex()),b''
        io.require(data>=0x10000 and data%8==0,'Aligned task transform array required')
        values=read(observer,data,count*p['transform_stride'])
        io.require(all(math.isfinite(v)for v in struct.unpack('<'+'f'*(len(values)//4),values)),
                   'Finite cached transform components required')
        return dict(count=count,header_hex=raw.hex(),sha256=hashlib.sha256(values).hexdigest().upper(),
                    root_raw_floats=list(struct.unpack('<8f',values[:32]))),values
    def take():
        instance=pointer(observer,context['controller']+0x450,field='bound pose-cache graph instance')
        io.require(instance==context['graph_instance'],'Task pose-cache graph instance changed')
        system=pointer(observer,instance+p['task_system_in_graph_instance'],field='bound task system')
        pool=system+p['pose_pool_in_task_system']
        io.require(pointer(observer,system+p['frame_pool_pointer_in_task_system'])==pool,
                   'Task pose-cache frame/pool binding differs')
        skeleton_binding=pointer(observer,context['context'],field='task-context skeleton binding')
        primary_skeleton=pointer(observer,skeleton_binding,field='task-context skeleton data')
        cache=inline_vector(pool+p['cache_vector_in_pool'],128);groups=[];active_ids=set()
        for i in range(cache['count']):
            group=cache['data']+i*p['cache_group_stride']
            status=read(observer,group+p['cache_id_in_group'],4);cache_id=status[0]
            entry=dict(slot=i,address=group,cache_id=cache_id,status_hex=status.hex(),poses=[])
            if cache_id<64:
                io.require(cache_id not in active_ids,'Unique active cached pose IDs required');active_ids.add(cache_id)
                vector=inline_vector(group,64);entry['pose_vector']=vector
                for j in range(vector['count']):
                    pose=vector['data']+j*p['pose_stride'];skeleton=pointer(observer,pose,field='cached pose skeleton data')
                    item=dict(slot=j,address=pose,skeleton_data=skeleton,primary_skeleton=skeleton==primary_skeleton)
                    # Only the primary skeleton is qualified by the bound context.
                    # Secondary skeleton pointers are recorded, never dereferenced.
                    if item['primary_skeleton']:
                        bones=number(observer,skeleton+p['skeleton_bone_count'],'i')
                        io.require(1<=bones<=256,'Bounded cached skeleton bone count required')
                        reference,ref_raw=transform_vector(skeleton+p['skeleton_reference_header'],bones)
                        local,local_raw=transform_vector(pose+p['pose_local_header'],bones,optional=True)
                        model,_=transform_vector(pose+p['pose_model_header'],bones,optional=True)
                        item.update(bone_count=bones,state_raw=number(observer,pose+p['pose_state'],'I'),
                            reference=reference,local=local,model=model,
                            local_equals_reference=local_raw==ref_raw if local_raw else None,
                            different_reference_bones=[k for k in range(bones)
                                if local_raw[32*k:32*k+32]!=ref_raw[32*k:32*k+32]]if local_raw else None)
                    entry['poses'].append(item)
            groups.append(entry)
        return dict(task_system=system,pose_pool=pool,primary_skeleton_data=primary_skeleton,
                    cache_vector=cache,groups=groups,cache_zero_present=0 in active_ids)
    before=observer.clock();clock_keys=('pointer','tick_candidate','time_candidate')
    io.require(all(before[k]==actor['raw_clock'][k]for k in clock_keys),'Task pose-cache belongs to another tick/time')
    identity();first=take();second=take();identity();after=observer.clock()
    io.require(first==second and all(before[k]==after[k]for k in clock_keys),'Task pose-cache changed across paired reads')
    return dict(profile=ref,**first,two_pass_equal=True,before_clock=before,after_clock=after,
                same_tick_time=True,same_display_frame=before['frame_candidate']==after['frame_candidate'],
                transform_component_layout_qualified=False,native_lookup_called=False,conversion_qualified=False)
