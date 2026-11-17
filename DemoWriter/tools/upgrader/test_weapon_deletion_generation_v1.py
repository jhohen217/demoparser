import unittest
from .weapon_deletion_generation_v1 import exact_deletion


class WeaponDeletionTests(unittest.TestCase):
    def test_exact_live_then_deleted_generation(self):
        g=dict(entity=478,class_id=20,serial=365,class_name='CC4')
        events=[dict(g,tick=5,kind='create',checkpoint=False),dict(g,tick=2500,kind='delete',checkpoint=False)]
        self.assertEqual(exact_deletion(events,g,2500)['last_live_tick'],2499)
        self.assertFalse(exact_deletion(events,g,2500)['current_snapshot_present'])
        for rows in(events[:1],events+[dict(g,tick=2500,kind='create',checkpoint=False)],
                     [dict(events[0],serial=366),events[1]]):
            with self.assertRaises(ValueError):exact_deletion(rows,g,2500)
        with self.assertRaises(ValueError):exact_deletion(events,g,2501)
        with self.assertRaises(ValueError):exact_deletion(list(reversed(events)),g,2500)

    def test_initial_snapshot_is_real_creation_evidence_without_a_delta_create(self):
        g=dict(entity=985,class_id=151,serial=648,class_name='CSmokeGrenade')
        rows=[dict(g,tick=1,kind='create',checkpoint=True),
              dict(g,tick=3841,kind='create',checkpoint=True),dict(g,tick=4201,kind='delete',checkpoint=False)]
        result=exact_deletion(rows,g,4201)
        self.assertTrue(result['live_generation_evidence']['checkpoint'])
        self.assertEqual(result['live_generation_evidence']['tick'],3841)
        with self.assertRaises(ValueError):exact_deletion([dict(rows[0],serial=649),rows[-1]],g,4201)
        with self.assertRaises(ValueError):exact_deletion(rows[:-1]+[dict(rows[-1],checkpoint=True)],g,4201)


if __name__=='__main__':unittest.main()
