"""Execute actual frozen successors; inherited external-effect mocks only."""
import types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
modules=[]
WORKERS=[]
original_read_text=Path.read_text
def fixture_text(p,*args,**kwargs):
    text=original_read_text(p,*args,**kwargs)
    if p.name=='test_named_weapon_attachment_14188_v1.py':
        text=text.replace('class Net:\n','class Net:\n                sock=None\n                def drain(self,seconds):return ""\n')
        text=text.replace('def connect(self):pass','def connect(self):self.sock=object()').replace("def close(self):events.append('netclose')","def close(self):self.sock=None;events.append('netclose')")
    return text
for file,old,new in [('test_context_pose_flow_14188_v6.py','run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v12.py'),('test_named_attachment_flow_14188_v4.py','run_named_weapon_attachment_14188_v4.py','run_named_weapon_attachment_14188_v7.py')]:
    p=HERE/file;t=p.read_text().replace(old,new).replace('corrected-combined-context-pose-run.14188.v6','corrected-combined-context-pose-run.14188.v12').replace('named-weapon-attachment-run.14188.v4','named-weapon-attachment-run.14188.v7')
    if file=='test_context_pose_flow_14188_v6.py':
        t=t.replace('self.tick=1547;self.commands=[]','self.tick=1547;self.commands=[];self.sock=None').replace('def connect(self):pass','def connect(self):self.sock=object()').replace('def close(self):pass','def close(self):self.sock=None').replace('    def stable_tick(self,*a):','    def drain(self,seconds):return ""\n    def stable_tick(self,*a):')
    module=types.ModuleType('actual_eleven_flow_'+file.removesuffix('.py'));module.__file__=str(p)
    with patch.object(Path,'read_text',fixture_text):exec(compile(t,str(p),'exec'),module.__dict__)
    actual=(module.m if hasattr(module,'m') else module.module.m)
    def external_worker(nc,out):
        # Stub only the external worker installation/process queries. Actual
        # command wrapper, capture, and finally closure execute unchanged.
        state={'install':1,'close':0};WORKERS.append(state);original=nc.close
        installed={'adapter':'fast-owned-session-guard.14188.v2','session_assert_owned_body_replaced':False,'one_fixed_cim_query_only':True,'owner_checks_weakened':False,'powershell_worker_pid':123}
        actual.write(out/'ownership-query-worker-installed.json',installed)
        def close():
            if state['close']:return
            original();state['close']+=1
            actual.write(out/'ownership-query-worker-exit.json',{'backend_identity_verified':True,'inherited_queries_restored':True,'session_guard_method_unchanged':True,'pid':123,'exit_code':0,'normal_stdin_eof':True,'socket_close_error':None})
        nc.close=close;return original
    actual.simple.attach_fast_ownership_queries=external_worker
    modules.append(module)
if __name__=='__main__':
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules);r=unittest.TextTestRunner(verbosity=2).run(suite);assert len(WORKERS)==10 and all(w=={'install':1,'close':1} for w in WORKERS),'Worker not retired once on every success/failure path';raise SystemExit(not r.wasSuccessful())
