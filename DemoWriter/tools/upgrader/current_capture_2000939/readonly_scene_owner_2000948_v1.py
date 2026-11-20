"""Bounded native entity generation and loaded MSVC RTTI witnesses for scenes."""
import re
import struct
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,read,resolve,string

CLIENT_SHA='07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1'
CHUNKS=0x2361860


def object_rtti(reader,entity,*,module_name='client.dll',module_sha=CLIENT_SHA):
    module=reader.modules[module_name];base=module['base'];size=module['image_size']
    io.require(module['sha256']==module_sha,'Object RTTI witness requires the exact loaded module')
    def inside(address,width):
        io.require(base<=address and address+width<=base+size,'Object RTTI outside the selected module')
        return address
    table=inside(pointer(reader,entity),8);inside(table-8,8)
    if not hasattr(reader,'_scene_owner_rtti'):reader._scene_owner_rtti={}
    if table not in reader._scene_owner_rtti:
        locator=inside(pointer(reader,table-8),24)
        raw=read(reader,locator,24)
        signature,offset,construction,type_rva,hierarchy,self_rva=struct.unpack('<6I',raw)
        io.require(signature==1 and offset==0 and construction==0 and base+self_rva==locator,
                   'Expected primary x64 object locator required')
        descriptor=inside(base+type_rva,16+127);inside(base+hierarchy,16)
        name=string(reader,descriptor+16,126)
        io.require(re.fullmatch(r'\.\?A[UV][A-Za-z_?][A-Za-z0-9_?@$]*@@',name),
                   'Bounded named owner RTTI required')
        digest_key='client_sha256' if module_name=='client.dll' else 'module_sha256'
        reader._scene_owner_rtti[table]=dict(type_name=name,vtable_rva=hex(table-base),
            locator_rva=hex(locator-base),type_descriptor_rva=hex(type_rva),hierarchy_rva=hex(hierarchy),
            locator_bytes=raw.hex(),**{digest_key:module['sha256']})
    io.require(pointer(reader,entity)==table,'Object vtable changed across RTTI reads')
    return reader._scene_owner_rtti[table]


def scene_owner(reader,entity):
    record=pointer(reader,entity+16);full=number(reader,record+16,'I')
    chunks=pointer(reader,reader.client+CHUNKS)
    io.require(resolve(reader,chunks,full)==(entity,record),'Scene owner generation/backlink differs')
    witness=object_rtti(reader,entity)
    io.require(pointer(reader,entity)==reader.client+int(witness['vtable_rva'],16) and pointer(reader,entity+16)==record and
               number(reader,record+16,'I')==full and resolve(reader,chunks,full)==(entity,record),
               'Scene owner changed across identity/RTTI reads')
    return dict(entity_index=full&0x7fff,full_handle=full,record=record,
                network_index_range=0<(full&0x7fff)<0x4000,
                rtti=witness)
