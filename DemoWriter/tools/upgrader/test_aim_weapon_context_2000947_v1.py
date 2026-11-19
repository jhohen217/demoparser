import unittest
from unittest.mock import patch

from .aim_weapon_context_2000947_v1 import AimWeaponContexts,PROFILE
from .current_capture_2000938 import destination_dockcase_v1 as io


def load(*,changed=None):
    _,p=io.document(PROFILE)
    def pin(path):
        if str(path).lower().endswith('client.dll'):
            return dict(p['client'],sha256='0'*64)if changed=='client'else p['client']
        return dict(p['vpk'],sha256='0'*64)if changed=='assets'else p['vpk']
    with patch('tools.upgrader.aim_weapon_context_2000947_v1.io.pin',side_effect=pin):
        return AimWeaponContexts.current()


class AimWeaponContextTests(unittest.TestCase):
    def test_observed_ak_c4_and_shared_gun_contexts(self):
        m=load()
        for name,pair in(('ak47',(3,15)),('c4',(5,9)),('awp',(3,13)),('ssg08',(3,13)),
                          ('m4a1',(3,16)),('m4a1_silencer',(3,16)),('mp9',(3,2)),('tec9',(2,10))):
            with self.subTest(weapon=name):
                self.assertEqual(m.get('weapon_'+name,previous=dict(category=0,type=0)),dict(category=pair[0],type=pair[1]))

    def test_all_compiled_knives_share_context_without_losing_item_identity(self):
        m=load();_,p=io.document(PROFILE)
        knives=[name for name,row in p['weapons'].items()if row['vdata_type']=='WEAPONTYPE_KNIFE']
        self.assertEqual(len(knives),23)
        for name in knives:
            for prior in(0,9,15):self.assertEqual(m.get(name,previous=dict(category=5,type=prior)),dict(category=1,type=prior))
        r=m.get('weapon_knife',previous=dict(category=0,type=0));r['type']=12
        self.assertEqual(m.get('weapon_knife',previous=dict(category=0,type=0)),dict(category=1,type=0))

    def test_native_partial_updates_preserve_history_instead_of_zeroing_it(self):
        m=load();state=m.cold_context()
        for weapon,expected in(('weapon_c4',(5,9)),('weapon_knife_t',(1,9)),('weapon_ak47',(3,15)),
                                ('weapon_glock',(2,15)),('weapon_knife',(1,15)),('weapon_tec9',(2,10)),
                                ('weapon_hkp2000',(2,10))):
            state=m.get(weapon,previous=state);self.assertEqual(state,dict(category=expected[0],type=expected[1]))
        for prior in(None,{},dict(category=1,type=True),dict(category=8,type=0),dict(category=1,type=32)):
            with self.subTest(previous=prior),self.assertRaisesRegex(ValueError,'previous Aim context'):
                m.get('weapon_knife',previous=prior)

    def test_unknown_or_untyped_names_do_not_fall_back(self):
        m=load()
        for name in('weapon_base','ak47','weapon_typo','weapon_knife_missing',None,42):
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,'Unqualified current Aim weapon'):
                m.get(name,previous=dict(category=0,type=0))

    def test_game_or_vpk_update_refuses_old_profile(self):
        for name in('client','assets'):
            with self.subTest(changed=name),self.assertRaisesRegex(ValueError,'build or assets differ'):load(changed=name)


if __name__=='__main__':unittest.main()
