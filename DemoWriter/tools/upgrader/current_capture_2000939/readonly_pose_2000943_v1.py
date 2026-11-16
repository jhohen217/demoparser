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


CLIENT_SHA = '99A6720B29D8B477D55F0A2D7FD4333B5DF13F354BA723804E996BEAD1231AA8'
ENGINE_SHA = 'DCB5FE13F60F0DB9FAA365C7B48C3CA107CE56783748BF9ED9CA41FD892AF63C'
REPORT_SHA = 'CA533E75CC544E9E8BD8DBBB6514E21FAA12132115314BD5E6369C5A1BAD06A9'
SYSTEM = 0x23a99b0
CHUNKS = 0x235db70
CLOCK = 0x2221ab8


def projected_handle(full):
    """Native handles have 15 index bits; recorded handles use 14/10."""
    io.require(type(full) is int and 0 < full < 0xfffffffe, 'Actual native handle required')
    return (full & 0x3fff) | (((full >> 15) & 0x3ff) << 14)


class ModuleInfo(C.Structure):
    _fields_ = [('base', C.c_void_p), ('size', W.DWORD), ('entry', C.c_void_p)]


class OwnedReader:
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
            self.report_ref, self.profile = io.document(io.SCRATCH/'readonly-pose-candidates-2000943-v1.json')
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
        modules = (W.HMODULE*2048)(); needed = W.DWORD()
        io.require(self.kernel.K32EnumProcessModulesEx(self.handle, modules, C.sizeof(modules), C.byref(needed), 3)
                   and needed.value <= C.sizeof(modules), 'Bounded module list unavailable')
        result = {}
        for module in modules[:needed.value//C.sizeof(W.HMODULE)]:
            name = C.create_unicode_buffer(32768)
            io.require(self.kernel.K32GetModuleFileNameExW(self.handle, module, name, len(name)), 'Loaded module path unavailable')
            path = Path(name.value)
            if path.name.lower() not in ('client.dll', 'engine2.dll'):
                continue
            info = ModuleInfo()
            io.require(self.kernel.K32GetModuleInformation(self.handle, module, C.byref(info), C.sizeof(info)), 'Module extent unavailable')
            ref = io.pin(path)
            io.require(path.name.lower() not in result, 'Duplicate target module')
            result[path.name.lower()] = dict(base=info.base, image_size=info.size, **ref)
        expected = {'client.dll': (io.GAME/'csgo/bin/win64/client.dll', CLIENT_SHA),
                    'engine2.dll': (io.GAME/'bin/win64/engine2.dll', ENGINE_SHA)}
        for name, (path, digest) in expected.items():
            io.require(name in result and Path(result[name]['path']).resolve() == path.resolve()
                       and result[name]['sha256'] == digest, 'Current loaded module differs: '+name)
        return result

    def field(self, cls, name):
        rows = [r for r in self.profile['schemas'][cls]['fields'] if r['name'] == name]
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
            rva = 0x15b1d5f
            io.require(read(self, self.client+rva, 28) == pe.get_data(rva, 28), 'Loaded entity witness differs')
        finally:
            pe.close()
        io.require(self.profile['clock_votes'] == {'0x2221ab8': 16} and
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
        binding = pointer(self, scene+0x1e0); model = pointer(self, binding)
        name = string(self, pointer(self, scene+0x1e8, 1))
        io.require(name.endswith('.vmdl'), 'Bounded model name required')
        result.update(model_name=name, model_binding=binding, model_object=model,
                      model_bone_count=number(self, model+0x178, 'i'),
                      cached_bone_count=number(self, scene+0x1d4, 'H'),
                      mesh_group_mask=number(self, scene+0x348, 'Q'),
                      primary_scene_of_owner=number(self, owner+0x330, 'Q') == scene if owner else None)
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
        return dict(**bound, pawn=self.scene_model(pawn_scene, allowed), weapon=self.scene_model(weapon_scene, allowed),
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

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
