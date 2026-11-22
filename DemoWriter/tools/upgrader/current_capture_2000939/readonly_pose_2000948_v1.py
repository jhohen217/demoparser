"""Bounded numeric reads from a retained, caller-owned current CS2 process.

No launcher, DLL injection, engine calls, memory writes or arbitrary PID CLI.
Cached bones are observations; this module does not qualify renderer submission.
"""
import ctypes as C
from ctypes import wintypes as W
import math
from pathlib import Path
import struct
import subprocess

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, number, pointer, string, resolve, bone_order
from .readonly_pose_2000947_v1 import ModuleInfo


CLIENT_SHA = '07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1'
ENGINE_SHA = 'EDB6AB58C84727CE6F1EC0EDBFFD8155C16BEBEB4EC641449A7EAB5D83DFEA0E'
REPORT_SHA = 'FAEF9E2F46C141AE2A54885DF51FEEFBB7F0F136E2343EB956B2003C0C78024B'
RUNTIME_REPORT_SHA = '298BD1CFAF53F0D68BBC7644B9C6A269F36366D8BF3B58ED0F2075C97254CA56'
SYSTEM = 0x23ad6c8
CHUNKS = 0x2361860
CLOCK = 0x2223ad0


def projected_handle(full):
    """Native handles have 15 index bits; recorded handles use 14/10."""
    io.require(type(full) is int and 0 < full < 0xfffffffe, 'Actual native handle required')
    return (full & 0x3fff) | (((full >> 15) & 0x3ff) << 14)


def leaf_i32_member(code):
    """Recognize only a straight, side-effect-free x64 member getter."""
    if code[:2] == b'\x8b\x81' and code[6:7] == b'\xc3':
        offset=struct.unpack_from('<i',code,2)[0]
    elif code[:2] == b'\x8b\x41' and code[3:4] == b'\xc3':
        offset=struct.unpack_from('<b',code,2)[0]
    else:
        raise ValueError('Tick provider is not an exact leaf i32 member getter')
    io.require(0 <= offset <= 1024*1024,'Bounded getter member required')
    return offset


