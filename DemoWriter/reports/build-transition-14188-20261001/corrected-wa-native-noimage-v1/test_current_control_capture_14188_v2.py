import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('control2',HERE/'admit_current_control_capture_14188_v2.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def proof(self,n='push'):return HERE/(n+'-current-control-v2/closed-current-control-proof.json')
 def check(self,q,path):
  path.write_text(json.dumps(q));return m.admit(path,m.sha(path),Path(q['demo']['path']),q['demo']['sha256'])
 def test_actual_closed_push_ursus_and_frozen_c4(self):
  for n,item in [('push',59),('ursus',42)]:
   p=self.proof(n);q=json.loads(p.read_text());self.assertEqual(m.admit(p,m.sha(p),Path(q['demo']['path']),q['demo']['sha256'])['active_control']['allowed_live_item_definitions'],[item])
  p=HERE/'c4-current-control-v1/closed-current-b-c4-proof.json';q=json.loads(p.read_text());self.assertEqual(m.admit(p,m.sha(p),Path(q['demo']['path']),q['demo']['sha256'])['active_control']['public_ticks'],[6546,6547,6548])
 def test_no_paid_item_alias_or_recorded_actor_substitution(self):
  base=json.loads(self.proof().read_text())
  with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as td:
   for target,k,v in [('active_control','allowed_live_item_definitions',[59,516]),('recorded_actor','index',298),('recorded_actor','recorded_pawn_handle',123),('active_control','subclass_id',1058568214),('active_control','native_inventory_full_handle','0xffffffff')]:
    q=copy.deepcopy(base);q[target][k]=v
    with self.assertRaises(ValueError):self.check(q,Path(td)/'wrong.json')
 def test_actual_resident_conflict_or_wrong_model_owner_generation_refuses_even_rehashed(self):
  base=json.loads(self.proof().read_text());original=json.loads(Path(base['resident_export']['stdout']['path']).read_text())
  with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as td:
   td=Path(td)
   for label,entity,value in [('CKnife.m_hOwnerEntity',479,'U32(1)'),('CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel',436,'U64(1)'),('CCSPlayerPawn.m_hController',436,'U32(1)')]:
    q=copy.deepcopy(base);rows=copy.deepcopy(original);next(x for x in rows if x['field_name']==label and x['entity_id']==entity)['value']=value;raw=td/'raw.json';raw.write_text(json.dumps(rows));e=q['resident_export'];old=e['stdout']['path'];e['stdout']={'path':str(raw),'sha256':m.sha(raw)};receipt=json.loads(Path(e['receipt']['path']).read_text());receipt['stdout']=e['stdout'];rp=td/'receipt.json';rp.write_text(json.dumps(receipt));e['receipt']={'path':str(rp),'sha256':m.sha(rp)};q['inputs']=[x for x in q['inputs'] if x['path'] not in [old,base['resident_export']['receipt']['path']]]+[e['stdout'],e['receipt']]
    with self.assertRaises(ValueError):self.check(q,td/'wrong.json')
 def test_original_failure_cannot_be_relabelled_as_control(self):
  q=json.loads(self.proof().read_text())
  with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as td:
   td=Path(td);r=json.loads(Path(q['original_result']['path']).read_text());r['cleanup']['owned_normal_exit']=False;rp=td/'result.json';rp.write_text(json.dumps(r));q['inputs']=[x for x in q['inputs'] if x['path']!=q['original_result']['path']];q['original_result']={'path':str(rp),'sha256':m.sha(rp)};q['inputs'].append(q['original_result'])
   with self.assertRaisesRegex(ValueError,'close normally'):self.check(q,td/'wrong.json')
 def test_no_unknown_nongate_or_wrong_arm_source_command(self):
  q=json.loads(self.proof().read_text());q['replay_arm']['command']='ag2_probe_multi_arm 1984 1'
  with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as td:
   with self.assertRaises(ValueError):self.check(q,Path(td)/'wrong.json')
 def test_schedules_exact_three_ordinary_ticks_items_geometry(self):
  for n,item,idx,ticks in [('push',59,436,[7679,7680,7681]),('ursus',42,167,[7043,7044,7045])]:
   p=self.proof(n);q=json.loads(p.read_text());v=json.loads((p.parent/'schedule.json').read_text());self.assertEqual(v['mapping_proof']['sha256'],m.sha(p));self.assertEqual([r['tick'] for r in v['samples']],ticks);self.assertEqual([r['steps'] for r in v['samples']],[[ticks[0]],[ticks[0],ticks[1]],ticks]);self.assertTrue(all(r['item_definition_index']==item and r['target_index']==idx and r['weapon_model']==q['active_control']['weapon_model'] for r in v['samples']))
if __name__=='__main__':unittest.main(verbosity=2)
