"""Actual V2 pure roster cases plus unchanged qualifier production cases."""
import importlib.util,sys,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
p=HERE/'test_qualify_current14188_deagle_control.py'
t=p.read_text().replace('qualify_current14188_deagle_control.py','qualify_current14188_deagle_control_v2.py')
fixture=types.ModuleType('v2_qualifier_prior_tests');fixture.__file__=str(p);exec(compile(t,str(p),'exec'),fixture.__dict__)
m=fixture.module
class Roster(unittest.TestCase):
    def fixture(self):
        rows=[{'tick':str(t),'pawn_entity':'421','handle':str((681<<14)|322),'weapon_entity':'322','weapon_class':'CDEagle','subclass_id':str(m.EXPECTED_DEAGLE_SUBCLASS),'item_def_index':''} for t in [278,279,280]]
        ph=(777<<14)|421;ch=(3<<14)|1
        fields={421:{'CCSPlayerPawn.m_hController':[(10,f'U32({ch})')]},1:{'CCSPlayerController.m_iszPlayerName':[(1,'String("JimmyHimself")')],'CCSPlayerController.m_hPlayerPawn':[(10,f'U32({ph})')],'CCSPlayerController.m_hPawn':[(10,f'U32({ph})')]}}
        return rows,fields
    def test_first_weapon_active_after_tick_one_resolves_three_exact_ticks(self):
        rows,f=self.fixture();r=m.resolve_actor_window(rows,'JimmyHimself',lambda i,l,t:f[i]);self.assertEqual(r[:2],(421,1));self.assertEqual([int(x['tick']) for x in r[-1]],[278,279,280])
    def test_changed_controller_name_or_reciprocal_generation_refuses(self):
        for label,value in [('CCSPlayerPawn.m_hController','U32(65537)'),('CCSPlayerController.m_iszPlayerName','String("Other")'),('CCSPlayerController.m_hPlayerPawn','U32(421)')]:
            rows,f=self.fixture();target=421 if label.startswith('CCSPlayerPawn.') else 1;f[target][label].append((279,value))
            with self.subTest(label=label),self.assertRaises(m.QualificationError):m.resolve_actor_window(rows,'JimmyHimself',lambda i,l,t:f[i])
    def test_two_same_named_actor_generations_refuse(self):
        rows,f=self.fixture();rows.extend({**r,'pawn_entity':'422'} for r in list(rows));f[422]={'CCSPlayerPawn.m_hController':[(10,'U32(49154)')]};ph=(777<<14)|422;f[2]={'CCSPlayerController.m_iszPlayerName':[(1,'String("JimmyHimself")')],'CCSPlayerController.m_hPlayerPawn':[(10,f'U32({ph})')],'CCSPlayerController.m_hPawn':[(10,f'U32({ph})')]}
        with self.assertRaisesRegex(m.QualificationError,'found 2'):m.resolve_actor_window(rows,'JimmyHimself',lambda i,l,t:f[i])
if __name__=='__main__':
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(fixture),unittest.defaultTestLoader.loadTestsFromTestCase(Roster)])
    result=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not result.wasSuccessful())
