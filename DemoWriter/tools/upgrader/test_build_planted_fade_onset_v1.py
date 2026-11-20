"""Verify the authored plant can be added without changing receiver fields."""

import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_planted_fade_onset_v1 import copied_field, expand_plant
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


class PlantedFadeOnsetTests(unittest.TestCase):
    def test_expansion_keeps_the_receiver_clock_and_weapon_fields(self):
        source = tuple(bytes.fromhex(x) for x in (
            '94211c88706402a272560e',
            'cad50100540787ca161c0a8a91e05009cf0100fc0f00524afbc37f0080f48100',
        ))
        template = tuple(bytes.fromhex(x) for x in (
            'b4211c887064c2a10ac8ce6149',
            'cbd50100540797ca165c9a8c91e0d201f8011ea0780e00e07f00d84daa1ffe0300980f04',
        ))
        mapping = ResourceIndexMap(document(DEFAULT_PROFILE)[1])
        context = dict(mapping.context(2),recipe_version=2)
        motion = {f'task{i}.sample.normalized_time_raw16' for i in (0,1,3)}
        previous = decode(*source,context)['payload']['fields']
        output = expand_plant(source,template,context,11000,27,0)
        new = {f['name']:f['raw'] for f in decode(template[0],output,context)['payload']['fields']}
        for f in previous:
            self.assertEqual(new[copied_field(f['name'])],11000 if f['name'] in motion else f['raw'])
        self.assertEqual(new['task5.sample.resource_index'],504)
        self.assertEqual(new['task5.sample.normalized_time_raw16'],0)
        self.assertEqual(new['task6.blend.weight_raw8'],27)
        self.assertEqual(new['task6.blend.has_mask'],0)
