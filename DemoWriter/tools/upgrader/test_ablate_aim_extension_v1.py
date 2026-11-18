import unittest

from .ablate_aim_extension_v1 import without_extension
from .aim_payload_builder_2000943_v1 import build
from .animtask_context_codec_2000943_v1 import decode, encode_fields


class AimExtensionAblation(unittest.TestCase):
    # Exact measured pawn152 recipe at450, including its nonzero opaque suffix.
    top = bytes.fromhex('d4211c88706402a20aca2e204ca76501')
    payload = bytes.fromhex('9d170200a7015c790070c5655f80ab10cf0100fc0f80eb0050ff0780adb071ff5411c1fdfeaf00dcf75601f60001')
    context = dict(recipe_version=65538, resource_index_bits=10, mask_index_bits=4)

    def test_exact_reinsert_preserves_entire_measured_vector(self):
        removed = without_extension(self.top, self.payload, self.context)
        values = {f['name'].split('.aim.')[1]: f['raw'] for f in removed['removed_fields']}
        rebuilt = build(self.top, removed['payload'], removed['context'], values)
        self.assertEqual(rebuilt['payload'], self.payload)

    def test_refuses_nonzero_discarded_padding_and_wrong_version(self):
        stream = decode(self.top, self.payload, self.context)['payload']
        stream['opaque_tail_raw'] |= 1 << (stream['opaque_tail_bits'] - 1)
        with self.assertRaisesRegex(ValueError, 'data loss'):
            without_extension(self.top, encode_fields(stream), self.context)
        with self.assertRaisesRegex(ValueError, 'low2/high1'):
            without_extension(self.top, self.payload, dict(self.context, recipe_version=2))
