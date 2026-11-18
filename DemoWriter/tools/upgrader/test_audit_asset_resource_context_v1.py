import struct
import unittest

from .audit_asset_resource_context_v1 import graph_resources


class GraphAssetNamesTests(unittest.TestCase):
    def test_order_and_opaque_suffix_are_preserved(self):
        raw=struct.pack('<II',1,2)+b'animation/b.vnmclip\0animation/a.vnmgraph\0'+b'\x91\xff'
        names,layout=graph_resources(raw)
        self.assertEqual(names,['animation/b.vnmclip_c','animation/a.vnmgraph_c'])
        self.assertEqual(layout['opaque_suffix_bytes'],2)
        self.assertEqual(raw[layout['names_end']:],b'\x91\xff')

    def test_truncation_duplicates_and_unknown_format_refuse(self):
        name=b'animation/a.vnmclip\0'
        for data in [struct.pack('<II',1,2)+name,struct.pack('<II',1,2)+name*2,
                     struct.pack('<II',2,1)+name,struct.pack('<II',1,4097)+name]:
            with self.assertRaises(ValueError):graph_resources(data)
