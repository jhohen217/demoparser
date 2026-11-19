"""Also bind the actual loaded tier0 cosine used by the stationary controller."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
from .readonly_live_server_stationary_2000947_v1 import OwnedReader as PreviousReader
from .readonly_live_server_orientation_2000947_v1 import ModuleInfo
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer


class OwnedReader(PreviousReader):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        try:
            self.cosine_ref,profile=io.document(io.SCRATCH/'tier0-cosf-profile-2000947-v1.json')
            io.require(profile['all_sse_fma_results_equal'],'Every supported argument must be CPU-path independent')
            modules=(W.HMODULE*1024)();needed=W.DWORD();found=[]
            io.require(self.kernel.K32EnumProcessModulesEx(self.handle,modules,C.sizeof(modules),C.byref(needed),3)
                and needed.value<=C.sizeof(modules),'Bounded owned module list required')
            for module in modules[:needed.value//C.sizeof(W.HMODULE)]:
                path=C.create_unicode_buffer(32768)
                io.require(self.kernel.K32GetModuleFileNameExW(self.handle,module,path,len(path)),'Actual module path required')
                if Path(path.value).name.lower()!='tier0.dll':continue
                info=ModuleInfo();io.require(self.kernel.K32GetModuleInformation(self.handle,module,C.byref(info),C.sizeof(info)),'Actual cosine module extent required')
                ref=io.pin(Path(path.value));io.require(ref==profile['module'],'Loaded tier0 differs from cosine proof')
                found.append(dict(base=info.base,image_size=info.size,**ref))
            io.require(len(found)==1,'One exact tier0 module required');self.cosine_module=found[0]
            base=self.cosine_module['base']
            io.require(pointer(self,self.server+profile['server_iat_rva'])==base+profile['export_rva'],
                'Actual server cosine import must bind the verified tier0 export')
            for witness in profile['witnesses']:
                raw=bytes.fromhex(witness['bytes']);io.require(read(self,base+int(witness['rva'],16),len(raw))==raw,
                    'Loaded cosine helper/constant changed')
        except BaseException:self.close();raise
