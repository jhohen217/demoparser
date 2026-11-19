import collections
import unittest

from .source_recoil_tick_repair_v1 import source_values, lifetime, field_chain, check_copies, OLD_NAME


class SourceRecoilTickRepairTests(unittest.TestCase):
    def test_source_signed_tick_is_checked_against_actual_wire_bits(self):
        rows = [dict(tick=2,entity=143,name=OLD_NAME,path=[126],value='I32(-1)',bits='8:01')]
        values, duplicates = source_values(rows+rows,[126])
        self.assertEqual(values, {(2,143):-1})
        self.assertEqual(duplicates,1)
        rows[0]['value']='I32(1)'
        with self.assertRaises(ValueError):source_values(rows,[126])

    def test_missing_deleted_and_wrong_class_lifetimes_are_refused(self):
        rows=[dict(checkpoint=False,entity=143,tick=0,kind='create',class_id=41,class_name='CCSPlayerPawn',serial=847),
              dict(checkpoint=False,entity=143,tick=10,kind='delete',class_id=41,class_name='CCSPlayerPawn',serial=847)]
        self.assertEqual(lifetime(rows,143,9,41),847)
        for pawn,tick,cls in [(144,9,41),(143,10,41),(143,9,42)]:
            with self.assertRaises(ValueError):lifetime(rows,pawn,tick,cls)

    def test_field_path_comes_from_the_exact_nested_schema(self):
        pointer=dict(var_name='m_pAimPunchServices',var_type='CCSPlayer_AimPunchServices*',serializer_name='CCSPlayer_AimPunchServices',serializer_version=0)
        leaf=dict(var_name='m_predictableBaseTick',var_type='GameTick_t')
        schema={('CCSPlayerPawn',0):[pointer],('CCSPlayer_AimPunchServices',0):[leaf]}
        self.assertEqual(field_chain(schema,('CCSPlayerPawn','m_pAimPunchServices','m_predictableBaseTick'))['path'],[0,0])
        with self.assertRaises(ValueError):field_chain(schema,('CCSPlayerPawn','absent'))

    def test_checkpoint_needs_both_identical_copies_and_other_ticks_need_one(self):
        expected=[dict(tick=10,pawn=143,value=100),dict(tick=11,pawn=143,value=101)]
        observed=[dict(tick=10,pawn=143,value='I32(100)',occurrences=2),dict(tick=11,pawn=143,value='I32(101)',occurrences=1)]
        counts=collections.Counter({10:2,11:1})
        check_copies(observed,expected,{10},counts)
        for index,value in [(0,1),(1,2)]:
            changed=[dict(row)for row in observed];changed[index]['occurrences']=value
            with self.assertRaises(ValueError):check_copies(changed,expected,{10},counts)
        observed[0]['value']='I32(99)'
        with self.assertRaises(ValueError):check_copies(observed,expected,{10},counts)


if __name__ == '__main__':unittest.main()
