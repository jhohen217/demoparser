"""Re-admit actual names producer output; preserve the original transaction."""
import ast, copy, importlib.util, sys, tempfile, unittest
from pathlib import Path

def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module
    spec.loader.exec_module(module);return module

ROOT=Path(__file__).resolve().parents[2]
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
selector=load(HERE/'select_reciprocal_named_chase_14188_v2.py','selector2_test')
fixture=load(Path(__file__).with_name('test_read_owned_controller_names_14188_v2.py'),'selector2_names_fixture')

class Tests(unittest.TestCase):
    def evidence(self):
        case=fixture.Tests()
        with tempfile.TemporaryDirectory(dir=ROOT/'.scratch') as td,case.setup_io():
            result=fixture.m.capture(case.args(Path(td)/'names.json'))
        data={'cs2_pid':1,'expected_process_start_utc_ticks':123,'owner_token':fixture.OWNER['owner_token']}
        return result,data
    def test_actual_time_changed_evidence_readmitted_without_process_reads(self):
        result,data=self.evidence()
        self.assertFalse(result['strict_client_cursor_equal'])
        row=selector.admit_names(result,298,data)
        self.assertEqual(row['name'],'fixture')
    def test_forged_engine_state_owner_and_clock_join_rejected(self):
        result,data=self.evidence()
        for mutation in ('predicate','owner','clock_join','strict','source'):
            with self.subTest(mutation=mutation):
                changed=copy.deepcopy(result)
                if mutation=='predicate':
                    for row in changed['engine_pause_two_pass']['observations']:
                        row['engine']['playerFields']['controller_state_i32']=-1
                elif mutation=='owner':
                    for row in changed['engine_pause_two_pass']['observations']:
                        row['context']['owner']['created_utc_ticks']=456
                elif mutation=='clock_join':changed['raw_clock_bracket'][0]['client_tick']+=1
                elif mutation=='strict':changed['strict_client_cursor_equal']=True
                elif mutation=='source':changed['engine_pause_two_pass']['source_pins'][str(selector.PAUSE_HELPER)]='0'*64
                with self.assertRaises(ValueError):selector.admit_names(changed,298,data)
    def test_selection_transaction_AST_identical_to_original(self):
        def select(path):
            return next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='select')
        self.assertEqual(ast.dump(select(Path(selector.__file__))),
                         ast.dump(select(HERE/'select_reciprocal_named_chase_14188_v1.py')))

if __name__=='__main__':unittest.main(verbosity=2)
