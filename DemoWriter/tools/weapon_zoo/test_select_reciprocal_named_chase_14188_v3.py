"""Re-admit actual names producer output; preserve the original transaction."""
import ast, copy, importlib.util, sys, tempfile, unittest
from pathlib import Path

def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module
    spec.loader.exec_module(module);return module

ROOT=Path(__file__).resolve().parents[2]
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
selector=load(HERE/'select_reciprocal_named_chase_14188_v3.py','selector3_test')
prior=load(HERE/'select_reciprocal_named_chase_14188_v2.py','selector2_reference')
fixture=load(Path(__file__).with_name('test_read_owned_controller_names_14188_v3.py'),'selector3_names_fixture')

class Tests(unittest.TestCase):
    def evidence(self,time_only=False):
        case=fixture.Tests()
        with tempfile.TemporaryDirectory(dir=ROOT/'.scratch') as td,case.setup_io(tick_changes=not time_only):
            result=fixture.m.capture(case.args(Path(td)/'names.json'))
        data={'cs2_pid':1,'expected_process_start_utc_ticks':123,'owner_token':fixture.OWNER['owner_token']}
        return result,data
    def test_actual_time_changed_evidence_readmitted_without_process_reads(self):
        result,data=self.evidence()
        self.assertFalse(result['strict_client_cursor_equal'])
        self.assertTrue(result['original_strict_guard_would_reject'])
        row=selector.admit_names(result,298,data)
        self.assertEqual(row['name'],'fixture')
    def test_time_only_difference_is_admitted_without_claiming_old_guard_would_reject(self):
        result,data=self.evidence(time_only=True)
        self.assertFalse(result['strict_client_cursor_equal'])
        self.assertFalse(result['original_strict_guard_would_reject'])
        self.assertEqual(result['original_strict_rejection_reasons'],[])
        self.assertIn('client_time_float32_changed',result['engine_pause_two_pass']['strict_equality_difference_fields'])
        self.assertEqual(selector.admit_names(result,298,data)['name'],'fixture')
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
                elif mutation=='clock_join':
                    changed['raw_clock_bracket'][0]=dict(changed['raw_clock_bracket'][0])
                    changed['raw_clock_bracket'][0]['client_tick']+=1
                elif mutation=='strict':changed['strict_client_cursor_equal']=True
                elif mutation=='source':changed['engine_pause_two_pass']['source_pins'][str(selector.PAUSE_HELPER)]='0'*64
                with self.assertRaises(ValueError):selector.admit_names(changed,298,data)
    def test_selection_transaction_AST_identical_except_diagnostic_metadata(self):
        def select(path):
            return next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='select')
        def normalized(path):
            class StripDiagnosticMetadata(ast.NodeTransformer):
                def visit_Assign(self,node):
                    if any(isinstance(t,ast.Name) and t.id=='record' for t in node.targets):return None
                    if any(isinstance(t,ast.Subscript) and isinstance(t.value,ast.Name) and t.value.id=='record' for t in node.targets) and isinstance(node.value,ast.Constant) and node.value.value is True:return None
                    return self.generic_visit(node)
            fn=select(path);fn=StripDiagnosticMetadata().visit(fn)
            return ast.dump(fn,include_attributes=False)
        self.assertEqual(normalized(Path(selector.__file__)),normalized(Path(prior.__file__)))

if __name__=='__main__':unittest.main(verbosity=2)
