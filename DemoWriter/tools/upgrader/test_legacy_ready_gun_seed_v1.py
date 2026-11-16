import unittest

from .legacy_ready_gun_seed_v1 import ready_gun_seed


def opening():
    return dict(pawn_state=dict(m_iHealth=53,m_lifeState=0,m_hActiveWeapon=6193924,
        m_bIsScoped=False,m_bIsLookingAtWeapon=False,m_bIsHoldingLookAtWeapon=False),
        weapon=dict(handle=6193924,ownership_verified=True,full_generation_verified=True,
            fields=dict(m_iClip1=30,m_bInReload=False,m_fLastShotTime=2094.4463,
                m_flSeqStartTime=2095.9219,m_nNextPrimaryAttackTick=134218,
                m_nNextSecondaryAttackTick=134218,m_flNextPrimaryAttackTickRatio=.8666687,
                m_flNextSecondaryAttackTickRatio=.8666687)))


def seed(value):
    return ready_gun_seed(value,server_tick=136668,interval=1/64,
        max_shoot_duration=.7666999697685242,max_draw_duration=1,
        return_duration=.20000000298023224,idle_duration=0)


class LegacyReadyGunSeedTests(unittest.TestCase):
    def test_source_settled_clocks_admit_static_idle_without_claiming_original_graph(self):
        result=seed(opening())
        self.assertEqual(result['gameplay_state'],50)
        self.assertEqual(result['normalized_time'],0)
        self.assertFalse(result['original_animation_graph_state_claimed'])

    def test_future_cooldown_and_recent_sequence_are_not_forced_idle(self):
        for field,value in (('m_nNextPrimaryAttackTick',136707),
                            ('m_nNextSecondaryAttackTick',136657),
                            ('m_flSeqStartTime',2135),('m_fLastShotTime',2135)):
            row=opening();row['weapon']['fields'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):seed(row)

    def test_source_action_state_and_exact_ownership_are_required(self):
        for section,field,value in (('pawn_state','m_iHealth',0),('pawn_state','m_lifeState',2),
            ('pawn_state','m_hActiveWeapon',1),('pawn_state','m_bIsScoped',True),
            ('pawn_state','m_bIsLookingAtWeapon',True),('pawn_state','m_bIsHoldingLookAtWeapon',True),
            ('weapon','ownership_verified',False),('weapon','full_generation_verified',False)):
            row=opening();row[section][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):seed(row)
        for field,value in (('m_iClip1',0),('m_bInReload',True)):
            row=opening();row['weapon']['fields'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):seed(row)

    def test_nonfinite_subticks_cannot_bypass_readiness_comparisons(self):
        for field in ('m_flNextPrimaryAttackTickRatio','m_flNextSecondaryAttackTickRatio'):
            for value in (float('nan'),float('inf'),-1,1):
                row=opening();row['weapon']['fields'][field]=value
                with self.subTest(field=field,value=value),self.assertRaises(ValueError):seed(row)

    def test_missing_original_clocks_and_looping_idle_are_not_inferred(self):
        row=opening();del row['weapon']['fields']['m_fLastShotTime']
        with self.assertRaises(ValueError):seed(row)
        with self.assertRaises(ValueError):
            ready_gun_seed(opening(),server_tick=136668,interval=1/64,
                max_shoot_duration=1,max_draw_duration=1,return_duration=.2,idle_duration=2)


if __name__=='__main__':unittest.main()
