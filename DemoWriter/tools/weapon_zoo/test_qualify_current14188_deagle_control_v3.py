"""Sparse timeline contract; actual V3 functions, no native actions."""
import types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
p=HERE/'test_qualify_current14188_deagle_control_v2.py'
t=p.read_text().replace('qualify_current14188_deagle_control_v2.py','qualify_current14188_deagle_control_v3.py')
base=types.ModuleType('three_qualifier_tests');base.__file__=str(p);exec(compile(t,str(p),'exec'),base.__dict__)
m=base.m
class Prior(base.fixture.DeagleSourceTvQualificationTests):
    def test_three_tick_run_requires_one_contiguous_identity(self):
        row={'tick':'277','pawn_entity':'421','handle':str((681<<14)|322),'weapon_entity':'322','weapon_class':'CDEagle','subclass_id':str(m.EXPECTED_DEAGLE_SUBCLASS),'item_def_index':''}
        requested=m.find_three_tick_run([row],421);self.assertEqual([int(r['tick']) for r in requested],[277,278,279]);self.assertEqual({r['source_change_tick'] for r in requested},{'277'})
        nextrow={**row,'tick':'279','handle':'1','weapon_entity':'1','weapon_class':'CKnife','subclass_id':'1'}
        with self.assertRaises(m.QualificationError):m.find_three_tick_run([row,nextrow],421)
    def test_disagreeing_same_tick_identities_are_rejected(self):
        rows=[{'tick':'277','pawn_entity':'421','handle':str(h),'weapon_entity':'322','weapon_class':'CDEagle','subclass_id':str(m.EXPECTED_DEAGLE_SUBCLASS),'item_def_index':''} for h in [11157826,11157827]]
        with self.assertRaises(m.QualificationError):m.find_three_tick_run(rows,421)
class Roster(base.Roster):pass
if __name__=='__main__':
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Prior),unittest.defaultTestLoader.loadTestsFromTestCase(Roster)])
    result=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not result.wasSuccessful())
