"""Admit witnessed primary point-scene nodes without reading model fields.

Every v1 entity/model/resource guard is retained. Only its plain-scene class
admission is replaced; the exact frozen v1 source stays independently replayable.
"""
import inspect
import struct
import textwrap

from . import readonly_scene_binding_census_2000947_v1 as original
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,string


ORIGINAL_SHA='E8019974393CB3830D9053B5B56A25F997C3CDA588F05FB153E7C0C7D9FCC162'
PLAIN_TYPES={'.?AVCGameSceneNode@@','.?AVNetworkVar_m_sceneNode@CBodyComponentPoint@@'}


def admit_plain_scene(reader,scene,witness):
    io.require(witness['type_name'] in PLAIN_TYPES,'Unported scene class: '+witness['type_name'])
    if not hasattr(reader,'_census_plain_scene_profiles'):reader._census_plain_scene_profiles={}
    key=witness['vtable_rva']
    if key in reader._census_plain_scene_profiles:return
    base=reader.client;size=reader.modules['client.dll']['image_size']
    def inside(rva,width):
        io.require(0<=rva and rva+width<=size,'Plain scene RTTI outside client')
        return base+rva
    raw=read(reader,inside(int(witness['hierarchy_rva'],16),16),16)
    signature,attributes,count,array=struct.unpack('<4I',raw)
    io.require(signature==0 and 1<=count<=256,'Bounded plain-scene class hierarchy required')
    descriptors=read(reader,inside(array,count*4),count*4);matches=[]
    for index in range(count):
        rva=struct.unpack_from('<I',descriptors,index*4)[0]
        descriptor=read(reader,inside(rva,28),28)
        type_rva,contained,mdisp,pdisp,vdisp,flags,parent=struct.unpack('<IIiiiII',descriptor)
        if string(reader,inside(type_rva,143)+16,126)=='.?AVCGameSceneNode@@':
            matches.append(dict(descriptor_rva=hex(rva),descriptor_hex=descriptor.hex(),
                                primary=(mdisp,pdisp,vdisp)==(0,-1,0)))
    io.require(len(matches)==1 and matches[0]['primary'],'Primary CGameSceneNode base required')
    reader._census_plain_scene_profiles[key]=dict(**witness,hierarchy_hex=raw.hex(),
        base_array_rva=hex(array),base_array_hex=descriptors.hex(),primary_scene_base=matches[0])


def adapted_census():
    io.require(io.pin(original.__file__)['sha256']==ORIGINAL_SHA,'Frozen v1 census source changed')
    source=textwrap.dedent(inspect.getsource(original.CensusReader.scene_census))
    before="io.require(witness['type_name']=='.?AVCGameSceneNode@@','Unported scene class: '+witness['type_name'])"
    io.require(source.count(before)==1,'Unique plain-scene admission seam required')
    scope=dict(original.__dict__,admit_plain_scene=admit_plain_scene)
    exec(compile(source.replace(before,'admit_plain_scene(self,scene,witness)'),__file__,'exec'),scope)
    return scope['scene_census']


_census=adapted_census()


class CensusReader(original.CensusReader):
    def scene_census(self):
        result=_census(self)
        result['plain_scene_profiles']=dict(self._census_plain_scene_profiles)
        return result
