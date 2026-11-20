import unittest
from unittest.mock import patch

from .extract_legacy_action_intents_v1 import (
    action_operands,audit_query_batches,class_matches_token,event_projection,hold_intervals,lifecycle_at,
    path_map,predecessor_packet,scalar,serializer_paths,
)


class LegacyActionIntentsTests(unittest.TestCase):
    def test_serializer_discovery_includes_fields_missing_from_a_resident_sample(self):
        schema=(b'CWeaponGalilAR.m_hOwnerEntity\t[2]\r\n'
                b'CWeaponGalilAR.CBodyComponentBaseAnimGraph.m_hParent\t[4, 6]\r\n'
                b'CWeaponGalilAR.m_iItemDefinitionIndex\t[80]\r\n')
        with patch('subprocess.check_output',return_value=schema) as reader:
            self.assertEqual(serializer_paths('writer','original.dem','CWeaponGalilAR',
                ('m_hOwnerEntity','m_hParent','m_iItemDefinitionIndex')),
                {'m_hOwnerEntity':[2],'m_hParent':[4,6],'m_iItemDefinitionIndex':[80]})
        reader.assert_called_once_with(['writer','class-paths','original.dem','--class','CWeaponGalilAR'],timeout=90)

    def test_resident_query_batches_preserve_exact_order_and_field_paths(self):
        queries = [dict(tick=3, field_paths=[[1], [2]]), dict(tick=4, field_paths=[]),
                   dict(tick=4, field_paths=[[3]]), dict(tick=5, field_paths=[[1], [4]])]
        self.assertEqual(list(audit_query_batches(queries, field_budget=1026)), [queries[:2], queries[2:]])
        self.assertEqual(list(audit_query_batches([])), [])

    def test_detached_active_handle_can_only_bind_to_an_owned_fire_predecessor(self):
        fire = dict(name='weapon_fire', keys={'weapon': 'weapon_smokegrenade'})
        previous = dict(handle=170, owner=814, ownership_verified=True)
        detached = dict(handle=170, owner=0xffffff, ownership_verified=False)
        transferred = dict(handle=171, owner=13, ownership_verified=False)
        def matches(item, token):
            return token == 'weapon_smokegrenade'

        for current in (detached, transferred):
            self.assertEqual(action_operands(fire,current,previous,matches), [('predecessor_packet',previous)])
            self.assertEqual(action_operands(dict(name='weapon_reload'),current,previous,matches), [])
        self.assertEqual(action_operands(fire,previous,previous,matches), [('completed_event_packet',previous)])
        self.assertEqual(action_operands(fire,detached,None,matches), [])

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
