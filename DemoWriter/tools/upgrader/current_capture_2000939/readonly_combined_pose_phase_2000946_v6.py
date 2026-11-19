"""Retain both real scene histories without treating a reset tag as a phase."""
from pathlib import Path
import struct

from .readonly_combined_pose_phase_2000946_v4 import CombinedReader as PreviousReader, entries, PROFILES
from .readonly_qangle_history_2000946_v1 import layout
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer


def selector(raw):
    result = raw & 7
    return result-8 if result & 4 else result


class CombinedReader(PreviousReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.scene_reset_ref, self.scene_reset_profile = io.document(
                Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v3.json')
            p = self.scene_reset_profile
            io.require(self.scene_reset_ref['sha256'] == '8DABB7E7154E65417F4CF866C872A724E41D8539B25F06E6011B0E133BE9F5F3' and
                       p['producer'] == io.pin(p['producer']['path']) and
                       p['original_profile'] == self.scene_history_ref and
                       p['client']['sha256'] == self.modules['client.dll']['sha256'],
                       'Bound current scene reset profile required')
            for witness in p['witnesses']:
                raw = bytes.fromhex(witness['bytes'])
                io.require(read(self, self.client+int(witness['rva'], 16), len(raw)) == raw,
                           'Loaded scene reset witness differs')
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
                   struct.unpack_from('<QQQQ', header, 0x28) ==
                   (scene, self.client+p['source_callback'], scene, self.client+p['apply_callback']),
                   'Actual scene owner and snapshot callbacks required')
        contexts = struct.unpack_from('<Q', header, p['contexts_in_interpolator'])[0]
        histories, retained = [], []
        for mode in range(2 if header[0x10] & self.scene_reset_profile['secondary_history_flag'] else 1):
            context = contexts+mode*p['context_stride']
            ring = read(self, context, p['context_header_bytes'])
            info = layout(ring)
            size = info['capacity']*(8+p['history_value_stride'])
            raw = read(self, info['data'], size) if size else b''
            values = entries(ring, raw)
            second = read(self, info['data'], size) if size else b''
            io.require(entries(ring, second) == values, 'Active scene history changed across paired reads')
            retained.append((context, ring))
            histories.append(dict(mode=mode, context=context, context_header_hex=ring.hex(),
                layout=dict(info, bytes=size, value_stride=96), entries=values))
        output_pointer = struct.unpack_from('<Q', header, p['output_pointer_in_interpolator'])[0]
        output = read(self, output_pointer, p['history_value_stride'])
        local = read(self, scene+p['local_rotation_in_scene'], 12)
        absolute = read(self, scene+p['absolute_rotation_in_scene'], 12)
        retained.extend([(variable, header), (output_pointer, output),
                         (scene+p['local_rotation_in_scene'], local),
                         (scene+p['absolute_rotation_in_scene'], absolute)])
        io.require(pointer(self, scene+p['interpolator_in_scene']) == variable and
                   all(read(self, address, len(raw)) == raw for address, raw in retained),
                   'Scene histories/output/angles changed across paired reads')
        return dict(profile=self.scene_history_ref, reset_profile=self.scene_reset_ref,
            interpolator=variable, header_hex=header.hex(), selector_raw=header[0x12],
            selector_signed=selector(header[0x12]), selector_from_original_paired_header=True,
            histories=histories, output_hex=output.hex(),
            scene_local_rotation=list(struct.unpack('<3f', local)),
            scene_absolute_rotation=list(struct.unpack('<3f', absolute)),
            active_entries_two_pass_equal=True, unused_storage_retained=False,
            body_pose_ring_used_as_scene_history=False, selector_is_unconditionally_phase_minus_one=False,
            reset_call_observed=False, replay_qualified=False)
