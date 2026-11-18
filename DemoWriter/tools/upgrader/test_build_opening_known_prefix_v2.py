import unittest

from .ablate_aim_extension_v1 import without_extension
from .build_opening_known_prefix_v2 import known_payload
from .animtask_context_codec_2000943_v1 import decode


class KnownCommonFieldTests(unittest.TestCase):
    def test_each_known_field_leaves_every_other_bit_unchanged(self):
        top=bytes.fromhex('d4211c88706402a20aca2e204ca76501')
        high=bytes.fromhex('9d170200a7015c790070c5655f80ab10cf0100fc0f80eb0050ff0780adb071ff5411c1fdfeaf00dcf75601f60001')
        old=without_extension(top,high,dict(recipe_version=65538,resource_index_bits=10,mask_index_bits=4))
        payload,context=old['payload'],old['context']
        fields=decode(top,payload,context)['payload']['fields']
        for name in ('member80.raw8','member84.raw8','member97.raw3','member98.raw5'):
            field=next(f for f in fields if f['name'].endswith('.aim.'+name))
            selected={name:field['raw'] ^ ((1<<field['width'])-1)}
            changed=known_payload(top,payload,context,selected)
            flipped={i*8+b for i,(a,c) in enumerate(zip(payload,changed)) for b in range(8) if (a^c)&(1<<b)}
            self.assertEqual(flipped,set(range(field['offset'],field['offset']+field['width'])))
        with self.assertRaisesRegex(ValueError, 'independently known'):
            known_payload(top,payload,context,{'member8c.raw8':0})
