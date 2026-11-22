import unittest
from fractions import Fraction

from .animtask_context_codec_2000943_v1 import decode
from .build_grounded_bank_phase_carry_v1 import (
    fade_prefixes, grounded_prefix, phase_byte_writes, ramped_rejoin_offsets, relaxed_offsets,
)
from .build_phase_carry_window_v1 import shifted
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .current_capture_2000938.destination_dockcase_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


class GroundedBankPhaseCarryTests(unittest.TestCase):
    def test_release_tracks_nested_unmasked_fades_and_rejects_a_retained_clock(self):
        samples = (
            ('94211c88706402a272560e',
             'ffbf01008cb8dfc8e67ea32e28f79b09450200fc0f8000403ac07f0000c58100'),
            ('b4211c887064c2a10ac8ce6149',
             '00c00100b2b9ef90e3beb32028f71d07b2010050281200e07f000000da01fe0300240e04'),
            ('3543382084234638a484634e0827a970163ba805e49e832502',
             '09c00100b2b97f91e3feb52028f72f07b201001cc328906611390004b20110fcc31c80800685220100fe070000a01de03f0000e140'),
            ('d4211c8810ce503865472e204ca76501',
             '0ac00100b201006014c0f3891c0004d90010fe610e80800345910000ff030000d00ef01f00807020'),
        )
        mapping = ResourceIndexMap(document(DEFAULT_PROFILE)[1])
        context = dict(mapping.context(2), recipe_version=2)
        recipes = []
        for topology, packed in samples:
            payload = bytes.fromhex(packed)
            recipes.append(read_recipe(dict(topology_hex=topology, payload_len=len(payload),
                                             **{f'b{i}': byte for i, byte in enumerate(payload)}), mapping))

        prefixes, fade = fade_prefixes(recipes, context)
        self.assertEqual([[field['raw'] for field in fields] for fields, _ in prefixes],
                         [[14318]*3, [15342]*3, [24558]*3])
        self.assertEqual(fade, [Fraction(235, 255), Fraction(56*116*235, 255**3)])
        with self.assertRaisesRegex(ValueError, 'still present'):
            fade_prefixes([*recipes[:-1], recipes[-2]], context)
        with self.assertRaisesRegex(ValueError, 'must fade'):
            fade_prefixes([*recipes[:2], recipes[-1]], context)

    def test_planted_fade_attenuates_valid_gait_prefix_below_breathing(self):
        samples = (
            ('b4211c887064c2a10ac8ce6149',
             'c4a00000b255305b58c1dc03f30a6602c60378a8790e00e07f0000006afafd0300680f04'),
            ('d4211c887064c2a10ac82e204ca76501',
             'c6a00000b255505b5841dd03f30a6a02c607b47c7a0e00e07f0030290af03f600000f1fcfe0100b00702'),
            ('b4211c887064c2a10ac8ce6149',
             'c9a00000b255805b5801de03f30a7002c6070ebd7b0e00e07f0000007ef9fd0300540f04'),
            ('d31010e25406',
             'caa00000c6072c3d0700f03f00feff9efcfe0100aa0702'),
        )
        mapping = ResourceIndexMap(document(DEFAULT_PROFILE)[1])
        context = dict(mapping.context(2), recipe_version=2)
        recipes = []
        for topology, packed in samples:
            payload = bytes.fromhex(packed)
            recipes.append(read_recipe(dict(topology_hex=topology, payload_len=len(payload),
                                             **{f'b{i}': byte for i, byte in enumerate(payload)}), mapping))
        prefixes, contributions = fade_prefixes(recipes, context)
        self.assertEqual(contributions, [Fraction(149, 255), Fraction(96, 255), Fraction(16, 255)])
        self.assertEqual([[field['raw'] for field in fields] for fields, _ in prefixes],
                         [[52245]*3, [54293]*3, [57365]*3])

    def test_sparse_publication_restores_previously_changed_byte(self):
        original = bytes([138, 4])
        writes, changed = phase_byte_writes(original, bytes([10, 4]), set())
        self.assertEqual(writes, [(0, 10)])
        self.assertEqual(changed, {0})
        writes, changed = phase_byte_writes(original, original, changed)
        self.assertEqual(writes, [(0, 138)])
        self.assertEqual(changed, set())
        self.assertEqual(phase_byte_writes(b'\x01', b'\x01', {2}), ([], set()))

    def test_relaxation_keeps_cyclic_cadence_and_rejoins_recorded_phase(self):
        phases = [(60000+1280*i) % 65536 for i in range(60)]
        for correction in (11367, -11367):
            with self.subTest(correction=correction):
                offsets, horizon = relaxed_offsets(phases, correction % 65536)
                self.assertEqual(horizon, 51152)
                self.assertEqual(offsets[0], correction)
                self.assertEqual(offsets[41:], [0]*19)
                self.assertTrue(all(abs(a) >= abs(b) for a, b in zip(offsets, offsets[1:])))
                self.assertTrue(all(abs(b-a) <= 427 for a, b in zip(offsets, offsets[1:])))
                rendered = [(phase+offset) % 65536 for phase, offset in zip(phases, offsets, strict=True)]
                self.assertTrue(all(853 <= (b-a) % 65536 <= 1707 for a, b in zip(rendered, rendered[1:])))

    def test_relaxation_refuses_a_second_restart_inside_the_window(self):
        with self.assertRaisesRegex(ValueError, 'advancing recorded phase'):
            relaxed_offsets([1024, 2048, 1024], 11367)

    def test_ramped_rejoin_lands_at_zero_before_the_action_within_cadence(self):
        phases = [(60000+1300*i) % 65536 for i in range(73)]
        for offset in (20696, -20696):
            with self.subTest(offset=offset):
                samples, distance = ramped_rejoin_offsets(phases, offset, 4)
                self.assertEqual(distance, 93600)
                self.assertEqual((samples[0], samples[-1]), (offset, 0))
                self.assertTrue(all(abs(b-a) <= 325 for a, b in zip(samples, samples[1:])))
                self.assertTrue(all(abs(a) >= abs(b) for a, b in zip(samples, samples[1:])))
                self.assertLess(abs(samples[1]-samples[0]), abs(samples[20]-samples[19]))
                self.assertLess(abs(samples[-1]-samples[-2]), abs(samples[20]-samples[19]))
        with self.assertRaisesRegex(ValueError, 'exceeds the cadence bound'):
            ramped_rejoin_offsets(phases[:55], 20696, 4)

    def test_lower_cadence_bound_needs_more_phase_travel(self):
        phases = [(60000+1280*i) % 65536 for i in range(110)]
        earlier, fast_horizon = relaxed_offsets(phases, -17691)
        later, slow_horizon = relaxed_offsets(phases, -17691, 5)
        self.assertEqual((fast_horizon, slow_horizon), (79610, 132683))
        self.assertEqual(earlier[0], later[0])
        self.assertGreater(later.index(0), earlier.index(0))
        self.assertTrue(all(abs(b-a) <= 256 for a, b in zip(later, later[1:])))

    def test_hold_preserves_recorded_cadence_then_replays_the_bounded_release(self):
        phases = [(60000 + 1024*i) % 65536 for i in range(120)]
        hold_ticks = 29
        release, horizon = relaxed_offsets(phases[hold_ticks:],20114)
        held, held_horizon = relaxed_offsets(phases,20114,hold_ticks=hold_ticks)
        self.assertEqual(held_horizon,horizon)
        self.assertEqual(held,[20114]*hold_ticks+release)
        self.assertEqual(held[-1],0)
        with self.assertRaises(ValueError):
            relaxed_offsets(phases,20114,hold_ticks=len(phases))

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
