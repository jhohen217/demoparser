import unittest

from tools import replace_instancebaseline as wire

from .build_awp_mesh_baseline_trial_v1 import replace_values, value_bits


class AwpMeshBaselineTrialTests(unittest.TestCase):
    def test_mesh_value_positions_are_derived_from_decoded_fields(self):
        anchor = b'\xd9\x8b\x80\xa2\xc3\x81\xa9\xe0\x77'
        rows = [
            dict(path=[2], name='CWeaponAWP.m_hOwnerEntity', value='U32(2)', bits='02', bit_length=8),
            dict(path=[4, 16], name='CWeaponAWP.m_hModel', value='U64(1)', bits=anchor.hex(), bit_length=72),
            dict(path=[4, 23], name='CWeaponAWP.m_MeshGroupMask', value='U64(2)', bits='02', bit_length=8),
            dict(path=[4, 24, 0], name='CWeaponAWP.m_nBodyGroupChoices', value='I32(1)', bits='02', bit_length=8),
        ]
        def packet(mask_and_choice):
            bits = wire.bitarray('101', endian='little')
            bits.extend(value_bits(b'\x02'+anchor+mask_and_choice))
            return bits.tobytes()
        chosen = {(4, 23): ('U64(2)', 'U64(1)', b'\x01'), (4, 24, 0): ('I32(1)', 'I32(0)', b'\x00')}
        target, decoded = replace_values(packet(b'\x02\x02'), rows, chosen)
        self.assertEqual(target, packet(b'\x01\x00'))
        self.assertEqual([row['value'] for row in decoded], ['U32(2)', 'U64(1)', 'U64(1)', 'I32(0)'])
        with self.assertRaisesRegex(ValueError, 'offset differs'):
            replace_values(packet(b'\x03\x02'), rows, chosen)
