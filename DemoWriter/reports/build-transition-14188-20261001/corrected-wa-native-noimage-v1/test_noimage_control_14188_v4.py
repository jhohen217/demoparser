import copy,importlib.util,json,unittest
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).with_name('run_corrected_combined_noimage_14188_v4.py')
s=importlib.util.spec_from_file_location('noimage_control',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)

class Net:
    def __init__(self,tick):self.tick=tick;self.commands=[];self.bad=False
    def stable_tick(self,*args):return self.tick
    def command(self,commands,timeout):
        self.commands.extend(commands)
        if commands==['demo_step_tick 1']:self.tick+=2 if self.bad else 1
        return 'fixture'

def observation(mode,target):
    return {'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':mode,'target':{'status':'qualified_full_handle','handle':target,'identity':{'handle':target}}}}},'desired_target_identity':{'handle':32911}}

def numeric_fixture():
    actual=[];expected={}
    for i in m.ROSTER:
        p={'handle':32768+i};w={'rtti':'.?AVC_WeaponSSG08@@','identity':{'handle':100000+i,'entity':hex(1000000+i)},
            'presentation':{'scene_owner':hex(1000000+i),'owner':p,'scene_model_name':'weapons/models/ssg08/weapon_ssg08.vmdl'},
            'econ_identity':{'subclass_id':123,'item_definition_index':40}}
        actual.append({'source_pawn':i,'qualified':True,'summary':{'pawn_full_handle':p['handle'],'active':w,'inactive_same_owner':[],'HUD_match_measured':True,'detached_inactive_same_owner':[]}})
        expected[str(i)]={'weapon_class':'CWeaponSSG08','subclass_id':'123'}
    return {'comparison':{'verified':True},'actor_summaries':actual},expected

class Tests(unittest.TestCase):
    def test_ordinary_step_exact_single_command(self):
        n=Net(144);r=m.ordinary_step(n,145,lambda:None)
        self.assertEqual(n.commands,['demo_step_tick 1']);self.assertEqual(r['after']['demo_tick_reads'],[145,145]);self.assertFalse(r['corrective_seek'])
    def test_overshoot_rejects_without_corrective_seek(self):
        n=Net(144);n.bad=True
        with self.assertRaisesRegex(ValueError,'cursor differs'):m.ordinary_step(n,145,lambda:None)
        self.assertEqual(n.commands,['demo_step_tick 1'])
    def test_typed_dict_as_tick_rejects(self):
        n=Net({'stable_exact':True})
        with self.assertRaisesRegex(ValueError,'cursor differs'):m.exact_tick(n,145)
    def test_mode3_full_target_passes(self):
        n=Net(1314);r=m.select_chase(n,1314,143,lambda:None,lambda _:observation(3,32911))
        self.assertTrue(r['pass']);self.assertEqual(n.commands,['spec_mode 3'])
    def test_mode2_exact_target_does_not_pass(self):
        with self.assertRaisesRegex(ValueError,'within16'):m.select_chase(Net(1314),1314,143,lambda:None,lambda _:observation(2,32911))
    def test_mode3_wrong_full_serial_does_not_pass(self):
        with self.assertRaisesRegex(ValueError,'within16'):m.select_chase(Net(1314),1314,143,lambda:None,lambda _:observation(3,143))
    def test_all10_sourceclass_subclass_and_owner(self):
        r,e=numeric_fixture();self.assertTrue(m.numeric_checks(r,e)['pass'])
        for change in ('class','subclass','owner','model'):
            c=copy.deepcopy(r);w=c['actor_summaries'][0]['summary']['active']
            if change=='class':w['rtti']='.?AVC_Knife@@'
            if change=='subclass':w['econ_identity']['subclass_id']=124
            if change=='owner':w['presentation']['owner']['handle']=1
            if change=='model':w['presentation']['scene_model_name']=''
            self.assertFalse(m.numeric_checks(c,e)['pass'])
    def test_missing_actor_rejects(self):
        r,e=numeric_fixture();r['actor_summaries'].pop()
        with self.assertRaisesRegex(ValueError,'coverage'):m.numeric_checks(r,e)
    def test_bad_two_pass_rejects(self):
        r,e=numeric_fixture();r['comparison']['verified']=False
        with self.assertRaisesRegex(ValueError,'two-pass'):m.numeric_checks(r,e)
    def test_knife_econ516_and519(self):
        r,e=numeric_fixture()
        for a in r['actor_summaries']:
            if a['source_pawn'] in (298,381):
                w=a['summary']['active'];w['rtti']='.?AVC_Knife@@';e[str(a['source_pawn'])]['weapon_class']='CKnife'
                w['econ_identity']['item_definition_index']={298:516,381:519}[a['source_pawn']]
        self.assertTrue(m.numeric_checks(r,e)['pass'])
        r['actor_summaries'][-1]['summary']['active']['econ_identity']['item_definition_index']=42
        self.assertFalse(m.numeric_checks(r,e)['pass'])
    def test_authentic_source_switch_and_roster(self):
        for t in (145,146,1315,1316,1317,1548,1549,1550):self.assertEqual(set(m.expected_at(t)),set(m.ROSTER))
        self.assertEqual(m.expected_at(1315)[143]['weapon_class'],'CWeaponSSG08')
        self.assertEqual(m.expected_at(1316)[143]['weapon_class'],'CWeaponSSG08')
        self.assertEqual(m.expected_at(1317)[143]['weapon_class'],'CKnife')

if __name__=='__main__':unittest.main(verbosity=2)
