import copy
import unittest

from .aim_payload_builder_2000943_v1 import build
from .animtask_context_codec_2000943_v1 import decode
from .test_animtask_context_codec_2000943_v1 import CONVERTED,GENUINE,HYBRID,OLD,NEW


DRAW={'member80.raw8':242,'member84.raw8':1,'member8c.raw8':0,'member90.raw8':13,
      'member95.raw3':5,'member96.raw5':9,'member70.raw6':0,'member94.raw1':0,
      'member97.raw3':3,'member98.raw5':15}


class AimPayloadBuilderTests(unittest.TestCase):
    def test_matches_observed_diagnostic_vector_and_keeps_resource_context(self):
        context=copy.deepcopy(OLD);top,payload=(bytes.fromhex(s)for s in CONVERTED)
        r=build(top,payload,context,DRAW)
        self.assertEqual(r['payload'].hex(),HYBRID[1]);self.assertEqual(context,OLD)
        self.assertEqual(r['context'],dict(OLD,recipe_version=65538))
        self.assertTrue(r['persistent_cache_history_required']);self.assertFalse(r['conversion_qualified'])

    def test_preserves_nonzero_opaque_tail_bit_while_inserting_extension(self):
        top,payload=(bytes.fromhex(s)for s in CONVERTED);payload=payload[:-1]+bytes([payload[-1]|0x80])
        r=build(top,payload,OLD,DRAW);d=decode(top,r['payload'],r['context'])
        self.assertEqual(d['payload']['opaque_tail_raw'],1)
        self.assertEqual(d['payload']['opaque_tail_bits'],2)

    def test_existing_high1_vector_rebuild_is_byte_exact_without_growing(self):
        top,payload=(bytes.fromhex(s)for s in GENUINE);d=decode(top,payload,NEW)
        values={f['name'].split('.aim.',1)[1]:f['raw']for f in d['payload']['fields']if '.aim.'in f['name']}
        r=build(top,payload,NEW,values);self.assertEqual(r['payload'],payload);self.assertEqual(r['context'],NEW)

    def test_rejects_missing_cache_id_legacy_sentinel_unknown_field_and_overflow(self):
        top,payload=(bytes.fromhex(s)for s in CONVERTED)
        missing=dict(DRAW);del missing['member70.raw6']
        for values in(missing,dict(DRAW,**{'member70.raw6':64}),dict(DRAW,typo=0),
                      dict(DRAW,**{'member80.raw8':256}),dict(DRAW,**{'member94.raw1':True})):
            with self.subTest(values=values),self.assertRaises(ValueError):build(top,payload,OLD,values)


if __name__=='__main__':unittest.main()
