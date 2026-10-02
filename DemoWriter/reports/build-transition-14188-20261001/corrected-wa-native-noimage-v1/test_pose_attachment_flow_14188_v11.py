"""Execute actual frozen successors; inherited external-effect mocks only."""
import types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
modules=[]
original_read_text=Path.read_text
def fixture_text(p,*args,**kwargs):
    text=original_read_text(p,*args,**kwargs)
    if p.name=='test_named_weapon_attachment_14188_v1.py':
        text=text.replace('class Net:\n','class Net:\n                sock=None\n                def drain(self,seconds):return ""\n')
        text=text.replace('def connect(self):pass','def connect(self):self.sock=object()').replace("def close(self):events.append('netclose')","def close(self):self.sock=None;events.append('netclose')")
    return text
for file,old,new in [('test_context_pose_flow_14188_v6.py','run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v11.py'),('test_named_attachment_flow_14188_v4.py','run_named_weapon_attachment_14188_v4.py','run_named_weapon_attachment_14188_v6.py')]:
    p=HERE/file;t=p.read_text().replace(old,new).replace('corrected-combined-context-pose-run.14188.v6','corrected-combined-context-pose-run.14188.v11').replace('named-weapon-attachment-run.14188.v4','named-weapon-attachment-run.14188.v6')
    if file=='test_context_pose_flow_14188_v6.py':
        t=t.replace('self.tick=1547;self.commands=[]','self.tick=1547;self.commands=[];self.sock=None').replace('def connect(self):pass','def connect(self):self.sock=object()').replace('def close(self):pass','def close(self):self.sock=None').replace('    def stable_tick(self,*a):','    def drain(self,seconds):return ""\n    def stable_tick(self,*a):')
    module=types.ModuleType('actual_eleven_flow_'+file.removesuffix('.py'));module.__file__=str(p)
    with patch.object(Path,'read_text',fixture_text):exec(compile(t,str(p),'exec'),module.__dict__)
    modules.append(module)
if __name__=='__main__':
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules);r=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not r.wasSuccessful())
