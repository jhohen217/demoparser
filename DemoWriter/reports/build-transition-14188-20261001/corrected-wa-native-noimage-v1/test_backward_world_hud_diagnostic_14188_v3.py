import ast,copy,hashlib,importlib.util,inspect,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
SOURCE=HERE/'run_backward_world_hud_diagnostic_14188_v3.py'
RAW=HERE.parents[2]/'.scratch/final-14188-backward-hud-world-v2-root/backward-1549-target-298.json'
def load(p,name):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m=load(SOURCE,'diag_v3')
class Tests(unittest.TestCase):
    def test_generation_and_protected_functions(self):
        b=load(HERE/'build_backward_world_hud_diagnostic_14188_v3.py','builder')
        self.assertEqual(SOURCE.read_text(),b.render())
        def functions(path):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef)}
        a=functions(b.PARENT);v=functions(SOURCE)
        self.assertEqual({k:x for k,x in a.items() if k not in ('prepare','execute')},{k:v[k] for k in a if k not in ('prepare','execute')})
        marker='    finally:\n        if attempted and'
        self.assertEqual(SOURCE.read_text().split(marker)[1],b.PARENT.read_text().split(marker)[1])
    def actual(self):
        raw=json.loads(RAW.read_text());self.assertIs(raw['comparison']['verified'],False)
        self.assertEqual(len(raw['comparison']['failures']),1)
        return raw
    def test_actual_volatile_comparison_retained_never_qualified(self):
        raw=self.actual()
        with patch.object(m,'numeric_checks',side_effect=AssertionError('must not qualify')),patch.object(m,'load',side_effect=AssertionError('must not audit')):
            result=m.diagnostic_checks(raw,{})
        self.assertFalse(result['pass']);self.assertFalse(result['presentation_prerequisites']['qualified'])
        self.assertEqual(result['raw_unqualified_comparison'],raw['comparison'])
    def test_typed_audit_refusal_retained(self):
        with patch.object(m,'numeric_checks',return_value={'pass':True}),patch.object(m,'load',return_value=types.SimpleNamespace(audit=lambda r:(_ for _ in ()).throw(ValueError('Unqualified active actor')))):
            r=m.diagnostic_checks({'comparison':{'verified':True}},{});self.assertFalse(r['pass']);self.assertEqual(r['presentation_prerequisites']['error_type'],'ValueError')
    def test_non_typed_error_fatal(self):
        with patch.object(m,'numeric_checks',return_value={'pass':True}),patch.object(m,'load',side_effect=OSError('source unreadable')):
            with self.assertRaises(OSError):m.diagnostic_checks({'comparison':{'verified':True}},{})
    def production_snapshot(self,raw,wrong_observer=False,tick_failure=False):
        tree=ast.parse(SOURCE.read_text());execute=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='execute')
        snapshot=next(n for n in execute.body if isinstance(n,ast.FunctionDef) and n.name=='snapshot')
        receipt={'snapshots':[]};owned=[];ticks=[]
        data=copy.deepcopy(raw)
        if wrong_observer:data['observer_target_is_census_target']=False
        with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            def call(argv,label):
                Path(argv[argv.index('--output')+1]).write_text(json.dumps(data))
            def exact(nc,tick):
                if tick_failure:raise ValueError('Exact tick bracket differs')
                ticks.append(tick)
            env=dict(vars(m),nc=object(),sess=types.SimpleNamespace(assert_owned=lambda:owned.append(True),data={'cs2_pid':1,'expected_process_start_utc_ticks':2,'owner_token':'owned'}),out=Path(tmp),plan={'source_expected':{'1549':{}},'owned_collection_cap':16,'global_HUD_collection_cap':64},receipt=receipt,call=call,exact_tick=exact)
            exec(compile(ast.fix_missing_locations(ast.Module(body=[snapshot],type_ignores=[])),str(SOURCE),'exec'),env)
            env['snapshot'](1549,298,'actual-raw')
            self.assertEqual(ticks,[1549,1549]);self.assertEqual(len(owned),1)
        return receipt
    def test_actual_production_snapshot_retains_raw_and_continues(self):
        receipt=self.production_snapshot(self.actual());self.assertEqual(len(receipt['snapshots']),1)
        self.assertFalse(receipt['snapshots'][0]['checks']['pass']);self.assertTrue(receipt['snapshots'][0]['diagnostic_only'])
        self.assertFalse(receipt['snapshots'][0]['checks']['presentation_prerequisites']['qualified'])
    def test_actual_production_wrong_observer_fatal(self):
        with self.assertRaisesRegex(ValueError,'Controlled chase target'):self.production_snapshot(self.actual(),wrong_observer=True)
    def test_actual_production_wrong_clock_fatal(self):
        with self.assertRaisesRegex(ValueError,'Exact tick'):self.production_snapshot(self.actual(),tick_failure=True)
if __name__=='__main__':unittest.main()
