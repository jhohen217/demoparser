"""Frozen external-effect fixtures execute additive production successors."""
import types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
modules=[]
for file,old,new in [('test_context_pose_flow_14188_v6.py','run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v9.py'),('test_named_weapon_attachment_14188_v1.py','run_named_weapon_attachment_14188_v1.py','run_named_weapon_attachment_14188_v3.py'),('test_export_context_recipe_inputs_14188_v2.py','export_context_recipe_inputs_14188_v2.py','export_context_recipe_inputs_14188_v4.py')]:
    p=HERE/file;source=p.read_text().replace(old,new).replace('corrected-combined-context-pose-run.14188.v6','corrected-combined-context-pose-run.14188.v9')
    if file=='test_named_weapon_attachment_14188_v1.py':source=source.replace('self.assertEqual(len(manifest),11)','self.assertEqual(len(manifest),12)')
    m=types.ModuleType('actual_successor_'+file.removesuffix('.py'));m.__file__=str(p);exec(compile(source,str(p),'exec'),m.__dict__);modules.append(m)
if __name__=='__main__':
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules);result=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not result.wasSuccessful())
