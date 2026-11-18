import unittest

from .build_opening_context_prefix_v1 import context_payload
from .ablate_aim_extension_v1 import without_extension
from .animtask_context_codec_2000943_v1 import decode


class CommonContextPrefixTests(unittest.TestCase):
    def test_all_contexts_change_only_the_eight_designated_bits(self):
        top=bytes.fromhex('d4211c88706402a20aca2e204ca76501')
        high=bytes.fromhex('9d170200a7015c790070c5655f80ab10cf0100fc0f80eb0050ff0780adb071ff5411c1fdfeaf00dcf75601f60001')
        removed=without_extension(top,high,dict(recipe_version=65538,resource_index_bits=10,mask_index_bits=4))
        payload,context=removed['payload'],removed['context']
        fields=decode(top,payload,context)['payload']['fields']
        allowed={bit for f in fields if f['name'].endswith(('.aim.member97.raw3','.aim.member98.raw5'))
                 for bit in range(f['offset'],f['offset']+f['width'])}
        self.assertEqual(len(allowed),8)
        for category in range(8):
            for kind in range(32):
                result=context_payload(top,payload,context,dict(category=category,type=kind))
                changed={i*8+b for i,(a,c) in enumerate(zip(payload,result)) for b in range(8) if (a^c)&(1<<b)}
                self.assertLessEqual(changed,allowed)
                rebuilt=decode(top,result,context)['payload']['fields']
                values={f['name'].split('.aim.')[-1]:f['raw'] for f in rebuilt if '.aim.' in f['name']}
                self.assertEqual((values['member97.raw3'],values['member98.raw5']),(category,kind))
