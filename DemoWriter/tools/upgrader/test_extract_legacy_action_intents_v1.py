import unittest

from .extract_legacy_action_intents_v1 import (
    class_matches_token,event_projection,hold_intervals,lifecycle_at,path_map,predecessor_packet,scalar,
)


class LegacyActionIntentsTests(unittest.TestCase):
    def test_first_observed_action_has_no_future_predecessor(self):
        self.assertIsNone(predecessor_packet([2,3,5],2))
        self.assertEqual(predecessor_packet([2,3,5],5),3)
        for tick in (0,4,6):
            with self.assertRaises(ValueError):predecessor_packet([2,3,5],tick)

    def test_checkpoint_only_weapon_and_reused_slot_keep_exact_serials(self):
        def event(tick,kind,serial,checkpoint=False):
            return dict(tick=tick,kind=kind,serial=serial,checkpoint=checkpoint,entity=772,class_id=0)
        first=event(1,'create',378,True)
        events=[first,event(100,'delete',378),event(110,'create',379)]
        self.assertIsNone(lifecycle_at(events,772,0))
        self.assertEqual(lifecycle_at(events,772,2)['serial'],378)
        self.assertIsNone(lifecycle_at(events,772,100))
        self.assertEqual(lifecycle_at(events,772,110)['serial'],379)

    def test_legacy_event_projection_retains_unknown_bits_without_claiming_authority(self):
        projected=event_projection(365494485)
        self.assertEqual((projected['index15'],projected['serial_low10']),(213,914))
        self.assertFalse(projected['retained_bit14'])
        self.assertEqual(event_projection(365494485|16384)['index15'],16597)
        self.assertEqual(projected['raw_u32'],365494485)
        self.assertFalse(projected['raw_event_is_full_wire_authority'])
        self.assertEqual(event_projection(-1379597915),event_projection(-1379597915&0xffffffff))
        for value in (-1,1<<32,True,None):
            with self.assertRaises(ValueError):event_projection(value)

    def test_named_class_spelling_and_generic_knife_do_not_invent_special_aliases(self):
        for cls,token in (('CAK47','weapon_ak47'),('CWeaponMP9','weapon_mp9'),
                          ('CWeaponTec9','weapon_tec9'),('CKnife','weapon_knife_t')):
            self.assertTrue(class_matches_token(cls,token))
        self.assertFalse(class_matches_token('CIncendiaryGrenade','weapon_incgrenade'))
        self.assertFalse(class_matches_token('CMolotovGrenade','weapon_molotov'))
        self.assertFalse(class_matches_token('CKnife','weapon_ak47'))

    def test_reserve_ammo_components_are_preserved_and_scalar_ambiguity_is_rejected(self):
        rows=[dict(field_name='CAK47.m_pReserveAmmo',field_path=[94,0]),
              dict(field_name='CAK47.m_pReserveAmmo',field_path=[94,1])]
        self.assertEqual(path_map(rows,['m_pReserveAmmo']),
                         {'m_pReserveAmmo[0]':[94,0],'m_pReserveAmmo[1]':[94,1]})
        ambiguous=[dict(field_name='A.m_hOwnerEntity',field_path=[1]),
                   dict(field_name='B.m_hOwnerEntity',field_path=[2])]
        with self.assertRaises(ValueError):path_map(ambiguous,['m_hOwnerEntity'])

    def test_typed_item_and_model_identifiers_do_not_lose_integer_precision(self):
        self.assertEqual(scalar('U64(13735004462736315425)'),13735004462736315425)
        self.assertEqual(scalar('String("ImASS")'),'ImASS')
        self.assertFalse(scalar('Bool(false)'))
        self.assertEqual(scalar('I32(-1)'),-1)
        for value in ('F32(nan)','F32(inf)','VecXYZ([0,0,0])','<absent/default>'):
            with self.assertRaises(ValueError):scalar(value)

    def test_checkpoint_reconciliation_removes_stale_warmup_holds_without_new_draw(self):
        def row(tick,handle,restore=False):
            return dict(pawn=213,pawn_wire=914<<14|213,tick=tick,handle=handle,restore_point=restore)
        holds=hold_intervals([row(1,100),row(1,0xffffff,True),row(10,200),
                              row(20,200,True),row(30,300)],40)
        self.assertEqual([(h['start'],h['end'],h['handle']) for h in holds],
                         [(1,9,0xffffff),(10,29,200),(30,40,300)])
        self.assertEqual([h['draw_intent_observed'] for h in holds],[False,True,True])
        self.assertEqual([o['tick'] for o in holds[1]['observations']],[10,20])

    def test_reused_pawn_slot_never_merges_two_generations(self):
        rows=[dict(pawn=213,pawn_wire=914<<14|213,tick=1,handle=200,restore_point=True),
              dict(pawn=213,pawn_wire=915<<14|213,tick=20,handle=200,restore_point=False)]
        holds=hold_intervals(rows,30)
        self.assertEqual(len(holds),2)
        self.assertEqual(holds[1]['begin_kind'],'new_pawn_generation')
        self.assertFalse(holds[1]['draw_intent_observed'])


if __name__=='__main__':unittest.main()
