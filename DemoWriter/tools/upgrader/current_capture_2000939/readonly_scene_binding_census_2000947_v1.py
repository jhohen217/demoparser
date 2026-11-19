"""Bounded model-binding census of entity roots and their child scenes.

The retained caller owns the process. No injection, writes or engine calls.
Names, resource IDs, type tags and raw flags are observations, not visibility.
"""
import collections
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,read,resolve,string
from .readonly_pose_2000947_v1 import OwnedReader,CHUNKS
from .readonly_scene_owner_2000947_v1 import object_rtti,scene_owner
from .readonly_task_resources_2000947_v1 import PROFILE,PROFILE_SHA,loaded_resource_module


SKELETON_TYPES = {'.?AVCSkeletonInstance@@',
                 '.?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@'}


def primary_base_profile(reader,witness):
    """Prove the primary C_BaseEntity base before reading its scene field."""
    if not hasattr(reader,'_census_bases'): reader._census_bases={}
    key=witness['vtable_rva']
    if key in reader._census_bases: return reader._census_bases[key]
    base=reader.client;size=reader.modules['client.dll']['image_size']
    def inside(rva,width):
        io.require(0<=rva and rva+width<=size,'RTTI base metadata outside client')
        return base+rva
    hierarchy=int(witness['hierarchy_rva'],16)
    raw=read(reader,inside(hierarchy,16),16)
    signature,attributes,count,array_rva=struct.unpack('<4I',raw)
    io.require(signature==0 and 1<=count<=256,'Bounded MSVC class hierarchy required')
    descriptors=read(reader,inside(array_rva,count*4),count*4)
    matches=[]
    for index in range(count):
        rva=struct.unpack_from('<I',descriptors,index*4)[0]
        descriptor=read(reader,inside(rva,28),28)
        type_rva,contained,mdisp,pdisp,vdisp,flags,parent=struct.unpack('<IIiiiII',descriptor)
        name=string(reader,inside(type_rva,16+127)+16,126)
        if name=='.?AVC_BaseEntity@@':
            matches.append(dict(type_name=name,descriptor_rva=hex(rva),descriptor_hex=descriptor.hex(),
                                member_displacement=mdisp,vbtable_displacement=pdisp,vbtable_entry_displacement=vdisp))
    io.require(len(matches)<=1,'Ambiguous C_BaseEntity base')
    result=dict(**witness,hierarchy_hex=raw.hex(),base_array_rva=hex(array_rva),base_array_hex=descriptors.hex(),
                base_count=count,base_entity=matches[0] if matches else None,
                primary_base_entity=bool(matches and all(matches[0][k]==v for k,v in
                    [('member_displacement',0),('vbtable_displacement',-1),('vbtable_entry_displacement',0)])))
    reader._census_bases[key]=result
    return result


def resource_system(reader):
    if hasattr(reader,'_census_resource_system'): return reader._census_resource_system
    ref,p=io.document(PROFILE)
    io.require(ref['sha256']==PROFILE_SHA and p['client_sha256']==reader.modules['client.dll']['sha256'],
               'Exact current resource metadata profile required')
    module=loaded_resource_module(reader,p)
    for base,witnesses in ((reader.client,p['client_witnesses']),(module['base'],p['witnesses'])):
        for witness in witnesses:
            code=bytes.fromhex(witness['bytes'])
            io.require(read(reader,base+int(witness['rva'],16),len(code))==code,'Loaded resource getter differs')
    system=pointer(reader,reader.client+p['system_global_rva'])
    utils=pointer(reader,reader.client+p['utils_global_rva'])
    io.require(utils==system+p['utils_in_system'] and pointer(reader,system)==module['base']+p['system_vtable_rva']
               and pointer(reader,utils)==module['base']+p['utils_vtable_rva'],'Current resource system/utils differ')
    for slot,rva in ((33,0x13270),(34,0x13350),(36,0x13380)):
        io.require(pointer(reader,pointer(reader,system)+slot*8)==module['base']+rva,'Resource metadata slot differs')
    result=dict(profile=ref,module=module,system=system,utils=utils,
                type_table_offset=p['type_table_offset'],type_record_size=p['type_record_size'])
    reader._census_resource_system=result
    return result


def binding_metadata(reader,binding,system):
    io.require(0x10000<=binding<=0x7fffffffffff-32 and binding%8==0,'Bounded resource binding required')
    raw=read(reader,binding,32)
    data,name_info,resource_id=struct.unpack_from('<QQQ',raw)
    flags=struct.unpack_from('<H',raw,24)[0];type_index=struct.unpack_from('<b',raw,28)[0]
    result=dict(binding=binding,header_hex=raw.hex(),data_pointer=data,name_info=name_info,
                resource_id=f'0x{resource_id:016X}',flags=flags,type_index=type_index,
                anonymous_or_error_mask=flags&0x140,named_identity_qualified=False)
    if type_index>=0:
        io.require(type_index<127,'Bounded resource type required')
        tag=number(reader,system['system']+system['type_table_offset']+type_index*system['type_record_size'],'Q')
        result['type_tag_hex']=f'{tag:016X}'
        result['type_is_model']=tag==int.from_bytes(b'vmdl\0\0\0\0','little')
    if not flags&0x140 and name_info:
        name_pointer=pointer(reader,name_info,1)
        name=string(reader,name_pointer,511)
        io.require(result.get('type_is_model') and name.endswith(('.vmdl','.vmdl_c')),
                   'Named skeleton binding is not a model resource')
        result.update(resolved_resource_name=name,name_pointer=name_pointer,named_identity_qualified=True)
    io.require(read(reader,binding,32)==raw,'Resource binding changed across metadata read')
    return result


