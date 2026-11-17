import unittest
from .prove_deleted_c4_sequence_v1 import merge_observations


class DeletedC4ReferenceMergeTests(unittest.TestCase):
    def test_new_audit_fields_preserve_all_shared_observations(self):
        old=dict(tick=2499,weapon_states={'5980638':dict(m_iItemDefinitionIndex=49)},native_hex='00ffc6')
        new=dict(tick=2499,weapon_states={'5980638':dict(m_iItemDefinitionIndex=49,m_hModel=123)},
                 native_hex='00ffc6',pawn_state=dict(m_hActiveWeapon=5980638))
        self.assertEqual(merge_observations(old,new),new)
        self.assertNotIn('m_hModel',old['weapon_states']['5980638'])
        for changed in (dict(new,native_hex='00ffc7'),dict(new,tick=2500),
                        dict(new,weapon_states={'5980638':dict(m_iItemDefinitionIndex=4)})):
            with self.assertRaises(ValueError):merge_observations(old,changed)


if __name__=='__main__':unittest.main()
