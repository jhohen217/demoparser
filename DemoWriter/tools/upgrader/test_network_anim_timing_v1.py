import copy
import unittest

from .network_anim_timing_v1 import decode, encode


class NetworkAnimTimingTests(unittest.TestCase):
    # Genuine current-client Five-Seven draw, source label 1053. The format
    # widths were read from the binary, independently of this recording.
    DRAW = bytes([0,0,40,0,0,40,0,1,49,0,0,0,36,0,0,40,2,23,0,128,25,0,0,0])

    def test_real_vector_is_accounted_for_and_round_trips_every_byte(self):
        value = decode(self.DRAW)
        self.assertEqual(value['consumed_bits'],190)
        self.assertEqual(value['padding_bits'],2)
        self.assertEqual(value['root']['a'],dict(code_u8=0,fraction_u16=10240))
        child = value['root']['children'][0]
        self.assertEqual(child['key'],49)
        self.assertEqual(child['node']['a']['fraction_u16'],9216)
        self.assertEqual([record['key'] for record in child['node']['records']],[23,51])
        self.assertEqual(encode(value),self.DRAW)

    def test_unconsumed_suffix_is_preserved_even_when_nonzero(self):
        data = self.DRAW[:-1]+b'\x80'
        value = decode(data)
        self.assertNotEqual(value['padding_value'],0)
        self.assertEqual(encode(value),data)

    def test_native_track_widths_work_across_byte_boundaries(self):
        value = decode(self.DRAW)
        node = value['root']['children'][0]['node']
        node['records'][0]['tracks']=[dict(key=31,a=dict(code_u8=255,fraction_u16=65535),
                                            b=dict(code_u8=1,fraction_u16=32768))]
        value.update(consumed_bits=243,padding_bits=5,byte_count=31,padding_value=0)
        self.assertEqual(decode(encode(value)),value)

    def test_truncation_invalid_widths_and_unaccounted_data_are_refused(self):
        with self.assertRaises(ValueError):decode(self.DRAW[:17])
        for change in (dict(padding_bits=0),dict(byte_count=1025)):
            value=decode(self.DRAW);value.update(change)
            with self.assertRaises(ValueError):encode(value)
        value=copy.deepcopy(decode(self.DRAW));value['root']['a']['fraction_u16']=65536
        with self.assertRaises(ValueError):encode(value)


if __name__=='__main__':unittest.main()
