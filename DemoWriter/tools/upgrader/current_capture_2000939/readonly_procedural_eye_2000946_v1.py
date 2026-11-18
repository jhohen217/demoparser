"""Read the existing native eye-angle cache; never invoke its mutating getter."""
import math
from pathlib import Path
import struct

from .readonly_task_pose_transfer_2000946_v1 import TransferReader
from .readonly_runtime_aim_tasks_2000946_v4 import RuntimeTaskReader as StatusReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, number, pointer

PROFILE = Path(__file__).parents[1]/'profiles/procedural_eye_2000946_v1.json'
PROFILE_SHA = '40F9B14BC1983157DDC1D628197843B96AAFD534F3083812093740B37A81F678'


def sample_mode(selector, slot, flags, enabled):
    if not enabled:
        return None
    if selector == -1:
        mode = 0
    elif selector == 0:
        mode = 0 if slot == 1 else (1 if flags & 0x20 else None)
    elif selector == 1:
        mode = 1 if slot == 1 else None
    else:
        return None
    return 0 if mode == 1 and not flags & 0x20 else mode


def eye_geometry(angles, parent, target, radius):
    pitch, yaw = (math.radians(v) for v in angles[:2])
    direction = [math.cos(pitch)*math.cos(yaw), math.cos(pitch)*math.sin(yaw), -math.sin(pitch)]
    actual = [b-a for a, b in zip(parent, target)]
    predicted = [a+radius*d for a, d in zip(parent, direction)]
    return dict(actual_parent_to_target=actual, expected_world_target=predicted,
                actual_radius=math.sqrt(sum(v*v for v in actual)),
                position_error=math.sqrt(sum((a-b)**2 for a, b in zip(target, predicted))))


class ProceduralEyeReader(TransferReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.procedural_eye_ref, self.procedural_eye_profile = io.document(PROFILE)
            p = self.procedural_eye_profile
            io.require(self.procedural_eye_ref['sha256'] == PROFILE_SHA and
                       self.modules['client.dll']['sha256'] == p['client']['sha256'],
                       'Exact current procedural eye profile required')
            for span in p['witnesses']:
                raw = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(raw)) == raw,
                           'Loaded procedural eye code differs')
            io.require(pointer(self, self.client+p['pawn_vtable']+0x570) == self.client+p['getter'] and
                       number(self, self.client+p['globals']['radius'], 'f') == p['radius'],
                       'Exact loaded eye getter and radius required')
        except BaseException:
            self.close()
            raise

    def _procedural_eye(self, actor):
        p = self.procedural_eye_profile
        entity = actor['pawn_entity']
        io.require(pointer(self, entity) == self.client+p['pawn_vtable'] and
                   number(self, entity+self.predictable_offset, 'B') == 0 and
                   number(self, entity+p['secondary_prediction_flag'], 'B') == 0,
                   'Actual nonpredicted network eye-angle getter branch required')
        raw = read(self, entity+p['eye_field']['offset'], p['network_bytes'])
        flags = raw[p['flags_in_network']]
        globals_ = p['globals']
        selector = number(self, self.client+globals_['selector'], 'i')
        slot = number(self, self.client+globals_['slot'], 'i')
        times_raw = read(self, self.client+globals_['times'], 8)
        times = list(struct.unpack('<2f', times_raw))
        mode = sample_mode(selector, slot, flags, raw[p['sampling_enabled_in_network']])
        offset = 0 if mode is None else p['cached_angles_in_network'][mode]
        angles = list(struct.unpack_from('<3f', raw, offset))
        io.require(all(math.isfinite(x) and abs(x) <= 720 for x in angles), 'Finite existing native eye angles required')
        cached_times = list(struct.unpack_from('<2f', raw, p['cached_times_in_network']))
        wanted_time = times[flags >> 7]
        sentinel = number(self, self.client+globals_['sampler_sentinel'], 'f')
        current = mode is None or wanted_time != sentinel and cached_times[mode] == wanted_time
        body_raw = read(self, actor['pawn']['scene']+0xd4, 12)
        names = actor['pawn']['names']
        eye = names.index('eye_target')
        parent = actor['pawn']['parents'][eye]
        io.require(0 <= parent < len(names), 'Actual procedural target parent required')
        target_pos = actor['pawn']['records'][eye][:3]
        parent_pos = actor['pawn']['records'][parent][:3]
        return dict(profile=self.procedural_eye_ref, raw_network_hex=raw.hex(), selector=selector, slot=slot,
                    flags=flags, sample_mode=mode, sample_times_raw_hex=times_raw.hex(),
                    cached_times=[v if math.isfinite(v) else None for v in cached_times],
                    requested_time=wanted_time if math.isfinite(wanted_time) else None,
                    selected_angles=angles, selected_cache_time_matches_requested=current,
                    direct_network_angles=list(struct.unpack_from('<3f', raw)),
                    body_abs_angles=list(struct.unpack('<3f', body_raw)), parent_name=names[parent],
                    parent_position=parent_pos, target_position=target_pos,
                    geometry=eye_geometry(angles, parent_pos, target_pos, p['radius']),
                    getter_called=False, physical_cache_epoch_qualified=False)

    def _runtime_state(self, actor):
        # Keep the full prior pose/recipe/status bracket, avoiding the heavier
        # three-buffer diagnostic's reads on every running observation.
        state = StatusReader._runtime_state(self, actor)
        state['transfer_profile'] = self.transfer_ref
        state['actual_aim_factory'] = self._aim_factory(state)
        state['procedural_eye'] = self._procedural_eye(actor)
        return state
