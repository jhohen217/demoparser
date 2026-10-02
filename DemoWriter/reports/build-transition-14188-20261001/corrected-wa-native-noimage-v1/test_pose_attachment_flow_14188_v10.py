"""Inherited actual production flow, only external effects mocked."""
import types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
modules=[]
for file,old,new in [('test_context_pose_flow_14188_v6.py','run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v10.py'),('test_named_attachment_flow_14188_v4.py','run_named_weapon_attachment_14188_v4.py','run_named_weapon_attachment_14188_v5.py')]:
    p=HERE/file;t=p.read_text().replace(old,new).replace('corrected-combined-context-pose-run.14188.v6','corrected-combined-context-pose-run.14188.v10').replace('named-weapon-attachment-run.14188.v4','named-weapon-attachment-run.14188.v5')
    module=types.ModuleType('actual_ten_flow_'+file.removesuffix('.py'));module.__file__=str(p);exec(compile(t,str(p),'exec'),module.__dict__);modules.append(module)
if __name__=='__main__':
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules);r=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not r.wasSuccessful())
