import ast, importlib.util, json, sys, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
RUNNER=Path(__file__).with_name('run_named_weapon_attachment_14188_v17.py')
spec=importlib.util.spec_from_file_location('attachment17_prepare_under_test',RUNNER)
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
PLAN=Path(__file__).with_name('attachment17-awp-candidate-plan-v1.json')

class Attachment17CandidatePrepareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.plan=json.loads(PLAN.read_text(encoding='utf-8'))

    def test_candidate_uses_original_parent_binding_and_new_parser_pin(self):
        p=self.plan
        regenerated=m.prepare(Path(p['output']),Path(p['candidate']),p['candidate_sha256'],Path(p['schedule']),
                             p['kind'],Path(p['proof']),p['proof_sha256'],p.get('source_kind','standard'))
        self.assertEqual(regenerated,p)
        self.assertEqual(p['kind'],'diagnostic')
        self.assertEqual(p['source_kind'],'standard')
        self.assertIsNone(p['reference_source_admission'])
        self.assertIn(str(m.SNAPSHOT_STDOUT),p['pins'])
        self.assertIn(str(m.SNAPSHOT_PROTOCOL_FIXTURE),p['pins'])
        self.assertEqual(p['candidate_sha256'],'8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893')

    def test_candidate_plan_retains_original_schedule_and_observer(self):
        self.assertEqual(self.plan['observer_control_index'],298)
        self.assertEqual(self.plan['backward_anchor_tick'],7750)
        self.assertEqual(self.plan['samples'][0]['target_index'],326)
        self.assertEqual(self.plan['samples'][0]['tick'],1549)
        self.assertEqual(self.plan['samples'][0]['steps'],[])

    def test_snapshot_dispatch_and_finalizers_match_v15(self):
        old=ast.parse(Path(__file__).with_name('run_named_weapon_attachment_14188_v15.py').read_text())
        new=ast.parse(RUNNER.read_text())
        def execute(tree):return next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='execute')
        old_exec,new_exec=execute(old),execute(new)
        def snapshot(node):
            return [n for n in ast.walk(node) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                    and n.func.id=='call' and any(isinstance(x,ast.Constant) and x.value=='snapshot' for x in ast.walk(n))]
        self.assertEqual(ast.dump(snapshot(old_exec)[0],include_attributes=False),ast.dump(snapshot(new_exec)[0],include_attributes=False))
        def finals(node):
            return [ast.dump(ast.Module(body=n.finalbody,type_ignores=[]),include_attributes=False)
                    for n in ast.walk(node) if isinstance(n,ast.Try) and n.finalbody]
        self.assertEqual(finals(old_exec),finals(new_exec))

if __name__=='__main__': unittest.main(verbosity=2)
