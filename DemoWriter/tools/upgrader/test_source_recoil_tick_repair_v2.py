import unittest

from .source_recoil_tick_repair_v1 import NEW_NAME
from .source_recoil_tick_repair_v2 import collect_schedule, match_raw_writes, snapshot_values


class FullMatchRecoilTickTests(unittest.TestCase):
    def test_carries_held_timestamps_into_seek_checkpoints_and_keeps_opening_absence(self):
        observed = {(0, 615): {4: None, 5: None},
                    (8, 615): {12: 5709},
                    (3840, 615): {44: 5709, 45: 5709},
                    (3840, 439): {44: 0, 45: 0}}
        writes = collect_schedule({(8, 615): 5709}, observed, {0, 3840})
        self.assertEqual(writes, {(8, 615): 5709, (3840, 615): 5709, (3840, 439): 0})

    def test_refuses_a_divergent_snapshot_or_missing_publication(self):
        raw = {(20, 615): 5721}
        for points in ({(20, 615): {7: 5721, 8: None}}, {(20, 615): {7: 5720}}, {}):
            with self.subTest(points=points), self.assertRaises(ValueError):
                collect_schedule(raw, points, {20})

    def test_requires_both_physical_packet_copies_with_exact_identity(self):
        queries = [dict(tick=3840, entity_id=615, class_id=45, serial=147, field_paths=[[106, 0]])]
        frames = {9: (7, 3840, 9541), 10: (13, 3840, 9541)}
        a = dict(tick=3840, entity_id=615, class_id=45, serial=147, field_path=[106, 0], field_name=NEW_NAME,
                 source_frame_ordinal=9, source_frame_command=7, schema_type='GameTick_t', value='I32(5709)')
        b = dict(a, source_frame_ordinal=10, source_frame_command=13)
        self.assertEqual(snapshot_values([a, b], queries, frames, NEW_NAME, 'GameTick_t'),
                         {(3840, 615): {9: 5709, 10: 5709}})
        for rows in ([a], [a, a], [a, dict(b, serial=148)], [a, dict(b, source_frame_command=7)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                snapshot_values(rows, queries, frames, NEW_NAME, 'GameTick_t')

    def test_verifies_recoil_wire_bits_without_counting_the_fraction_leaf(self):
        writes = {(8, 615): -1}
        row = dict(tick=8, entity=615, name=NEW_NAME, value='I32(-1)', bits='8:01', path=[106, 0])
        fraction = dict(row, name=NEW_NAME + 'InterpAmount', value='F32(0)')
        self.assertEqual(match_raw_writes([row, fraction], writes, [106, 0]), {(8, 615): 1})
        with self.assertRaises(ValueError):
            match_raw_writes([dict(row, bits='8:02')], writes, [106, 0])


if __name__ == '__main__':
    unittest.main()
