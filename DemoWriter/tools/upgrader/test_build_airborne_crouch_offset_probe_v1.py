import unittest
from unittest.mock import patch

from . import build_airborne_crouch_offset_probe_v1 as offset


class AirborneCrouchOffsetTests(unittest.TestCase):
    def test_fade_requires_agreement_and_zero_restore(self):
        offsets = [
            offset.scalar_value(f'F32({value})')
            for value in (-7.586403, -6.180069, -4.7737274, -3.3673935, -1.9610596, -0.554718, 0.0)
        ]
        self.assertEqual(offset.common_fade([offsets, offsets.copy()]), offsets)
        for other in (offsets[:-1], [*offsets[:-1], -0.1], [*offsets[:2], -7.0, *offsets[3:]]):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, 'monotonically to zero'):
                offset.common_fade([other, other])
        with self.assertRaisesRegex(ValueError, 'must agree'):
            offset.common_fade([offsets, [*offsets[:-2], -0.5, 0.0]])

    @patch.object(offset.subprocess, 'check_output')
    def test_preserves_other_entity_root_writes_and_recipe_fields(self, export):
        base = 'CCSPlayerPawn.CBodyComponentBaseAnimGraph.'
        target = f'entity 143 {base}m_flRootBoneOffset_z F32(-7.586403)   path [9, 18] bits 15:343c'
        other = target.replace('entity 143', 'entity 83')
        recipe = f'entity 143 {base}m_nSerializePoseRecipeVersionAG2 I32(2) path [9, 35] bits 8:04'
        export.return_value = '\n'.join(('tick 6165', other, target, recipe))
        retained, root = offset.read_writes('demo-writer', 'candidate.dem', 6165, 6165, 143, [9, 18])
        self.assertEqual(retained, [(6165, other), (6165, recipe)])
        self.assertEqual(root, {6165: ('F32(-7.586403)', '15:343c')})
