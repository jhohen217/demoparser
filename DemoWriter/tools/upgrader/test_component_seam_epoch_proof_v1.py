import copy
import hashlib
import struct
import unittest

from .component_seam_epoch_proof_v1 import bind_rows


class ComponentSeamEpochTests(unittest.TestCase):
    def fixture(self):
        ref = dict(sha256='proof')
        field = dict(raw_hex=struct.pack('<f', 201/64).hex(), declaration=dict(
            schema_class='C_BaseEntity', field='m_flSimulationTime', offset=0x3b8, read_width_bytes=4))
        digest = hashlib.sha256(b'ABCD').hexdigest().upper()
        raw = dict(demo_label=10, client_tick=200, active_weapon_wire_handle=123, graph_fields=dict(
            _observed_recipe_wire=dict(data_hex=b'ABCD'.hex(), bytes=4, sha256=digest,
                version=2, active_slot=3, full_recipe_and_pose_bracket_equal=True),
            _simulation_time_primitive=dict(proof=ref, primitive_representation_qualified=True,
                                           type_name='float32', read_width_bytes=4),
            _component_epoch_candidates=dict(full_outer_bracket_equal=True,
                                            fields=dict(pawn={'m_flSimulationTime': field},
                                                        weapon={'m_flSimulationTime': field}))))
        epoch = dict(demo_label=10, client_tick=200, native_data_sha256=digest,
            native_version=2, native_active_slot=3, matched_packet_labels=[10],
            matched_packet_server_ticks=[200], offset_applied=0, native_active_wire_handle=123)
        state = dict(demo_label=10, recipe_packet_label=10, recipe_packet_server_tick=200,
            pawn_simulation_tick_candidate=201, weapon_simulation_tick_candidate=201,
            source_component_identity_matches=True, native_active_wire_handle=123,
            entity_packet_label_candidate=11)
        return dict(running_windows=[dict(rows=[raw])]), dict(rows=[epoch], accepted_frames=1, offset_fitted=False), \
            dict(rows=[state], accepted_frames=1, matching_frames=1, mismatching_frames=0,
                 offset_fitted=False, declared_server_interval=1/64), ref

    def test_live_identity_can_belong_to_a_different_packet_than_recipe(self):
        bindings = bind_rows(*self.fixture())
        self.assertEqual(bindings, [dict(body_packet_label=10, body_server_tick=200,
                                       component_packet_label=11, component_server_tick=201)])

    def test_offsets_recipe_changes_and_dropped_or_bad_samples_fail(self):
        for kind in ('offset', 'changed_recipe', 'dropped', 'identity'):
            native, epochs, states, proof = copy.deepcopy(self.fixture())
            if kind == 'offset':
                epochs['rows'][0]['matched_packet_labels'] = [11]
            elif kind == 'changed_recipe':
                native['running_windows'][0]['rows'][0]['graph_fields']['_observed_recipe_wire']['data_hex'] = '41424345'
            elif kind == 'dropped':
                states['rows'] = []
            else:
                states['rows'][0]['source_component_identity_matches'] = False
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                bind_rows(native, epochs, states, proof)


if __name__ == '__main__':
    unittest.main()
