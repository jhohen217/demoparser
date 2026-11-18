"""Read the bound task-index factory table without invoking any entry."""
from pathlib import Path
import struct
import ctypes as C
from ctypes import wintypes as W
import pefile
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number,pointer,read

PROFILE=Path(__file__).parents[1]/'profiles/task_factory_2000943.json'


def creator_module(observer,address):
    if not hasattr(observer,'_task_factory_modules'):observer._task_factory_modules=[]
    for module in observer._task_factory_modules:
        if module['base']<=address<module['base']+module['image_size']:return module
    from .readonly_pose_2000943_v1 import ModuleInfo
    modules=(W.HMODULE*2048)();needed=W.DWORD()
    k=observer.kernel
    io.require(k.K32EnumProcessModulesEx(observer.handle,modules,C.sizeof(modules),C.byref(needed),3)and needed.value<=C.sizeof(modules),
               'Bounded task creator module list required')
    for handle in modules[:needed.value//C.sizeof(W.HMODULE)]:
        info=ModuleInfo();io.require(k.K32GetModuleInformation(observer.handle,handle,C.byref(info),C.sizeof(info)),
            'Task creator module extent unavailable')
        if not info.base<=address<info.base+info.size:continue
        name=C.create_unicode_buffer(32768)
        io.require(k.K32GetModuleFileNameExW(observer.handle,handle,name,len(name)),'Task creator module path unavailable')
        path=Path(name.value);io.require(path.resolve().is_relative_to(io.GAME.resolve()),
            'Factory creator outside installed game modules')
        module=dict(base=info.base,image_size=info.size,**io.pin(path));observer._task_factory_modules.append(module)
        return module
    raise ValueError('Task creator is not in a loaded installed game module')


def task_factory(observer,context):
    if not hasattr(observer,'_task_factory_profile'):
        ref,p=io.document(PROFILE)
        io.require(p['schema']=='readonly-task-factory-profile.2000943.v1'and
            observer.modules['client.dll']['sha256']==p['client']['sha256'],'Exact task-factory client required')
        for w in p['witnesses']:
            code=bytes.fromhex(w['bytes']);io.require(read(observer,observer.client+int(w['rva'],16),len(code))==code,
                'Loaded task-factory instruction witness differs')
        observer._task_factory_profile=(ref,p)
    ref,p=observer._task_factory_profile
    count=number(observer,context+p['context_count_offset'],'i')
    flags=number(observer,context+p['context_capacity_offset'],'I');capacity=flags&0x7fffffff
    io.require(0<=count<=capacity<=128,'Bounded current task-factory registry required')
    data=context+p['context_entries_offset']
    if capacity>p['inline_capacity']:data=pointer(observer,data)
    entries=[]
    for i in range(count):
        raw=read(observer,data+i*p['entry_stride'],p['entry_stride']);key,descriptor=struct.unpack('<QQ',raw)
        io.require(descriptor>=0x10000 and descriptor%8==0,'Aligned task type descriptor required')
        creator=number(observer,descriptor+p['creator_in_descriptor'],'Q')
        module=creator_module(observer,creator);rva=creator-module['base'];prefix=read(observer,creator,32)
        pe=pefile.PE(module['path'],fast_load=True)
        try:io.require(pe.get_data(rva,32)==prefix,'Loaded factory creator differs from its exact module')
        finally:pe.close()
        entries.append(dict(type_id=i,key_raw=key,descriptor=descriptor,creator_module=module,
            creator_rva=hex(rva),creator_prefix_hex=prefix.hex(),entry_hex=raw.hex()))
    return dict(profile=ref,count=count,capacity=capacity,entries=entries,native_calls=False)
