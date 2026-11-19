"""Observe the separate scene-transform ring in the same complete pose bracket."""
from pathlib import Path
import struct

from .readonly_combined_pose_phase_2000946_v3 import CombinedReader as PreviousReader, PROFILES
from .readonly_qangle_history_2000946_v1 import layout
from .readonly_body_pose_history_2000946_v4 import phase
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer


def entries(header, raw):
    info = layout(header)
    io.require(len(raw) == info['capacity']*(8+96), 'Whole bounded scene-transform history required')
    result = []
    for index in range(info['count']):
        physical = info['head']+index
        if physical >= info['capacity']:
            physical -= info['capacity']
        io.require(0 <= physical < info['capacity'], 'Scene ring index outside native capacity')
        record = raw[physical*8:physical*8+8]
        tick, slot, flags = struct.unpack('<ihH', record)
        io.require(0 <= slot < info['capacity'], 'Scene transform slot outside capacity')
        offset = info['capacity']*8+slot*96
        value = raw[offset:offset+96]
        result.append(dict(logical_index=index, physical_index=physical, tick=tick,
            seconds=tick/64, value_slot=slot, flags=flags, record_hex=record.hex(), value_hex=value.hex()))
    return result


class CombinedReader(PreviousReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.scene_history_ref, self.scene_history_profile = io.document(
                Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v1.json')
            p = self.scene_history_profile
            io.require(self.scene_history_ref['sha256'] == '682053831BF08C2B2C91D71FE695D3D439D0A580A0B3F2CCC74ACA3DA7106DFC' and
                       p['producer'] == io.pin(p['producer']['path']) and
                       p['client']['sha256'] == self.modules['client.dll']['sha256'],
                       'Current scene-history static proof required')
            for span in p['witnesses']:
                raw = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(raw)) == raw,
                           'Loaded scene-history code differs')
        except BaseException:
            self.close()
            raise

    def _scene_history(self, actor):
        p = self.scene_history_profile
        scene = actor['pawn']['scene']
        variable = pointer(self, scene+p['interpolator_in_scene'])
        header = read(self, variable, p['interpolator_bytes'])
        io.require(struct.unpack_from('<Q', header)[0] == self.client+p['vtable'] and
                   struct.unpack_from('<Q', header, p['owner_in_interpolator'])[0] == scene and
                   struct.unpack_from('<Q', header, 0x28)[0] == scene and
                   struct.unpack_from('<Q', header, 0x30)[0] == self.client+p['source_callback'] and
                   struct.unpack_from('<Q', header, 0x38)[0] == scene and
                   struct.unpack_from('<Q', header, 0x40)[0] == self.client+p['apply_callback'],
                   'Actual scene-transform owner and snapshot callbacks required')
        mode = phase(header[0x12])
        contexts = struct.unpack_from('<Q', header, p['contexts_in_interpolator'])[0]
        context = contexts+mode*p['context_stride']
        ring = read(self, context, p['context_header_bytes'])
        info = layout(ring)
        count = info['capacity']*(8+p['history_value_stride'])
        info = dict(info, bytes=count, value_stride=p['history_value_stride'])
        raw = read(self, info['data'], count) if count else b''
        values = entries(ring, raw)
        output_pointer = struct.unpack_from('<Q', header, p['output_pointer_in_interpolator'])[0]
        output = read(self, output_pointer, p['history_value_stride'])
        local = read(self, scene+p['local_rotation_in_scene'], 12)
        absolute = read(self, scene+p['absolute_rotation_in_scene'], 12)
        second = read(self, info['data'], count) if count else b''
        io.require(read(self, variable, len(header)) == header and read(self, context, len(ring)) == ring and
                   entries(ring, second) == values and read(self, output_pointer, len(output)) == output and
                   read(self, scene+p['local_rotation_in_scene'], 12) == local and
                   read(self, scene+p['absolute_rotation_in_scene'], 12) == absolute,
                   'Scene-transform ring/output/angles changed across paired reads')
        return dict(profile=self.scene_history_ref, interpolator=variable, header_hex=header.hex(),
            mode=mode, context=context, context_header_hex=ring.hex(), layout=info,
            history_value_stride=96, entries=values, output_hex=output.hex(),
            scene_local_rotation=list(struct.unpack('<3f', local)),
            scene_absolute_rotation=list(struct.unpack('<3f', absolute)),
            active_entries_two_pass_equal=True, unused_storage_retained=False,
            body_pose_ring_used_as_scene_history=False, replay_qualified=False)

    def _body_history(self, actor):
        result = super()._body_history(actor)
        result['scene_transform_history'] = self._scene_history(actor)
        return result
