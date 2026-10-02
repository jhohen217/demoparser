"""Maintained composition and real startup callbacks; only external I/O replaced."""
import ast,copy,importlib.util,json,socket,subprocess,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import test_passive_owned_query_console_14188_v1 as fixture
SCRIPT=HERE/'run_corrected_combined_noimage_14188_v18_maintained.py'
def load(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load(SCRIPT,'noimage_v18_maintained_tests')
DEMO=m.SCRATCH/'final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
OUT=m.SCRATCH/'noimage-v18-maintained-test-output-not-created'
class Tests(unittest.TestCase):
 def test_actual_prepare_roundtrip_and_expected_value_mutation_rejects_before_external(self):
  with patch.object(subprocess,'run',side_effect=AssertionError('external subprocess')):
   plan=m.prepare(OUT,DEMO,m.FINAL_DEMO_SHA)
   saved=json.loads(json.dumps(plan));self.assertEqual(m.prepare(Path(saved['output']),Path(saved['candidate']),saved['candidate_sha256']),saved)
   self.assertEqual(len(plan['groups']),14);self.assertEqual(plan['checkpoint_seeks'],[600,2000,5200,3900,7750])
   self.assertEqual(plan['full_playback_last_tick'],7859);self.assertEqual(plan['routine_timeout_seconds'],1800)
   self.assertEqual(plan['direct_passive_composition']['guard_kind'],'pinned_direct_passive_producer')
   self.assertFalse(plan['direct_passive_composition']['session_assert_owned_body_replaced']);self.assertFalse(plan['images_requested']);self.assertFalse(plan['acceptance'])
   self.assertEqual(plan['pins'][str(m.READER)],m.READER_SHA)
   self.assertTrue(all(Path(path).is_file() and m.sha(path)==digest for path,digest in plan['pins'].items()))
   saved['source_expected']['1549']['326']['weapon_class']='WRONG'
   with tempfile.TemporaryDirectory(prefix='noimage17-plan-reject-',dir=m.SCRATCH) as td:
    path=Path(td)/'mutated-plan.json';path.write_text(json.dumps(saved))
    with self.assertRaisesRegex(ValueError,'Current prepared contract differs'):m.execute(path,m.sha(path))
  self.assertFalse(OUT.exists())
 def test_actual_direct_console_entry_guard_identity_and_close_restoration(self):
  h,nc,w=fixture.Tests().factory();guard=h.Session.assert_owned;old_query=h.base.ps_json;old_birth=h.process_start_utc_ticks
  nc.sock=fixture.Sock();original_load=m.load
  def modules(path,name):return fixture.a if Path(path)==m.DIRECT_ADAPTER else original_load(path,name)
  with tempfile.TemporaryDirectory(prefix='noimage17-console-',dir=m.SCRATCH) as td,patch.object(m,'load',side_effect=modules),patch.object(fixture.a.fast,'CimWorker',return_value=w),patch.object(fixture.a.fast,'process_start_utc_ticks',side_effect=lambda pid:w.ticks),patch.object(socket,'create_connection',side_effect=lambda *a,**k:fixture.Sock()),patch.object(subprocess,'run',return_value=types.SimpleNamespace(stdout=' TCP 127.0.0.1:31402 0.0.0.0:0 LISTENING 123\n')):
   m.record_console_commands(h,nc,Path(td),nc.session.assert_owned)
   reply=nc.command(['demo_marktick'],timeout=1);self.assertIn('Marked tick 1549',reply)
   self.assertIs(h.Session.assert_owned,guard);nc.close()
   record=json.loads((Path(td)/'console-command-00001.json').read_text());self.assertEqual(record['dispatch_count'],1);self.assertTrue(record['overlapping_connection_handoff'])
   self.assertIs(h.Session.assert_owned,guard);self.assertIs(h.base.ps_json,old_query);self.assertIs(h.process_start_utc_ticks,old_birth);self.assertTrue(w.closed)
 def startup(self,metadata=None,bad_ack=False):
  actual=json.loads((m.SCRATCH/'attachment21-current76277-prepared/session.json').read_text())
  self.assertEqual(actual['paused_after_load_demo_tick'],1)
  demo=Path(actual['demo_path']);h,nc,w=fixture.Tests().factory()
  nc.session.data.update({k:actual[k] for k in ('demo_path','demo_sha256_pin','paused_after_load_demo_tick')})
  if metadata is not None:nc.session.data['paused_after_load_demo_tick']=metadata
  commands=[]
  def command(rows,timeout):
   commands.append(rows)
   if rows==['demo_marktick']:return "Marked tick "+str(4 if bad_ack else 3)+" in '"+str(demo)+"'\n"
   return next(row[5:]+'\n' for row in rows if row.startswith('echo '))
  with tempfile.TemporaryDirectory(prefix='noimage17-startup-',dir=m.SCRATCH) as td,patch.object(h.base,'ps_json',return_value=w.rows),patch.object(h,'process_start_utc_ticks',return_value=w.ticks),patch.object(h.base,'port_owners',return_value=w.ports),patch.object(nc,'command',side_effect=command),patch.object(nc,'stable_tick',return_value=3):
   result=m.resume_first_load(nc,h,demo,nc.session,Path(td))
   self.assertEqual(result['helper_claimed_paused_tick'],metadata if metadata is not None else 1);self.assertEqual(result['actual_initial_tick'],3)
   self.assertEqual(result['resume_dispatches'],1);self.assertEqual(result['playdemo_dispatches'],0)
   self.assertEqual(commands[0][0],'demo_step_tick 1');self.assertEqual(commands[-1][:2],['demo_timescale 1','demo_resume']);self.assertFalse(any(row.startswith('playdemo') for rows in commands for row in rows))
 def test_actual_metadata_one_and_zero_supported(self):
  self.startup();self.startup(0)
 def test_bool_higher_metadata_and_wrong_fresh_ack_rejected(self):
  for value in (True,2,-1):
   with self.subTest(value=value),self.assertRaisesRegex(ValueError,'typed fresh paused tick0 or tick1'):self.startup(value)
  with self.assertRaisesRegex(ValueError,'settled-tick acknowledgement differs'):self.startup(bad_ack=True)
 def test_literal_step_requires_exact_two_public_ticks_no_correction(self):
  for actual,accepted in [(1549,True),(1548,False),(1550,False),(True,False)]:
   nc=types.SimpleNamespace(stable_tick=unittest.mock.Mock(side_effect=[1547,1547,actual,actual]),command=unittest.mock.Mock(return_value='raw command reply'))
   owner=unittest.mock.Mock()
   if accepted:
    row=m.ordinary_step(nc,1549,owner);self.assertEqual(row['observed_public_tick_delta_required'],2);self.assertFalse(row['corrective_seek'])
   else:
    with self.assertRaisesRegex(ValueError,'Public cursor differs'):m.ordinary_step(nc,1549,owner)
   nc.command.assert_called_once_with(['demo_step_tick 1'],timeout=10)
   self.assertTrue(all(call.args==(3,8) for call in nc.stable_tick.call_args_list))
 def test_all_original_24_samples_and_targets_retained_via_exact_parity_chains(self):
  plan=m.prepare(OUT,DEMO,m.FINAL_DEMO_SHA)
  pairs=[]
  for group in plan['groups']:
   previous=group['seek']
   for tick in group['steps']:
    self.assertEqual(tick-previous,2);pairs.append((tick,group['target']));previous=tick
  old=load(m.PARENT_V16,'old16_schedule').prepare(OUT,DEMO,m.FINAL_DEMO_SHA)
  old_pairs=[(t,g['target']) for g in old['groups'] for t in g['steps']]
  self.assertEqual(sorted(pairs),sorted(old_pairs));self.assertEqual(len(pairs)+2,24)
  row=lambda t,target:{'tick':t,'target':target,'path':'CPU-held-'+str(t)+'.json','checks':{'pass':True,'presentation_prerequisites':{'selected_source_pawn':target,'HUD_model_and_owner_consistency_pass':True,'all10_CPU_body_prerequisites_pass':True}}}
  receipt={'snapshots':[row(t,143 if t in (1315,1316,1317) else 298) for t in m.BASE_SNAPSHOT_ORDER],'extra_wf2_snapshots':[row(t,95) for t in m.WF2_SNAPSHOT_ORDER],'extra_he_snapshots':[row(t,326) for t in m.HE_SNAPSHOT_ORDER],'selected_knife_snapshot':row(1549,381)}
  verdict=m.presentation_verdict(receipt);self.assertEqual(verdict['snapshot_count'],24);self.assertFalse(verdict['acceptance'])
  receipt['snapshots'][0]['checks']['presentation_prerequisites']['all10_CPU_body_prerequisites_pass']=False
  self.assertFalse(m.presentation_verdict(receipt)['pass'])
 def test_entire_cleanup_and_full_playback_guards_unchanged(self):
  old=ast.parse(m.PARENT_V16.read_text());new=ast.parse(SCRIPT.read_text())
  get=lambda tree,name:next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
  old_exec=get(old,'execute');new_exec=get(new,'execute')
  outer=lambda f:next(n for n in f.body if isinstance(n,ast.Try))
  dump=lambda n:ast.dump(n,include_attributes=False)
  self.assertEqual([dump(n) for n in outer(old_exec).finalbody],[dump(n) for n in outer(new_exec).finalbody])
  for name in ('exact_tick','restart_paused','numeric_checks','select_chase'):
   self.assertEqual(dump(get(old,name)),dump(get(new,name)))
  body=lambda f:next(n for n in outer(f).body if isinstance(n,ast.Try)).body
  old_body=body(old_exec);new_body=body(new_exec)
  start=lambda nodes:next(i for i,n in enumerate(nodes) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='reply' for t in n.targets))
  stop=lambda nodes:next(i for i,n in enumerate(nodes) if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=='group')
  self.assertEqual([dump(n) for n in old_body[start(old_body):stop(old_body)]],[dump(n) for n in new_body[start(new_body):stop(new_body)]])

 def test_exact_recovery_lookat_baseline_and_stale_hook_cases(self):
  import types
  with tempfile.TemporaryDirectory(prefix='noimage18-baseline-',dir=m.SCRATCH) as td:
   td=Path(td)
   helper=types.SimpleNamespace(LOOKAT=m.LOOKAT_BASELINE,HOOK_LOG=td/'hook.log',HOOK_OUTPUT=td/'hook.jsonl')
   row=m.verify_private_artifacts(helper)
   self.assertEqual(row['lookat_path'],str(m.LOOKAT_BASELINE.resolve()))
   self.assertEqual(row['lookat_sha256'],m.LOOKAT_BASELINE_SHA)
   wrong=types.SimpleNamespace(LOOKAT=td/'wrong-lookat.txt',HOOK_LOG=td/'hook.log',HOOK_OUTPUT=td/'hook.jsonl')
   with self.assertRaisesRegex(ValueError,'sole permitted recovery baseline'):
    m.verify_private_artifacts(wrong)
   real_sha=m.sha
   with patch.object(m,'sha',side_effect=lambda p:'0'*64 if Path(p).resolve()==m.LOOKAT_BASELINE.resolve() else real_sha(p)):
    with self.assertRaisesRegex(ValueError,'baseline missing or changed'):
     m.verify_private_artifacts(helper)
   helper.HOOK_LOG.write_text('stale',encoding='utf-8')
   with self.assertRaisesRegex(ValueError,'Stale recorder'):
    m.verify_private_artifacts(helper)
 def test_execute_admits_exact_baseline_then_stops_at_helper_preflight(self):
  import types,uuid
  nonce=uuid.uuid4().hex
  out=m.SCRATCH/('noimage18-preflight-boundary-'+nonce)
  plan_path=m.SCRATCH/(out.name+'-plan.json')
  plan=m.prepare(out,DEMO,m.FINAL_DEMO_SHA)
  self.assertEqual(plan['private_artifact_admission']['lookat_sha256'],m.LOOKAT_BASELINE_SHA)
  plan_path.write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
  fixture_census=m.SCRATCH/'final-198f-noimage-v17-maintained-root'/'before-host.json'
  census=json.loads(fixture_census.read_text(encoding='utf-8-sig'))
  self.assertEqual(census['schema'],'conversion-lane-read-only-census.14188.v2')
  self.assertEqual(census['occupancy_and_known_baselines_clear'],True)
  self.assertEqual(census['ports'],[])
  self.assertTrue(all(row['matches'] for row in census['baselines']))
  calls=[]
  class PreflightBoundary(Exception): pass
  def run(argv,*args,**kwargs):
   argv=[str(x) for x in argv];calls.append(argv)
   if len(calls)==1:
    self.assertEqual(argv[:4],[str(m.PW),'-NoProfile','-File',str(m.CENSUS)])
    Path(argv[-1]).write_text(json.dumps(census),encoding='utf-8')
    return types.SimpleNamespace(returncode=0,stdout='',stderr='')
   self.assertIn(str(m.OWNED),argv)
   self.assertEqual(argv[-1],'preflight')
   raise PreflightBoundary('stubbed before helper process dispatch')
  with patch.object(m.subprocess,'run',side_effect=run):
   with self.assertRaisesRegex(PreflightBoundary,'stubbed before helper'):
    m.execute(plan_path,m.sha(plan_path))
  self.assertEqual(len(calls),2)
  self.assertFalse(any(argv[-1]=='launch' for argv in calls))
  receipt=json.loads((out/'validation-receipt.json').read_text())
  self.assertFalse(receipt['closed'])
  self.assertFalse((out/'session.json').exists())
  self.assertFalse((out/'launch-invocation.json').exists())
  self.assertTrue((out/'before-host-invocation.json').is_file())

if __name__=='__main__':unittest.main(verbosity=2)
