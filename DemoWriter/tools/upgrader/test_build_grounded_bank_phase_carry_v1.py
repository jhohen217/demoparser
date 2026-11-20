import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_grounded_bank_phase_carry_v1 import grounded_prefix
from .build_phase_carry_window_v1 import shifted
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .current_capture_2000938.destination_dockcase_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


class GroundedBankPhaseCarryTests(unittest.TestCase):
    def test_carry_survives_three_to_two_to_three_sampler_change(self):
        samples = (
            ('b4211c88706402a20acace6149',
             'e9c70200166cbe04b5f902218acd9757cf0100fc0f80ebfeff99060011249adf3f0080fc40'),
            ('94211c88806482a272560e',
             'eac70200513cd458f05083e5390080ff0170ddff3fce00a8a744f3fb0700901f08'),
            ('b4211c88706402a20acace6149',
             'ebc7020016a0e90485a6c3210a349d3fcf0100fc0f80ebfeff49064044e68adf3f0040fc40'),
        )
        mapping = ResourceIndexMap(document(DEFAULT_PROFILE)[1])
        context = dict(mapping.context(2), recipe_version=2)
        for (topology, data), count in zip(samples, (3, 2, 3), strict=True):
            with self.subTest(sampler_count=count):
                payload = bytes.fromhex(data)
                parsed, clips = read_recipe(
                    dict(topology_hex=topology, payload_len=len(payload),
                         **{f'b{i}': value for i, value in enumerate(payload)}), mapping)
                selected, roles = grounded_prefix(parsed, clips, context)
                self.assertEqual(len(selected), count)
                self.assertEqual({bank for _, bank in roles}, {'rifle'})
                expected = {key: field['raw'] for key, field in parsed[3].items()}
                expected.update({field['name']: (field['raw']+11367) % 65536 for field in selected})
                result, _ = shifted(parsed, selected, 11367, context)
                decoded = decode(parsed[0], result, context)['payload']
                self.assertEqual({field['name']: field['raw'] for field in decoded['fields']}, expected)