class CensusReader(OwnedReader):
    def scene_census(self):
        system=resource_system(self);chunks=pointer(self,self.client+CHUNKS)
        scene_offset=self.field('C_BaseEntity','m_pGameSceneNode')
        classes={};entities=[];refusals=[];roots={};examined=0
        for chunk_index in range(64):
            chunk=number(self,chunks+8*chunk_index,'Q')
            if not chunk: continue
            for half in range(2):
                raw=read(self,chunk+half*256*112,256*112)
                for local in range(256):
                    index=chunk_index*512+half*256+local
                    entity=struct.unpack_from('<Q',raw,local*112)[0]
                    full=struct.unpack_from('<I',raw,local*112+16)[0]
                    if not entity or not full or full>=0xfffffffe or full&0x7fff!=index: continue
                    examined+=1
                    try:
                        io.require(resolve(self,chunks,full)[0]==entity,'Entity census incarnation changed')
                        witness=object_rtti(self,entity);profile=primary_base_profile(self,witness)
                        classes[witness['vtable_rva']]=profile
                        if not profile['base_entity']: continue
                        io.require(profile['primary_base_entity'],'Non-primary base entity layout needs a separate reader')
                        scene=number(self,entity+scene_offset,'Q')
                        entities.append(dict(index=index,full_handle=full,entity=entity,class_vtable=witness['vtable_rva'],scene=scene))
                        if scene:
                            io.require(pointer(self,scene+0x30)==entity,'Root scene owner differs')
                            roots[scene]=index
                        io.require(resolve(self,chunks,full)[0]==entity,'Entity census lifetime changed')
                    except (ValueError,OSError) as error:
                        refusals.append(dict(stage='entity',index=index,full_handle=full,error=str(error)))
        queue=collections.deque(roots);visited=set();models=[];non_model_types=collections.Counter();bindings={}
        while queue:
            scene=queue.popleft()
            if scene in visited: continue
            io.require(len(visited)<65536,'Scene census bound exceeded');visited.add(scene)
            try:
                witness=object_rtti(self,scene)
                parent=number(self,scene+0x38,'Q');owner=number(self,scene+0x30,'Q')
                if witness['type_name'] in SKELETON_TYPES:
                    row=self.scene_model(scene,{pointer(self,scene)})
                    row['scene_rtti']=witness
                    if row['model_binding']:
                        key=hex(row['model_binding'])
                        metadata=binding_metadata(self,row['model_binding'],system)
                        io.require(metadata['data_pointer']==row['model_object'],'Scene binding data pointer differs')
                        io.require(key not in bindings or bindings[key]==metadata,'Shared model binding changed during census')
                        bindings[key]=metadata;row['binding_key']=key
                    models.append(row)
                else:
                    # Its common scene-node fields are admitted only through the
                    # exact known primary node RTTI, never an arbitrary object.
                    io.require(witness['type_name']=='.?AVCGameSceneNode@@','Unported scene class: '+witness['type_name'])
                    non_model_types[witness['type_name']]+=1
                child=number(self,scene+0x40,'Q');siblings=set()
                while child:
                    io.require(child not in siblings and len(siblings)<65536,'Scene sibling cycle/bound')
                    siblings.add(child)
                    io.require(pointer(self,child+0x38)==scene,'Child scene parent differs')
                    queue.append(child);child=number(self,child+0x48,'Q')
                io.require(number(self,scene+0x38,'Q')==parent and number(self,scene+0x30,'Q')==owner,
                           'Scene hierarchy changed during census')
            except (ValueError,OSError) as error:
                refusals.append(dict(stage='scene',scene=scene,error=str(error)))
        io.require(pointer(self,self.client+CHUNKS)==chunks,'Entity table changed during census')
        return dict(resource_system=system,entity_records_examined=examined,entity_record_limit=32768,
                    base_entity_roots=entities,class_profiles=classes,scenes_visited=len(visited),
                    models=models,bindings=bindings,non_model_scene_types=dict(non_model_types),refusals=refusals,
                    named_model_bindings=sum(r['named_identity_qualified'] for r in bindings.values()),
                    anonymous_or_error_bindings=[key for key,r in bindings.items() if r['anonymous_or_error_mask']],
                    explicit_error_names=[key for key,r in bindings.items() if
                        r.get('resolved_resource_name','').rsplit('/',1)[-1] in ('error.vmdl','error.vmdl_c')],
                    renderer_submission_qualified=False,world_material_geometry_coverage_qualified=False)

    def owned_model_inventory(self,actors):
        inventory=super().owned_model_inventory(actors)
        inventory['all_scene_binding_census']=self.scene_census()
        return inventory
