import unittest

from .plan_continuous_aim_cache_v1 import plan_actor


def recipe(header, weight, hand=0):
    return dict(header=header, fields={'member80.raw8': weight, 'member94.raw1': hand})


class CachePlanTests(unittest.TestCase):
    def test_awaits_cache_independent_entry_after_checkpoint(self):
        rows = {
            2: recipe(102, 0),
            3: recipe(103, 189),
            4: recipe(104, 255),
            5: recipe(105, 189),
            6: recipe(106, 189),
            7: recipe(107, 189, hand=1),
            8: recipe(108, 0),
            9: recipe(109, 189),
        }
        result = plan_actor(rows, {6})
        self.assertEqual([(r['first'], r['last']) for r in result['spans']], [(4, 5), (7, 9)])
        self.assertEqual(result['eligible_labels'], 5)
        self.assertEqual(result['counts']['awaiting_entry_cache_dependent'], 2)
        self.assertEqual(result['counts']['awaiting_entry_zero_weight_without_hand_flag'], 1)
        self.assertEqual(result['counts']['zero_weight_without_hand_flag'], 1)

    def test_both_packet_clock_and_label_gaps_require_reentry(self):
        rows = {
            2: recipe(102, 255),
            3: recipe(104, 189),
            4: recipe(105, 255),
            6: recipe(106, 189),
            7: recipe(107, 255),
        }
        result = plan_actor(rows, set())
        self.assertEqual([(r['first'], r['last']) for r in result['spans']], [(2, 2), (4, 4), (7, 7)])
        self.assertEqual(result['eligible_labels'], 3)
        self.assertEqual(result['counts']['awaiting_entry_cache_dependent'], 2)


if __name__ == '__main__':
    unittest.main()
