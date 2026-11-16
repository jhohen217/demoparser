import unittest

from .audit_viewmodel_switches_v1 import ownership_role


class SwitchOwnershipRoleTests(unittest.TestCase):
    def test_owned_holster_and_recorded_drop_are_distinct(self):
        self.assertEqual(ownership_role(pawn=100,active_handle=2,handle=1,
            state=dict(m_hOwnerEntity=100,m_hParent=100,m_iWeaponGameplayAnimState=10)),'owned')
        self.assertEqual(ownership_role(pawn=100,active_handle=2,handle=1,
            state=dict(m_hOwnerEntity=0xffffff,m_hParent=0xffffff,m_iWeaponGameplayAnimState=1)),
            'dropped_outgoing')

    def test_an_active_detached_item_or_another_players_item_is_not_admitted(self):
        for handle,owner,state in ((2,0xffffff,1),(1,101,1),(1,0xffffff,10)):
            with self.assertRaises(ValueError):
                ownership_role(pawn=100,active_handle=2,handle=handle,
                    state=dict(m_hOwnerEntity=owner,m_hParent=owner,m_iWeaponGameplayAnimState=state))


if __name__=='__main__':unittest.main()
