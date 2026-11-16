import copy
import unittest
from tools.source2_resource_id import resource_id
from .nuke_brush_reference_v1 import SIGNATURE_FIELDS, signature, match_geometry
from .repair_nuke_brush_models_v1 import plan


OLD='maps/de_nuke/entities/19794_window_additive_19794_2.vmdl_c'
NEW='maps/de_nuke/entities/21604_window_additive_21604_2.vmdl_c'


class BrushReferenceTests(unittest.TestCase):
    def fixture(self):
        geometry={name:'U32(32)' for name in SIGNATURE_FIELDS}
        current=dict(path=NEW,resource_id=resource_id(NEW.removesuffix('_c')),geometry=geometry)
        value=resource_id(OLD.removesuffix('_c'))
        row=dict(record_kind='effective_create_snapshot',class_name='CFuncBrush',
                 schema_type='CStrongHandle< InfoForResourceTypeCModel >',field_name='m_hModel',
                 warning_paths=[OLD],resource_id=f'0x{value:016X}',value=f'U64({value})',
                 tick=1,entity_id=86,class_id=73,serial=594,field_path=[3,11])
        return row,geometry,dict(models=[current])

    def test_geometry_selects_current_resource_without_entity_number_mapping(self):
        row,geometry,ref=self.fixture();row['entity_id']=420
        schedule,mapping,entities=plan(dict(matches=[row]),{(1,420,73,594):geometry},ref)
        self.assertEqual(schedule['writes'][0]['value']['value'],resource_id(NEW.removesuffix('_c')))
        self.assertEqual(mapping,{OLD:NEW});self.assertEqual(entities[0]['index'],420)

    def test_changed_or_ambiguous_geometry_cannot_select_a_counterpart(self):
        _,geometry,ref=self.fixture()
        changed=dict(geometry,m_vecX='F32(99.0)')
        for models,value in [(ref['models'],changed),(ref['models']*2,geometry)]:
            with self.assertRaisesRegex(ValueError,'Unique exact'):
                match_geometry(value,models)

    def test_explicit_create_write_is_deduplicated_and_later_updates_refuse(self):
        row,geometry,ref=self.fixture();packet=dict(row,record_kind='packet_write')
        schedule,_,_=plan(dict(matches=[packet,row]),{(1,86,73,594):geometry},ref)
        self.assertEqual(len(schedule['writes']),1)
        packet['tick']=2
        with self.assertRaisesRegex(ValueError,'outside effective creates'):
            plan(dict(matches=[row,packet]),{(1,86,73,594):geometry},ref)

    def test_untyped_packet_or_other_entity_is_rejected(self):
        row,geometry,ref=self.fixture()
        for name,value in [('schema_type','uint64'),('class_name','CCSPlayerPawn'),('record_kind','packet_write'),
                           ('field_name','m_MeshGroupMask'),('value','U64(3)')]:
            changed=dict(row);changed[name]=value
            with self.subTest(field=name),self.assertRaises(ValueError):
                plan(dict(matches=[changed]),{(1,86,73,594):geometry},ref)

    def test_missing_default_or_conflicting_signature_field_refuses(self):
        _,geometry,_=self.fixture();rows=[dict(field_name=k,value=v) for k,v in geometry.items()]
        self.assertEqual(signature(rows),geometry)
        for invalid in [rows[:-1],rows+[dict(field_name='m_vecX',value='F32(2.0)')],
                        [dict(r,value='<absent/default>') for r in rows]]:
            with self.assertRaises(ValueError):signature(invalid)
