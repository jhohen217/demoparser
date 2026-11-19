import struct
import unittest

from .audit_source_recoil_tick_native_v1 import bind_owner, coverage, paused_binding


def annotation(tick=140153, owner=0x12340000):
    raw = bytearray(0xe8)
    struct.pack_into('<Q', raw, 0x38, owner)
    struct.pack_into('<i', raw, 0x48, tick)
    return dict(service_hex=raw.hex(), two_pass_equal=True,
                caches={name:dict(header_hex=raw[offset:offset+56].hex())
                        for name,offset in [('predictable',0x68),('unpredictable',0xb0)]})


def sample(label=3502, tick=140153):
    return dict(requested_tick=label, actual_paused_console_label=label,
                console_label_stable=True, observer_target_bracketed=True, errors=[],
                actors=[dict(graph_fields={'_observed_recoil_cache':annotation(tick)})])


class SourceRecoilTickNativeTests(unittest.TestCase):
    def test_native_zero_is_recorded_as_failed_binding_not_replaced_by_source(self):
        result = paused_binding([sample(tick=0)], {3502:140153})
        self.assertEqual(result['observed'], {3502:0})
        self.assertFalse(result['passed'])
        self.assertTrue(paused_binding([sample()], {3502:140153})['passed'])

    def test_missing_duplicate_or_inexact_seek_does_not_pass(self):
        for rows in ([], [sample(),sample()], [dict(sample(),actual_paused_console_label=3503)]):
            with self.assertRaises(ValueError):
                paused_binding(rows, {3502:140153})

    def test_each_complete_cache_header_and_owner_are_bound(self):
        current = annotation()
        self.assertEqual(bind_owner(current,0x12340000),140153)
        with self.assertRaises(ValueError):bind_owner(current,0x12340001)
        current['caches']['predictable']['header_hex']='01'+current['caches']['predictable']['header_hex'][2:]
        with self.assertRaises(ValueError):bind_owner(current,0x12340000)

    def test_paired_read_and_complete_service_are_required(self):
        for current in (dict(annotation(),two_pass_equal=False),dict(annotation(),service_hex='00')):
            with self.assertRaises(ValueError):bind_owner(current,0x12340000)

    def test_insufficient_window_is_not_hidden_by_another_windows_large_count(self):
        windows=[dict(requested_tick=3502,rows=[None]*100),dict(requested_tick=3841,rows=[None]*15)]
        self.assertFalse(coverage(windows,16)['passed'])
        windows[1]['rows'].append(None)
        self.assertTrue(coverage(windows,16)['passed'])
        with self.assertRaises(ValueError):coverage(windows,15)


if __name__ == '__main__':
    unittest.main()
