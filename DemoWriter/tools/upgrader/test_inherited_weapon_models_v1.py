import struct
import unittest

from .repair_inherited_weapon_models_v1 import create_schedule
from .weapon_model_resources_v1 import vpk_entries
from tools.source2_resource_id import resource_id


OLD = 'phase2/weapons/models/mp9/weapon_smg_mp9_ag2.vmdl_c'
NEW = 'weapons/models/mp9/weapon_smg_mp9.vmdl_c'


class ModelCorrectionTests(unittest.TestCase):
    def row(self):
        value = resource_id(OLD.removesuffix('_c'))
        return dict(record_kind='effective_create_snapshot',schema_type='CStrongHandle< InfoForResourceTypeCModel >',
                    class_name='CWeaponMP9',field_name='CWeaponMP9.CBodyComponentBaseAnimGraph.m_hModel',
                    warning_paths=[OLD],resource_id=f'0x{value:016X}',value=f'U64({value})',
                    tick=3841,entity_id=123,class_id=195,serial=936,field_path=[4,16])

    def test_checkpoint_identity_and_model_path_preserved(self):
        schedule, used = create_schedule(dict(matches=[self.row()]),{OLD:NEW})
        self.assertEqual(schedule['writes'],[dict(tick=3841,entity_index=123,class_id=195,serial=936,
                                                field_path=[4,16],value=dict(type='u64',value=resource_id(NEW.removesuffix('_c'))))])
        self.assertEqual(used,{OLD:NEW})

    def test_wrong_kind_type_pawn_value_and_unreviewed_mapping_refuse(self):
        for field,value in (('record_kind','packet_write'),('schema_type','uint64'),('class_name','CCSPlayerPawn'),
                            ('field_name','m_MeshGroupMask'),('value','U64(3)'),('serial',1<<17)):
            with self.subTest(field=field):
                row=self.row();row[field]=value
                with self.assertRaises(ValueError):
                    create_schedule(dict(matches=[row]),{OLD:NEW})
        with self.assertRaisesRegex(ValueError,'verified current counterpart'):
            create_schedule(dict(matches=[self.row()]),{})

    def test_empty_matches_need_no_model_mutation(self):
        self.assertEqual(create_schedule(dict(matches=[]),{}),(dict(writes=[]),{}))

    def test_vpk_entry_and_truncated_tree(self):
        entry=struct.pack('<IHHIIH',0x12345678,0,7,123,99,0xffff)
        tree=b'vmdl_c\0weapons/models/mp9\0weapon_smg_mp9\0'+entry+b'\0\0\0'
        header=struct.pack('<7I',0x55aa1234,2,len(tree),0,0,0,0)
        entries, end=vpk_entries(header+tree)
        self.assertEqual(entries[NEW]['offset'],123)
        self.assertEqual(end,len(header+tree))
        with self.assertRaisesRegex(ValueError,'extent'):
            vpk_entries(header+tree[:-1])


if __name__=='__main__':
    unittest.main()