class OwnedReader:
    ADDITIONAL_MODULES = {}

    def __init__(self, process):
        io.require(isinstance(process, subprocess.Popen) and process.poll() is None,
                   'Retained live caller-owned Popen required')
        self.process = process
        self.kernel = C.WinDLL('kernel32', use_last_error=True)
        k = self.kernel
        definitions = {
            'OpenProcess': ([W.DWORD, W.BOOL, W.DWORD], W.HANDLE),
            'CloseHandle': ([W.HANDLE], W.BOOL),
            'ReadProcessMemory': ([W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)], W.BOOL),
            'GetProcessTimes': ([W.HANDLE]+[C.POINTER(W.FILETIME)]*4, W.BOOL),
            'QueryFullProcessImageNameW': ([W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)], W.BOOL),
            'K32EnumProcessModulesEx': ([W.HANDLE, C.POINTER(W.HMODULE), W.DWORD, C.POINTER(W.DWORD), W.DWORD], W.BOOL),
            'K32GetModuleFileNameExW': ([W.HANDLE, W.HMODULE, W.LPWSTR, W.DWORD], W.DWORD),
            'K32GetModuleInformation': ([W.HANDLE, W.HMODULE, C.POINTER(ModuleInfo), W.DWORD], W.BOOL),
        }
        for name, (args, result) in definitions.items():
            method = getattr(k, name); method.argtypes = args; method.restype = result
        # QUERY_INFORMATION | VM_READ, never VM_WRITE or VM_OPERATION.
        self.handle = k.OpenProcess(0x410, False, process.pid)
        io.require(bool(self.handle), 'Owned read-only process handle unavailable')
        self.read_count = 0
        try:
            self.birth = self.birth_of(self.handle)
            io.require(self.birth == self.birth_of(W.HANDLE(int(process._handle))), 'Process incarnation differs')
            self.exe = self.image()
            io.require(self.exe.resolve() == (io.GAME/'bin/win64/cs2.exe').resolve(), 'Owned current CS2 executable required')
            self.report_ref, self.profile = io.document(io.SCRATCH/'readonly-pose-candidates-2000948-v1.json')
            self.schemas = dict(self.profile['schemas'])
            self.runtime_ref = None
            io.require(self.report_ref['sha256'] == REPORT_SHA, 'Exact current static report required')
            for ref in self.profile['inputs'][:3]:
                io.require(io.pin(ref['path']) == ref, 'Installed current module/version changed')
            self.modules = self.loaded_modules()
            self.client = self.modules['client.dll']['base']
            self.validate_loaded()
        except BaseException:
            self.close()
            raise

    def birth_of(self, handle):
        times = [W.FILETIME() for _ in range(4)]
        io.require(self.kernel.GetProcessTimes(handle, *[C.byref(t) for t in times]), 'Process creation time unavailable')
        return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime

    def image(self):
        name = C.create_unicode_buffer(32768); length = W.DWORD(len(name))
        io.require(self.kernel.QueryFullProcessImageNameW(self.handle, 0, name, C.byref(length)), 'Process image unavailable')
        return Path(name.value)

    def check_alive(self):
        io.require(self.process.poll() is None and self.birth_of(self.handle) == self.birth and
                   self.birth_of(W.HANDLE(int(self.process._handle))) == self.birth, 'Owned process exited or changed')

    def read_bytes(self, address, size):
        io.require(type(address) is int and type(size) is int and 1 <= size <= 32768 and
                   0x10000 <= address <= 0x7fffffffffff-size, 'Bounded user-memory read required')
        self.check_alive()
        raw = (C.c_ubyte*size)(); got = C.c_size_t()
        io.require(self.kernel.ReadProcessMemory(self.handle, address, raw, size, C.byref(got)) and got.value == size,
                   f'Incomplete read at {address:#x} size={size}')
        self.read_count += 1
        return bytes(raw)

    def loaded_modules(self):
        expected = {'client.dll': (io.GAME/'csgo/bin/win64/client.dll', CLIENT_SHA),
                    'engine2.dll': (io.GAME/'bin/win64/engine2.dll', ENGINE_SHA),
                    **self.ADDITIONAL_MODULES}
        modules = (W.HMODULE*2048)(); needed = W.DWORD()
        io.require(self.kernel.K32EnumProcessModulesEx(self.handle, modules, C.sizeof(modules), C.byref(needed), 3)
                   and needed.value <= C.sizeof(modules), 'Bounded module list unavailable')
        result = {}
        for module in modules[:needed.value//C.sizeof(W.HMODULE)]:
            name = C.create_unicode_buffer(32768)
            io.require(self.kernel.K32GetModuleFileNameExW(self.handle, module, name, len(name)), 'Loaded module path unavailable')
            path = Path(name.value)
            if path.name.lower() not in expected:
                continue
            info = ModuleInfo()
            io.require(self.kernel.K32GetModuleInformation(self.handle, module, C.byref(info), C.sizeof(info)), 'Module extent unavailable')
            ref = io.pin(path)
            io.require(path.name.lower() not in result, 'Duplicate target module')
            result[path.name.lower()] = dict(base=info.base, image_size=info.size, **ref)
        for name, (path, digest) in expected.items():
            io.require(name in result and Path(result[name]['path']).resolve() == path.resolve()
                       and result[name]['sha256'] == digest, 'Current loaded module differs: '+name)
        return result

    def field(self, cls, name):
        rows = [r for r in self.schemas[cls]['fields'] if r['name'] == name]
        io.require(len(rows) == 1, 'Unique current schema field required: '+cls+'.'+name)
        row = rows[0]; slot = self.client+int(row['field_record_rva'], 16)
        io.require(string(self, pointer(self, slot, 1)) == name and number(self, slot+16, 'I') == row['offset'],
                   'Loaded schema name/offset differs: '+cls+'.'+name)
        return row['offset']

    def validate_loaded(self):
        # Compare the full 28-byte static witness with its actual mapped bytes.
        import pefile
        pe = pefile.PE(self.modules['client.dll']['path'], fast_load=True)
        try:
            rva = 0x15b4cbf
            io.require(read(self, self.client+rva, 28) == pe.get_data(rva, 28), 'Loaded entity witness differs')
        finally:
            pe.close()
        io.require(self.profile['clock_votes'] == {'0x2223ad0': 16} and
                   len(self.profile['entity_global_candidates']) == 1, 'Ambiguous static globals')
        for cls, name, expected in (
                ('C_BaseEntity', 'm_CBodyComponent', 0x30),
                ('C_BaseEntity', 'm_pGameSceneNode', 0x330), ('C_BaseEntity', 'm_iHealth', 0x34c),
                ('C_BaseEntity', 'm_lifeState', 0x354), ('C_BaseEntity', 'm_hOwnerEntity', 0x520),
                ('C_BasePlayerPawn', 'm_pWeaponServices', 0x12f0), ('C_BasePlayerPawn', 'm_hController', 0x14bc),
                ('CCSPlayerController', 'm_hPlayerPawn', 0x92c), ('CPlayer_WeaponServices', 'm_hActiveWeapon', 0x60),
                ('CGameSceneNode', 'm_pOwner', 0x30), ('CGameSceneNode', 'm_pParent', 0x38),
                ('CGameSceneNode', 'm_pChild', 0x40), ('CGameSceneNode', 'm_pNextSibling', 0x48),
                ('CGameSceneNode', 'm_vecAbsOrigin', 0xc8),
                ('CGameSceneNode', 'm_nParentAttachmentOrBone', 0x100), ('CGameSceneNode', 'm_bDormant', 0x103),
                ('CSkeletonInstance', 'm_modelState', 0x140),
                ('CModelState', 'm_hModel', 0xa0), ('CModelState', 'm_ModelName', 0xa8),
                ('CModelState', 'm_MeshGroupMask', 0x208)):
            io.require(self.field(cls, name) == expected, 'Changed current layout: '+name)

    def clock(self):
        ptr = pointer(self, self.client+CLOCK)
        frame, tick, time = number(self, ptr+4, 'i'), number(self, ptr+0x44, 'i'), number(self, ptr+0x30, 'f')
        io.require(math.isfinite(time) and pointer(self, self.client+CLOCK) == ptr, 'Unstable clock candidate')
        return dict(pointer=ptr, frame_candidate=frame, tick_candidate=tick, time_candidate=time)

    def runtime_profile(self):
        if self.runtime_ref is not None:
            return self.runtime
        ref, report = io.document(io.SCRATCH/'readonly-runtime-candidates-2000948-v1.json')
        io.require(ref['sha256'] == RUNTIME_REPORT_SHA, 'Exact current runtime candidates required')
        io.require(all(io.pin(r['path']) == r for r in report['inputs']), 'Current runtime files changed')
        self.schemas.update(report['schemas'])
        engine = self.modules['engine2.dll']['base']; demo = report['demo_player']
        for guard in demo['guards']:
            code = bytes.fromhex(guard['code_hex'])
            io.require(pointer(self,engine+demo['vtable_rva']+guard['slot']) == engine+guard['target_rva'] and
                       read(self,engine+guard['target_rva'],len(code)) == code, 'Loaded demo-player guard differs')
        ctor = demo['constructor']; code = bytes.fromhex(ctor['code_hex'])
        io.require(read(self,engine+ctor['site'],len(code)) == code, 'Loaded singleton constructor differs')
        for cls,name,offset in (('CBasePlayerController','m_hPawn',0x6bc),
                               ('CBasePlayerController','m_bIsLocalPlayerController',0x790),
                               ('CPlayer_ObserverServices','m_iObserverMode',0x48),
                               ('CPlayer_ObserverServices','m_hObserverTarget',0x4c),
                               ('C_BasePlayerPawn','m_pObserverServices',0x1308)):
            io.require(self.field(cls,name) == offset, 'Current observer schema differs')
        self.runtime_ref, self.runtime = ref, report
        return report

    def demo_clock(self):
        profile = self.runtime_profile()['demo_player']; engine = self.modules['engine2.dll']['base']
        obj = pointer(self,engine+profile['global_rva'])
        io.require(obj == engine+profile['object_rva'] and pointer(self,obj) == engine+profile['vtable_rva'],
                   'Actual demo-player singleton identity differs')
        result = dict(packet_label_candidate=number(self,obj+0x22c,'i'),label_remap_candidate=number(self,obj+0x204,'i'),
                      pending_target_candidate=number(self,obj+0x208,'i'),semantics_qualified=False,
                      packet_label_member_invalidated=True,
                      limitation='Member0x22c stays zero was invalid on2000943; current semantics require calibration. Do not use it as a playhead.')
        guard=next(g for g in profile['guards'] if g['slot']==0x18)
        code=bytes.fromhex(guard['code_hex'])
        io.require(code[:12]==bytes.fromhex('40534883ec20488bd9488b0d') and
                   code[16:31]==bytes.fromhex('488b01ff90c00100002b8304020000'),
                   'Normalized demo tick caller dataflow differs')
        service_slot=engine+guard['target_rva']+16+struct.unpack_from('<i',code,12)[0]
        service=pointer(self,service_slot);vtable=pointer(self,service);target=pointer(self,vtable+0x1c0)
        result['tick_provider']=dict(service=service,vtable=vtable,target=target)
        if not hasattr(self,'_tick_getter'):
            module=next((m for m in self.modules.values() if m['base']<=target<m['base']+m['image_size']),None)
            io.require(module is not None,'Tick getter outside validated current modules')
            import pefile
            pe=pefile.PE(module['path'],fast_load=True)
            try:expected=pe.get_data(target-module['base'],32)
            finally:pe.close()
            actual=read(self,target,32)
            result['tick_provider']['code_hex']=actual.hex()
            io.require(actual==expected,'Loaded tick getter differs from current file')
            offset=leaf_i32_member(actual)
            self._tick_getter=dict(target=target,code=actual,offset=offset)
        getter=self._tick_getter
        io.require(target==getter['target'] and read(self,target,32)==getter['code'],'Tick getter identity/code changed')
        raw=number(self,service+getter['offset'],'i')
        label=(raw-result['label_remap_candidate'])&0xffffffff
        result.update(provider_tick_raw=raw,provider_member_offset=getter['offset'],
                      normalized_tick_readonly_candidate=label if label<0x80000000 else label-0x100000000,
                      tick_method_evaluated_by_reads_only=True)
        io.require(pointer(self,service_slot)==service and pointer(self,service)==vtable,
                   'Tick provider lifetime changed during read')
        io.require(pointer(self,engine+profile['global_rva']) == obj, 'Demo-player pointer changed')
        return result

    def local_player(self):
        profile = self.runtime_profile(); chunks = pointer(self,self.client+CHUNKS)
        chunk = pointer(self,chunks); rows = []
        for index in range(1,65):
            record = chunk+112*index; entity = number(self,record,'Q')
            if not entity:
                continue
            if pointer(self,entity) != self.client+profile['controller_vtable_rva']:
                continue
            if not number(self,entity+0x790,'B'):
                continue
            full = number(self,record+16,'I')
            io.require(resolve(self,chunks,full) == (entity,record), 'Local controller generation differs')
            pawn_handle = number(self,entity+0x6bc,'I'); pawn,_ = resolve(self,chunks,pawn_handle)
            rows.append(dict(controller=entity,controller_full_handle=full,pawn=pawn,pawn_full_handle=pawn_handle,
                             pawn_index=pawn_handle&0x7fff,pawn_wire_handle=projected_handle(pawn_handle)))
        io.require(len(rows) == 1,'One exact native local controller required')
        return rows[0]

    def observer_target(self, cached_local=None):
        if cached_local is None:
            local = self.local_player()
        else:
            local = cached_local; profile=self.runtime_profile()
            chunks=pointer(self,self.client+CHUNKS)
            controller,_=resolve(self,chunks,local['controller_full_handle'])
            pawn,_=resolve(self,chunks,local['pawn_full_handle'])
            io.require(controller==local['controller'] and pawn==local['pawn'] and
                       pointer(self,controller)==self.client+profile['controller_vtable_rva'] and
                       number(self,controller+0x790,'B') and
                       number(self,controller+0x6bc,'I')==local['pawn_full_handle'],
                       'Cached local observer lifetime changed')
        service = number(self,local['pawn']+0x1308,'Q')
        if not service:
            return dict(local=local,observer_services_present=False)
        mode = number(self,service+0x48,'B'); target = number(self,service+0x4c,'I')
        io.require(number(self,local['pawn']+0x1308,'Q')==service,'Observer service changed during read')
        return dict(local=local,observer_services_present=True,mode=mode,target_full_handle=target,
                    target_wire_handle=projected_handle(target) if 0 < target < 0xfffffffe else None)

    def object_pose(self, entity):
        scene = pointer(self, entity+0x330)
        io.require(pointer(self, scene+0x30) == entity, 'Scene owner differs')
        model = bone_order(self, scene)
        count = model['bone_count']; array = pointer(self, scene+0x1c0)
        raw = read(self, array, count*32)
        records = [list(struct.unpack_from('<8f', raw, i*32)) for i in range(count)]
        io.require(all(math.isfinite(v) for row in records for v in row), 'Nonfinite pose')
        # The hidden cache layout is still a candidate, independently checked by
        # model count/hierarchy and finite near-unit quaternions on every record.
        norms = [sum(v*v for v in row[4:8]) for row in records]
        io.require(all(.8 <= n <= 1.2 for n in norms), 'Bone quaternion layout/cache invalid')
        origin = list(struct.unpack('<3f', read(self, scene+0xc8, 12)))
        io.require(all(math.isfinite(x) and abs(x) < 100000 for x in origin), 'Invalid scene origin')
        return dict(entity=entity, scene=scene, scene_origin=origin, array=array, **model, records=records,
                    parent_scene=number(self, scene+0x38, 'Q'), parent_attachment=number(self, scene+0x100, 'h'),
                    dormant=bool(number(self, scene+0x103, 'B')))

    def bound_actor(self, index, expected_wire_handle):
        io.require(0 < index < 0x4000 and expected_wire_handle & 0x3fff == index, 'Exact source pawn handle required')
        chunks = pointer(self, self.client+CHUNKS)
        io.require(pointer(self, self.client+SYSTEM)+16 == chunks, 'Entity globals disagree')
        record = pointer(self, chunks+8*(index//512))+112*(index%512)
        full = number(self, record+16, 'I')
        io.require(full & 0x7fff == index and projected_handle(full) == expected_wire_handle, 'Native/source pawn generation differs')
        entity, _ = resolve(self, chunks, full)
        io.require(0 < number(self, entity+0x34c, 'i') <= 100 and number(self, entity+0x354, 'B') == 0, 'Selected source pawn is not alive')
        controller_handle = number(self, entity+0x14bc, 'I'); controller, _ = resolve(self, chunks, controller_handle)
        io.require(number(self, controller+0x92c, 'I') == full, 'Controller reverse handle differs')
        services = pointer(self, entity+0x12f0)
        weapon_handle = number(self, services+0x60, 'I'); weapon, _ = resolve(self, chunks, weapon_handle)
        io.require(number(self, weapon+0x520, 'I') == full, 'Active weapon owner differs')
        return dict(index=index, pawn_full_handle=full, source_wire_handle=expected_wire_handle,
                    health=number(self, entity+0x34c, 'i'), active_weapon_full_handle=weapon_handle,
                    active_weapon_wire_handle=projected_handle(weapon_handle), pawn_entity=entity, weapon_entity=weapon)

    def scene_model(self, scene, allowed_vtables):
        vtable = pointer(self, scene)
        owner = number(self, scene+0x30, 'Q')
        result = dict(scene=scene, scene_vtable=vtable, owner_entity=owner,
                      owner_entity_present=bool(owner),
                      parent_scene=number(self, scene+0x38, 'Q'), dormant=bool(number(self, scene+0x103, 'B')))
        if vtable not in allowed_vtables:
            result['model_read_refused'] = 'Scene vtable differs from the live bound pawn/weapon skeleton instances'
            return result
        binding = number(self, scene+0x1e0, 'Q')
        model = number(self, binding, 'Q') if binding else 0
        name_pointer = number(self, scene+0x1e8, 'Q')
        name = string(self, name_pointer) if name_pointer else None
        io.require(name is None or name.endswith('.vmdl'), 'Bounded model name required')
        io.require(not model or name is not None, 'Bound model has no model name')
        result.update(model_name=name, model_binding=binding, model_object=model,
                      resource_binding_present=bool(model),
                      model_bone_count=number(self, model+0x178, 'i') if model else None,
                      cached_bone_count=number(self, scene+0x1d4, 'H'),
                      mesh_group_mask=number(self, scene+0x348, 'Q'),
                      primary_scene_of_owner=number(self, owner+0x330, 'Q') == scene if owner else None)
        if owner:
            from .readonly_scene_owner_2000948_v1 import scene_owner
            result['owner_identity']=scene_owner(self,owner)
            if not hasattr(self,'_scene_render_fields'):
                self._scene_render_fields=(self.field('C_BaseEntity','m_fEffects'),
                    self.field('C_BaseEntity','m_bRenderWithViewModels'),self.field('CGameSceneNode','m_nParentAttachmentOrBone'))
            effects,viewmodels,attachment=self._scene_render_fields
            result.update(effects=number(self,owner+effects,'I'),render_with_viewmodels=bool(number(self,owner+viewmodels,'B')),
                          parent_attachment=number(self,scene+attachment,'h'))
        return result

    def static_model_entity(self, index, wire_handle, vtables):
        """Named-class static model observation; a missing binding is explicit."""
        io.require(0<index<0x4000 and wire_handle&0x3fff==index,'Exact source model entity required')
        chunks=pointer(self,self.client+CHUNKS)
        record=pointer(self,chunks+8*(index//512))+112*(index%512)
        full=number(self,record+16,'I');entity,_=resolve(self,chunks,full)
        io.require(full&0x7fff==index and projected_handle(full)==wire_handle and
                   pointer(self,entity)==self.client+vtables['entity'],'Static model class/generation differs')
        scene=pointer(self,entity+0x330)
        io.require(pointer(self,scene)==self.client+vtables['scene'] and pointer(self,scene+0x30)==entity,
                   f'Static skeleton scene class/owner differs: vtable_rva={pointer(self,scene)-self.client:#x}, '
                   f'expected={vtables["scene"]:#x}, owner_matches={pointer(self,scene+0x30)==entity}')
        name_ptr=number(self,scene+0x1e8,'Q');name=string(self,name_ptr) if name_ptr else None
        binding=number(self,scene+0x1e0,'Q');model=(number(self,binding,'Q') if binding else 0) or None
        count=number(self,model+0x178,'i') if model else None
        io.require(count is None or 0<=count<=256,'Bounded static model bone count required')
        return dict(index=index,source_wire_handle=wire_handle,full_handle=full,entity=entity,scene=scene,
                    model_name=name,model_binding=binding,model_object=model,model_bone_count=count,
                    resource_binding_present=model is not None,renderer_submission_qualified=False)

    def source_generation_presence(self,index,wire_handle):
        io.require(0<index<0x4000 and wire_handle&0x3fff==index,'Exact source entity index required')
        chunks=pointer(self,self.client+CHUNKS);chunk=number(self,chunks+8*(index//512),'Q')
        if not chunk:
            io.require(pointer(self,self.client+CHUNKS)==chunks,'Entity table changed during absence read')
            return dict(index=index,source_generation_present=False,chunk_present=False)
        record=chunk+112*(index%512);entity=number(self,record,'Q');full=number(self,record+16,'I')
        present=bool(entity and 0<full<0xfffffffe and full&0x7fff==index and projected_handle(full)==wire_handle)
        if present:io.require(resolve(self,chunks,full)==(entity,record),'Present entity backlink differs')
        io.require(number(self,record,'Q')==entity and number(self,record+16,'I')==full and
                   pointer(self,self.client+CHUNKS)==chunks,'Entity identity changed during absence read')
        return dict(index=index,source_generation_present=present,chunk_present=True,current_native_full_handle=full)

    def observer_model_entity(self,index,wire_handle,profile):
        """Only named, exact-profile observer skeleton instances are read."""
        from .readonly_scene_owner_2000948_v1 import object_rtti,scene_owner
        io.require(0<index<0x4000 and wire_handle&0x3fff==index,'Exact observer entity index required')
        chunks=pointer(self,self.client+CHUNKS);record=pointer(self,chunks+8*(index//512))+112*(index%512)
        full=number(self,record+16,'I');entity,_=resolve(self,chunks,full)
        identity=scene_owner(self,entity)
        io.require(projected_handle(full)==wire_handle and identity['rtti']['type_name']==profile['expected_type'] and
                   pointer(self,entity)==self.client+profile['vtables']['entity'],'Named observer entity differs')
        scene=pointer(self,entity+0x330);scene_type=object_rtti(self,scene)
        io.require(pointer(self,scene+0x30)==entity,'Observer scene owner backlink differs')
        io.require(scene_type['type_name']==profile['expected_scene_type'] and scene_type['type_name'] in
                   ('.?AVCSkeletonInstance@@','.?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@'),
                   'Unknown observer skeleton class')
        result=self.static_model_entity(index,wire_handle,profile['vtables'])
        result['scene_kind']='skeleton_instance'
        field=profile['effects_field'];slot=self.client+int(field['field_record_rva'],16)
        io.require(string(self,pointer(self,slot,1))=='m_fEffects' and number(self,slot+16,'I')==field['offset'],
                   'Loaded observer effects field differs')
        result.update(owner_identity=identity,scene_type=scene_type,parent_scene=number(self,scene+0x38,'Q'),
                      effects=number(self,entity+field['offset'],'I'))
        io.require(scene_owner(self,entity)==identity and pointer(self,entity+0x330)==scene,'Observer model identity changed')
        return result

    def scene_children(self, scene, allowed_vtables):
        rows = []; visited = {scene}; queue = [scene]
        for parent in queue:
            child = number(self, parent+0x40, 'Q')
            while child:
                io.require(len(visited) < 65 and child not in visited, 'Child scene limit/cycle')
                visited.add(child)
                row = self.scene_model(child, allowed_vtables)
                io.require(row['parent_scene'] == parent, 'Child scene parent backlink differs')
                rows.append(row); queue.append(child)
                child = number(self, child+0x48, 'Q')
        return rows

    def actor_scenes(self, index, expected_wire_handle):
        bound = self.bound_actor(index, expected_wire_handle)
        pawn_scene = pointer(self, bound['pawn_entity']+0x330)
        weapon_scene = pointer(self, bound['weapon_entity']+0x330)
        io.require(pointer(self, pawn_scene+0x30) == bound['pawn_entity'] and
                   pointer(self, weapon_scene+0x30) == bound['weapon_entity'], 'Bound scene owner differs')
        allowed = {pointer(self, pawn_scene), pointer(self, weapon_scene)}
        lo = self.client; hi = lo+self.modules['client.dll']['image_size']
        io.require(all(lo <= value < hi for value in allowed), 'Skeleton vtable outside current client')
        pawn=self.scene_model(pawn_scene, allowed);weapon=self.scene_model(weapon_scene, allowed)
        io.require(pawn.get('resource_binding_present') and weapon.get('resource_binding_present'),
                   'Primary pawn or active-weapon model is not bound')
        return dict(**bound, pawn=pawn, weapon=weapon,
                    pawn_children=self.scene_children(pawn_scene, allowed), weapon_children=self.scene_children(weapon_scene, allowed))

    def owned_model_inventory(self, actors):
        """Bounded structural owner-link candidates; not visibility/draw calls."""
        selected = [self.bound_actor(index, wire) for index, wire in actors.items()]
        owners = {row['pawn_full_handle']: row['index'] for row in selected}
        allowed = {pointer(self, pointer(self, row[role]+0x330)) for row in selected for role in ('pawn_entity', 'weapon_entity')}
        chunks = pointer(self, self.client+CHUNKS)
        rows = []; refused = 0; examined = 0
        for chunk_index in range(64):
            chunk = number(self, chunks+8*chunk_index, 'Q')
            if not chunk:
                continue
            for half in range(2):
                raw = read(self, chunk+half*256*112, 256*112)
                for local in range(256):
                    index = chunk_index*512+half*256+local
                    entity = struct.unpack_from('<Q', raw, local*112)[0]
                    full = struct.unpack_from('<I', raw, local*112+16)[0]
                    if not entity or not full or full >= 0xfffffffe or full & 0x7fff != index:
                        continue
                    examined += 1
                    try:
                        obj, record = resolve(self, chunks, full)
                        io.require(obj == entity, 'Entity changed across inventory')
                        owner = number(self, entity+0x520, 'I')
                        if owner not in owners:
                            continue
                        scene = pointer(self, entity+0x330)
                        io.require(pointer(self, scene+0x30) == entity, 'Owned attachment scene backlink differs')
                        model = self.scene_model(scene, allowed)
                        if model.get('owner_identity',{}).get('rtti',{}).get('type_name')=='.?AVC_CS2HudModelArms@@':
                            model['hud_scene_children']=self.scene_children(scene,allowed)
                        rows.append(dict(index=index, full_handle=full, pawn_index=owners[owner], owner_full_handle=owner,
                                         record=record, **model))
                    except (ValueError, OSError):
                        refused += 1
        return dict(rows=rows, records_examined=examined, refused_reads=refused, limit_records=32768,
                    owner_field_layout_candidate_only=True, renderer_submission_qualified=False)

    def actor_once(self, index, expected_wire_handle):
        bound = self.bound_actor(index, expected_wire_handle)
        entity, weapon = bound['pawn_entity'], bound['weapon_entity']
        try:
            pawn_pose = self.object_pose(entity)
        except ValueError as error:
            raise ValueError('pawn pose: '+str(error)) from error
        try:
            weapon_pose = self.object_pose(weapon)
        except ValueError as error:
            raise ValueError('weapon pose: '+str(error)) from error
        body = pointer(self, entity+0x30); graph = body+0x510
        graph_fields = {}
        for name, fmt in (('m_nAnimationAlgorithm', 'I'), ('m_nSecondarySkeletonMasterCount', 'i'),
                          ('m_nSerializePoseRecipeAG2ActiveSlot', 'I'), ('m_nSerializePoseRecipeVersionAG2', 'i')):
            graph_fields[name] = number(self, graph+self.field('CBaseAnimGraphController', name), fmt)
        return dict(**bound, pawn=pawn_pose, weapon=weapon_pose, graph_fields=graph_fields)

    def actor(self, index, expected_wire_handle):
        before = self.clock()
        first = self.actor_once(index, expected_wire_handle)
        second = self.actor_once(index, expected_wire_handle)
        after = self.clock()
        io.require(first == second and before['pointer'] == after['pointer'] and
                   before['tick_candidate'] == after['tick_candidate'], 'Transient pose/lifetime changed across paired reads')
        return dict(two_pass_equal=True, raw_clock=before, after_clock=after, **first,
                    native_clock_phase_qualified=False, renderer_submission_qualified=False)

    def reread_object_pose(self, prior):
        """Refresh pose arrays against previously validated model metadata."""
        entity=prior['entity']; scene=pointer(self,entity+0x330)
        io.require(scene==prior['scene'] and pointer(self,scene+0x30)==entity and
                   pointer(self,scene+0x1e0)==prior['model_binding'] and
                   pointer(self,prior['model_binding'])==prior['model_object'] and
                   number(self,prior['model_object']+0x178,'i')==prior['bone_count'] and
                   number(self,scene+0x1d4,'H')==prior['bone_count'],'Cached model identity/count changed')
        array=pointer(self,scene+0x1c0); count=prior['bone_count']
        raw=read(self,array,count*32)
        records=[list(struct.unpack_from('<8f',raw,i*32)) for i in range(count)]
        io.require(all(math.isfinite(v) for row in records for v in row) and
                   all(.8<=sum(v*v for v in row[4:8])<=1.2 for row in records),'Invalid fast pose records')
        io.require(pointer(self,scene+0x1c0)==array,'Pose array changed during read')
        return dict(prior,array=array,records=records,
                    scene_origin=list(struct.unpack('<3f',read(self,scene+0xc8,12))))

    def prime_held_switch(self, index, pawn_wire_handle, next_weapon):
        """Read the source-confirmed replacement's model metadata while playback is paused."""
        cached = self.actor_once(index, pawn_wire_handle)
        weapon_index = next_weapon & 0x3fff
        io.require(weapon_index and next_weapon != cached['active_weapon_wire_handle'],
                   'Distinct source replacement weapon required')
        chunks = pointer(self, self.client+CHUNKS)
        record = pointer(self, chunks+8*(weapon_index//512))+112*(weapon_index%512)
        full = number(self, record+16, 'I')
        io.require(full & 0x7fff == weapon_index and projected_handle(full) == next_weapon,
                   'Replacement native/source generation differs')
        entity, _ = resolve(self, chunks, full)
        scene = pointer(self, entity+0x330)
        owner = number(self, entity+0x520, 'I')
        io.require(pointer(self, scene+0x30) == entity, 'Replacement weapon scene owner differs')
        model = bone_order(self, scene)
        io.require(resolve(self, chunks, full) == (entity, record) and pointer(self, entity+0x330) == scene
                   and pointer(self, scene+0x30) == entity
                   and number(self, entity+0x520, 'I') == owner,
                   'Replacement weapon changed while reading metadata')
        cached['alternate_weapon'] = dict(full=full, pose=dict(entity=entity, scene=scene, **model))
        return cached, dict(weapon=next_weapon, model=model['model_name'], bone_order_sha256=model['bone_order_sha256'],
                            owned_by_pawn_when_observed=owner == cached['pawn_full_handle'])

    @staticmethod
    def cached_weapon_pose(cached, bound):
        if bound['active_weapon_full_handle'] == cached['active_weapon_full_handle']:
            pose = cached['weapon']
        else:
            alternate = cached.get('alternate_weapon')
            io.require(alternate is not None and bound['active_weapon_full_handle'] == alternate['full'],
                       'Cached actor or active-weapon lifetime changed')
            pose = alternate['pose']
        io.require(bound['weapon_entity'] == pose['entity'], 'Cached actor or active-weapon lifetime changed')
        return pose

    def fast_actor(self, cached):
        """Re-read poses using previously validated immutable model metadata.

        Full handles, owner links, scenes, model bindings/counts and array
        pointers are rechecked. A pre-observed weapon can reuse its validated
        model metadata when its exact generation becomes active.
        """
        fields = ('m_nAnimationAlgorithm','m_nSecondarySkeletonMasterCount',
                  'm_nSerializePoseRecipeAG2ActiveSlot','m_nSerializePoseRecipeVersionAG2')
        if not hasattr(self,'_graph_offsets'):
            self._graph_offsets = {name:self.field('CBaseAnimGraphController',name) for name in fields}

        def take():
            bound=self.bound_actor(cached['index'],cached['source_wire_handle'])
            io.require(all(bound[name]==cached[name] for name in ('pawn_full_handle','pawn_entity')),
                       'Cached actor or active-weapon lifetime changed')
            weapon = self.cached_weapon_pose(cached, bound)
            poses = dict(pawn=self.reread_object_pose(cached['pawn']), weapon=self.reread_object_pose(weapon))
            graph=pointer(self,bound['pawn_entity']+0x30)+0x510
            values={name:number(self,graph+self._graph_offsets[name],fmt) for name,fmt in
                    zip(fields,('I','i','I','i'))}
            return dict(**bound,**poses,graph_fields=values)

        before=self.clock();first=take();second=take();after=self.clock()
        io.require(first==second and before['pointer']==after['pointer'] and
                   before['frame_candidate']==after['frame_candidate'] and
                   before['tick_candidate']==after['tick_candidate'],'Fast pose/frame changed across paired reads')
        return dict(two_pass_equal=True,raw_clock=before,after_clock=after,metadata_reused=True,**first,
                    native_clock_phase_qualified=False,renderer_submission_qualified=False)

    def animation_state(self, actor):
        formats=dict(m_nAnimationAlgorithm='I',m_nSecondarySkeletonMasterCount='i',m_hSequence='I',
                     m_flSeqStartTime='f',m_flSeqFixedCycle='f',m_flPlaybackRate='f',
                     m_nSerializePoseRecipeVersionAG2='i',m_nServerGraphInstanceIteration='i',
                     m_nServerSerializationContextIteration='i')
        if not hasattr(self,'_animation_offsets'):
            self._animation_offsets={name:self.field('CBaseAnimGraphController',name) for name in formats}
            self._secondary_offset=self.field('CBaseAnimGraphController','m_vecSecondarySkeletons')
        result={}
        for role in ('pawn','weapon'):
            entity=actor[role+'_entity'];graph=pointer(self,entity+0x30)+0x510
            values={name:number(self,graph+self._animation_offsets[name],fmt) for name,fmt in formats.items()}
            header=read(self,graph+self._secondary_offset,24)
            length,pad,ptr,cap=struct.unpack('<IIQQ',header)
            values['secondary_header_hex']=header.hex()
            if pad==0 and length<=cap<=64 and (not length or ptr>=0x10000):
                values['secondary_u32_candidates']=list(struct.unpack('<'+str(length)+'I',read(self,ptr,length*4))) if length else []
            values['secondary_elements_semantics_qualified']=False
            result[role]=values
        return result

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
