"""Bounded native entity generation and loaded MSVC RTTI witnesses for scenes."""
import re
import struct
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,read,resolve,string

CLIENT_SHA='99A6720B29D8B477D55F0A2D7FD4333B5DF13F354BA723804E996BEAD1231AA8'
CHUNKS=0x235db70


def object_rtti(reader,entity):
    module=reader.modules['client.dll'];base=reader.client;size=module['image_size']
    io.require(module['sha256']==CLIENT_SHA,'Scene owner witness requires the current client')
    def inside(address,width):
        io.require(base<=address and address+width<=base+size,'Owner RTTI outside the loaded client')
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
        reader._scene_owner_rtti[table]=dict(type_name=name,vtable_rva=hex(table-base),
            locator_rva=hex(locator-base),type_descriptor_rva=hex(type_rva),hierarchy_rva=hex(hierarchy),
            locator_bytes=raw.hex(),client_sha256=module['sha256'])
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
