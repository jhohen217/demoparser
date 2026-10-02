import copy,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
def load(p,n):
    s=importlib.util.spec_from_file_location(n,HERE/p);m=importlib.util.module_from_spec(s);sys.modules[n]=m;s.loader.exec_module(m);return m
m=load('run_named_weapon_attachment_14188_v4.py','attachment_v4_actual_test');a=m.metric
I=[1,0,0,0,0,1,0,0,0,0,1,0]
def row(active=True,h=1,dx=0,item=49,sub=3748345010):
    matrix=I.copy();matrix[3]=dx
    return {'active':active,'full_handle':h,'model':'weapons/models/c4/weapon_c4.vmdl','weapon_bone_order_sha256':'rig',
            'identity':{'rtti':{'name':'.?AVC_C4@@'}},'econ_identity':{'item_definition_index':item,'subclass_id':sub},
            'relative_to_recorded_body_wpn':matrix,'relative_to_recorded_body_wpn_after':matrix.copy()}
def group(t=1,repeat=0):return {'public_tick':t,'repeat':repeat,'body_model':'Phoenix','body_bone_order_sha256':'bodyrig','weapons':[row()]}
def controls():return [group(t,r) for t in (1,2,3) for r in (0,1)]
class Tests(unittest.TestCase):
    def test_actual_current_c4_control_closed_evidence_and_schedule(self):
        p=HERE/'c4-current-control-v1/closed-current-b-c4-proof.json';q=json.loads(p.read_text());actual=m.control_admission.admit(p,m.sha(p),Path(q['demo']['path']),q['demo']['sha256']);self.assertEqual(actual['active_control']['public_ticks'],[6546,6547,6548]);s=json.loads((p.parent/'schedule.json').read_text());self.assertEqual(m.validate_schedule(s),s['samples']);self.assertEqual([x['steps'] for x in s['samples']],[[6546],[6546,6547],[6546,6547,6548]])
    def test_changed_demo_or_proof_fails_current_admission(self):
        p=HERE/'c4-current-control-v1/closed-current-b-c4-proof.json';q=json.loads(p.read_text())
        for h in ('0'*64,q['demo']['sha256']):
            with self.assertRaises(ValueError):m.control_admission.admit(p,'0'*64 if h!=q['demo']['sha256'] else m.sha(p),Path(q['demo']['path']),'0'*64)
    def test_no_control_runtime_item_alias_or_actor_roster_substitution(self):
        p=HERE/'c4-current-control-v1/closed-current-b-c4-proof.json';q=json.loads(p.read_text())
        with tempfile.TemporaryDirectory(dir=m.simple.SCRATCH) as td:
            for field,val in [('allowed_live_item_definitions',[49,516]),('recorded_active_handle',123)]:
                v=copy.deepcopy(q);v['active_control'][field]=val;x=Path(td)/'wrong.json';x.write_text(json.dumps(v))
                with self.assertRaises(ValueError):m.control_admission.admit(x,m.sha(x),Path(q['demo']['path']),q['demo']['sha256'])
    def test_current_rigs_c4_deagle_balkan_and_parent_unchanged(self):
        md=a.models();self.assertEqual(len(md),14);c=next(x for x in md if x['model']=='weapons/models/c4/weapon_c4.vmdl');self.assertEqual(len(c['names']),5);self.assertEqual(c['names'].count('weapon'),1)
        self.assertEqual(m.sha(HERE/'run_named_weapon_attachment_14188_v3.py'),'7CB7038E8C62C56355E2B7B4A3DB6617DC2940C5A252C1A96D0EC56F9A2EC720')
    def test_calibration_requires_three_contiguous_ticks_two_unique_repeats(self):
        for rows in [controls()[:4],controls()+[controls()[0]],[group(t,r) for t in (1,2,4) for r in (0,1)]]:
            with self.assertRaises(ValueError):a.calibrate(rows)
    def test_relative_local_root_unchanged_by_world_rotation_translation(self):
        root=I.copy();root[3]=2;root[7]=3;root[11]=4
        world=[0,-1,0,100,1,0,0,-80,0,0,1,20]
        moved=[0,-1,0,97,1,0,0,-78,0,0,1,24]
        self.assertEqual(a.relative(world,moved),root)
    def test_observed_limits_no_epsilon_and_active_displacement_sensitive(self):
        c=a.calibrate(controls());self.assertEqual(c['references'][0]['limits'],{'translation_distance':0,'linear3x3_frobenius':0});self.assertTrue(a.assess(c,group())['active_within_observed_reference'])
        g=group();g['weapons'][0]=row(dx=0.01);self.assertFalse(a.assess(c,g)['active_within_observed_reference'])
    def test_extra_inactive_at_hand_detected_and_holster_not_nearest_guessed(self):
        c=a.calibrate(controls());g=group();g['weapons'] += [row(False,2),row(False,3,40)]
        r=a.assess(c,g);self.assertEqual(r['inactive_also_in_observed_active_reference'],[2]);self.assertTrue(r['all_owned_roots_have_current_control']);self.assertIn('unclassified',r['weapons'][2]['relation']);self.assertFalse(r['physical_draw_acceptance'])
    def test_wrong_subclass_model_missing_root_unmeasured_not_pass(self):
        c=a.calibrate(controls())
        for field,val in [('model','different'),('econ_identity',{'item_definition_index':49,'subclass_id':1})]:
            g=group();g['weapons'][0][field]=val;r=a.assess(c,g);self.assertIsNone(r['active_within_observed_reference']);self.assertFalse(r['all_owned_roots_have_current_control'])
    def test_paid_knife_geometry_separate_from_native_default_item_number(self):
        rows=controls()
        for g in rows:
            w=g['weapons'][0];w['model']='weapons/models/knife/knife_push/weapon_knife_push.vmdl';w['identity']['rtti']['name']='.?AVC_Knife@@';w['econ_identity']={'item_definition_index':59,'subclass_id':4269888884}
        c=a.calibrate(rows);g=group();g['weapons'][0]['econ_identity']['item_definition_index']=516
        g['weapons'][0]['model']=rows[0]['weapons'][0]['model'];g['weapons'][0]['identity']['rtti']['name']='.?AVC_Knife@@';g['weapons'][0]['econ_identity']['subclass_id']=4269888884
        self.assertTrue(a.assess(c,g)['active_within_observed_reference']);self.assertEqual(c['references'][0]['observed_native_item_definition_indices'],[59])
    def test_candidate_only_control_classification_no_genuine_substitution(self):
        g=group();g['weapons'].append(row(False,1))
        with self.assertRaisesRegex(ValueError,'Duplicate'):a.assess(a.calibrate(controls()),g)
    def test_actual_runner_closure_identical_and_report_calibration_before_finish(self):
        old=(HERE/'run_named_weapon_attachment_14188_v3.py').read_text();new=Path(m.__file__).read_text();start="    finally:\n        if attempted and";end='    if failure:raise failure';self.assertEqual(old[old.index(start):old.index(end)],new[new.index(start):new.index(end)])
        self.assertLess(new.index("metric.calibrate(receipt['measurements'])"),new.index("base+['finish']"));self.assertIn("w['presentation']['scene_model_name']==sample['weapon_model']",new)
if __name__=='__main__':unittest.main()
