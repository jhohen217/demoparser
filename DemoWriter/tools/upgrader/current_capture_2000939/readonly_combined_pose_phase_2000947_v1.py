"""Pair the verified body sampler and procedural eye-history inputs.

This observer extends the light recipe/component/prediction bracket. It does
not scan runtime task vectors, call native methods or infer a fixed packet lag.
"""
import math
from pathlib import Path
import struct

from .readonly_body_pose_history_2000947_v4 import HistoryReader as BodyReader
from .procedural_eye_inputs_2000947_v1 import EyeImplementation
from .qangle_history_records_2000947_v1 import layout, entries
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer, number
from ..readonly_pose_metrics_v1 import unit, conjugate, rotate


PROFILES = (
    ('procedural_eye_2000947_v1.json', '86D53AEA7CF7BC6CD7939D9AA9C4B0D12A273F15261059BE9361D33048FA8CAE'),
    ('qangle_history_2000947_v1.json', '02A84B2A11CD237C4AABBF9F1A338A5D347C5D95EABDBB3E66BA184ECDBAC01A'),
    ('qangle_history_2000947_v2.json', 'C195D36E132BAD44DDEEC6C281518321FFC97B5361FDBFCAF048FC15F4887D5B'),
    ('qangle_history_2000947_v3.json', 'AF1500FDF8CB1402B03D78D88F80E37E911FD6A57BA77A803A27A600719DD15D'),
    ('qangle_history_2000947_v4.json', '909D0BF7E80F87FDD71B1A8D756AC85365B5CA5CE49F55385381EC22759EBAD0'),
)


def root_relative(eye, root):
    inverse = conjugate(unit(root[4:8]))
    expected = eye['geometry']['expected_world_target']
    return dict(physical_root_raw8f=root,
        predicted_root_relative_target=rotate(inverse, [expected[i]-root[i] for i in range(3)]),
        observed_root_relative_target=rotate(inverse, [eye['target_position'][i]-root[i] for i in range(3)]),
        parent_and_root_are_observed_bones=True, source_pose_accuracy_qualified=False)


class CombinedReader(BodyReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            loaded = []
            for name, sha in PROFILES:
                ref, profile = io.document(Path(__file__).parents[1]/'profiles'/name)
                io.require(ref['sha256'] == sha and profile['client']['sha256'] == self.modules['client.dll']['sha256'],
                           'Exact current combined eye/body profile required')
                loaded.append((ref, profile))
            self.procedural_eye_ref, self.procedural_eye_profile = loaded[0]
            self.eye_history_refs = [r for r,p in loaded[1:]]
            self.eye_history_profile = loaded[-1][1]
            for p in (self.procedural_eye_profile, self.eye_history_profile):
                for span in p['witnesses']:
                    raw = bytes.fromhex(span['bytes'])
                    io.require(read(self, self.client+int(span['rva'], 16), len(raw)) == raw,
                               'Loaded combined-phase eye input code differs')
            p = self.procedural_eye_profile
            io.require(pointer(self, self.client+p['pawn_vtable']+0x570) == self.client+p['getter'] and
                       number(self, self.client+p['globals']['radius'], 'f') == p['radius'],
                       'Actual eye getter and radius required')
        except BaseException:
            self.close()
            raise

    def _combined_eye(self, actor):
        eye = EyeImplementation._procedural_eye(self, actor)
        eye.update(root_relative(eye, actor['pawn']['records'][0]))
        p = self.eye_history_profile
        interpolator = actor['pawn_entity']+self.procedural_eye_profile['eye_field']['offset']+p['interpolator_in_network']
        io.require(pointer(self, interpolator) == self.client+p['vtable'], 'Actual concrete QAngle history required')
        mode = eye['sample_mode']
        h = dict(profile=self.eye_history_refs[0], interpolator=interpolator, mode=mode, available=False,
                 delay_profile=self.eye_history_refs[1], edge_profile=self.eye_history_refs[2],
                 qangle_branch_profile=self.eye_history_refs[3])
        before = read(self, self.client+p['delay_bypass_global'], 1)
        extrapolation = read(self, self.client+p['extrapolation_global'], 1)
        hermite = read(self, self.client+p['hermite_global'], 1)
        if mode is not None:
            contexts = pointer(self, interpolator+p['contexts_in_interpolator'])
            context = contexts+mode*p['mode_context_stride']
            header = read(self, context, p['header_bytes'])
            info = layout(header)
            raw = read(self, info['data'], info['bytes']) if info['bytes'] else b''
            values = entries(header, raw)
            second = read(self, info['data'], info['bytes']) if info['bytes'] else b''
            io.require(read(self, context, len(header)) == header and entries(header, second) == values and
                       pointer(self, interpolator+p['contexts_in_interpolator']) == contexts,
                       'Combined active eye history changed across paired reads')
            h.update(available=True, contexts=contexts, context=context, header_hex=header.hex(), layout=info,
                     entries=values, active_entries_two_pass_equal=True, unused_storage_retained=False,
                     source_time_correspondence_qualified=False)
        io.require(read(self, self.client+p['delay_bypass_global'], 1) == before and
                   read(self, self.client+p['extrapolation_global'], 1) == extrapolation and
                   read(self, self.client+p['hermite_global'], 1) == hermite,
                   'Combined eye interpolation controls changed across paired reads')
        h.update(delay_bypass_raw=before[0], delay_bypassed=before[0] != 0,
                 extrapolation_enabled_raw=extrapolation[0], hermite_enabled_raw=hermite[0])
        eye['history'] = h
        return eye

    def _body_history(self, actor):
        result = super()._body_history(actor)
        result['procedural_eye'] = self._combined_eye(actor)
        result['body_and_eye_observed_in_same_recipe_pose_bracket'] = True
        return result
