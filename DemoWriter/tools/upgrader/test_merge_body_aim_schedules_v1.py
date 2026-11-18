import unittest
from .merge_body_aim_schedules_v1 import merged_writes


def row(tick,pawn,path=(9,35),serial=1):
    return dict(tick=tick,entity_index=pawn,class_id=38,serial=serial,field_path=list(path),value=dict(type='i32',value=65538))


class CompositionTests(unittest.TestCase):
    def test_independent_histories_form_one_ordered_timeline(self):
        a=[row(10,302),row(11,302)];b=[row(10,213),row(10,213,(9,33)),row(12,213)]
        self.assertEqual([(r['tick'],r['entity_index'])for r in merged_writes([a,b])],[(10,213),(10,213),(10,302),(11,302),(12,213)])

    def test_duplicate_fields_generation_conflicts_and_non_body_edits_refuse(self):
        for schedules in ([[row(10,213)],[row(10,213)]],
                          [[row(10,213)],[row(10,213,(9,33),serial=2)]],
                          [[row(10,213,(9,34))]]):
            with self.subTest(schedules=schedules),self.assertRaises(ValueError):list(merged_writes(schedules))

    def test_unsorted_input_is_not_silently_reordered(self):
        with self.assertRaisesRegex(ValueError,'order'):list(merged_writes([[row(11,213),row(10,213)]]))


if __name__=='__main__':unittest.main()
