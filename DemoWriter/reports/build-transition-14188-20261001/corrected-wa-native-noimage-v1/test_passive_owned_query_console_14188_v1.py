"""Actual helper factory and guard; only worker, kernel, sockets and netstat I/O mocked."""
import copy,json,socket,subprocess,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import owned_passive_pose_helper_14188_v2 as pose
import passive_owned_query_console_14188_v1 as a
HERE=Path(__file__).resolve().parent
PLAN=HERE.parent/'two-tick-geometry-cpu-checkpoint-v1/pose16-root-plan.json'
class Worker:
    def __init__(self):
        self.executable=a.WORKER_EXE;self.closed=False;self.close_calls=0;self.ticks=9876;self.ports={123};self.commands=[]
        self.rows=[{'ProcessId':123,'Name':'cs2.exe','CreationDate':'EXACT_CREATION','ExecutablePath':'CPU','CommandLine':'+echo cpu_exact_token'}]
        self.proc=types.SimpleNamespace(pid=90001,poll=lambda:0 if self.closed else None)
    def query_json(self,command):
        if command!=a.fast.PROCESS_CENSUS_COMMAND:raise ValueError('Wrong worker query')
        self.commands.append(command);return copy.deepcopy(self.rows)
    def close(self):self.closed=True;self.close_calls+=1;return {'pid':90001,'exit_code':0,'normal_stdin_eof':True}
class Sock:
    def __init__(self,error=False):self.pending=b'';self.closed=False;self.error=error
    def settimeout(self,t):pass
    def sendall(self,b):
        if b.startswith(b'echo '):self.pending=b"Marked tick 1549 in 'candidate.dem'\n"+b[5:]
    def recv(self,n):
        if self.pending:r=self.pending;self.pending=b'';return r
        raise socket.timeout()
    def close(self):
        self.closed=True
        if self.error:raise OSError('socket close failure')
class Tests(unittest.TestCase):
    def factory(self):
        p=json.loads(PLAN.read_text());h=pose.load_helper(Path(p['candidate']),p['candidate_sha256']);session=h.Session.__new__(h.Session);session.port=31402;session.data={'cs2_pid':123,'owner_token':'cpu_exact_token','cs2_creation':'EXACT_CREATION','expected_process_start_utc_ticks':9876};return h,h.NetCon(session),Worker()
    def io(self,w):
        return patch.object(a.fast,'CimWorker',return_value=w),patch.object(a.fast,'process_start_utc_ticks',side_effect=lambda pid:w.ticks)
    def test_actual_module_qualification_and_console_body_namespace_preserved(self):
        h,nc,w=self.factory();method=h.Session.assert_owned;entry=a.console_entry(h)
        self.assertIs(h.Session.assert_owned,method);self.assertIsNot(entry.__globals__,a.simple.__dict__);self.assertIs(entry.__globals__['refresh_owned_connection'],a.simple.refresh_owned_connection)
        def shape(c):return (c.co_code,c.co_names,c.co_varnames,c.co_cellvars,c.co_freevars,tuple(shape(x) if isinstance(x,types.CodeType) else x for x in c.co_consts))
        self.assertEqual(shape(entry.__code__),shape(a.simple.record_console_commands.__code__))
    def test_actual_guard_success_rejections_and_exact_restoration(self):
        h,nc,w=self.factory();method=h.Session.assert_owned;old_ticks=h.process_start_utc_ticks;old_query=h.base.ps_json;p1,p2=self.io(w)
        with tempfile.TemporaryDirectory(prefix='passive-query-cpu-',dir=pose.ROOT/'.scratch') as td,p1,p2,patch.object(subprocess,'run',side_effect=lambda *args,**kw:types.SimpleNamespace(stdout=''.join(' TCP 127.0.0.1:31402 0.0.0.0:0 LISTENING '+str(pid)+'\n' for pid in w.ports))):
            a.attach(h,nc,Path(td));original=copy.deepcopy(w.rows);nc.session.assert_owned()
            cases=[([],9876,{123}),([dict(original[0],CreationDate='REUSED')],9876,{123}),([dict(original[0],CommandLine='+echo foreign')],9876,{123}), (original,9877,{123}), (original+[dict(original[0],ProcessId=456,Name='HLAE.exe')],9876,{123}), (original,9876,{456})]
            for rows,ticks,ports in cases:
                w.rows,w.ticks,w.ports=rows,ticks,ports
                with self.assertRaises(SystemExit):nc.session.assert_owned()
            nc.close();nc.close();self.assertTrue(w.closed);self.assertEqual(w.close_calls,1);self.assertIs(h.Session.assert_owned,method);self.assertIs(h.process_start_utc_ticks,old_ticks);self.assertIs(h.base.ps_json,old_query)
            r=json.loads((Path(td)/'passive-query-worker-exit.json').read_text());self.assertTrue(r['inherited_queries_restored']);self.assertTrue(r['session_guard_method_unchanged']);self.assertTrue(r['normal_stdin_eof'])
    def test_foreign_base_and_forged_query_refused_before_worker(self):
        h,nc,w=self.factory()
        with patch.object(a.fast,'CimWorker',side_effect=AssertionError('Worker must not start')):
            with patch.object(h,'base',types.SimpleNamespace(__file__='C:/foreign.py')):
                with self.assertRaisesRegex(ValueError,'Foreign passive base'):a.qualify(h)
            old=h.base.game_processes;namespace=h.base.__dict__
            try:
                exec(compile("def game_processes():\n    return ps_json('FOREIGN_QUERY')\n",str(a.BASE),'exec'),namespace)
                with self.assertRaisesRegex(ValueError,'Actual base query code differs'):a.qualify(h)
            finally:namespace['game_processes']=old
    def test_installed_receipt_write_failure_atomic_restoration_and_worker_eof(self):
        h,nc,w=self.factory();method=h.Session.assert_owned;old_ticks=h.process_start_utc_ticks;old_query=h.base.ps_json;p1,p2=self.io(w)
        with p1,p2,patch.object(a,'write',side_effect=OSError('installed receipt failed')):
            with self.assertRaisesRegex(OSError,'installed receipt failed'):a.attach(h,nc,HERE)
        self.assertTrue(w.closed);self.assertIs(h.Session.assert_owned,method);self.assertIs(h.process_start_utc_ticks,old_ticks);self.assertIs(h.base.ps_json,old_query)
    def test_changed_backend_not_overwritten_worker_still_retires(self):
        h,nc,w=self.factory();old_ticks=h.process_start_utc_ticks;old_query=h.base.ps_json;p1,p2=self.io(w);foreign=lambda _:[]
        with tempfile.TemporaryDirectory(prefix='passive-changed-cpu-',dir=pose.ROOT/'.scratch') as td,p1,p2:
            a.attach(h,nc,Path(td));h.base.ps_json=foreign
            try:
                with self.assertRaisesRegex(ValueError,'changed outside adapter'):nc.close()
                self.assertIs(h.base.ps_json,foreign);self.assertIs(h.process_start_utc_ticks,old_ticks);self.assertTrue(w.closed)
                r=json.loads((Path(td)/'passive-query-worker-exit.json').read_text());self.assertIn('backend_identity_error',r);self.assertFalse(r['inherited_queries_restored'])
            finally:h.base.ps_json=old_query
    def test_socket_close_error_retained_and_queries_restored(self):
        h,nc,w=self.factory();nc.sock=Sock(True);old_query=h.base.ps_json;p1,p2=self.io(w)
        with tempfile.TemporaryDirectory(prefix='passive-close-cpu-',dir=pose.ROOT/'.scratch') as td,p1,p2:
            a.attach(h,nc,Path(td))
            with self.assertRaisesRegex(OSError,'socket close failure'):nc.close()
            self.assertIs(h.base.ps_json,old_query);self.assertTrue(w.closed);r=json.loads((Path(td)/'passive-query-worker-exit.json').read_text());self.assertEqual(r['socket_close_error']['message'],'socket close failure');self.assertTrue(r['inherited_queries_restored'])
    def test_actual_console_overlap_journal_with_direct_guard_and_real_netcon_methods(self):
        h,nc,w=self.factory();nc.sock=Sock();p1,p2=self.io(w);original=a.simple.attach_fast_ownership_queries
        with tempfile.TemporaryDirectory(prefix='passive-console-cpu-',dir=pose.ROOT/'.scratch') as td,p1,p2,patch.object(socket,'create_connection',side_effect=lambda *args,**kwargs:Sock()),patch.object(subprocess,'run',return_value=types.SimpleNamespace(stdout=' TCP 127.0.0.1:31402 0.0.0.0:0 LISTENING 123\n')):
            a.record_console_commands(h,nc,Path(td),nc.session.assert_owned);reply=nc.command(['demo_marktick'],timeout=1);self.assertIn('Marked tick 1549',reply);nc.close()
            r=json.loads((Path(td)/'console-command-00001.json').read_text());self.assertEqual(r['dispatch_count'],1);self.assertTrue(r['overlapping_connection_handoff']);self.assertEqual(r['reply'],reply);self.assertEqual(r['pre_dispatch_unsolicited'],'');self.assertTrue(w.closed);self.assertIs(a.simple.attach_fast_ownership_queries,original)
    def test_native_birth_error_preserves_original_called_process_error_category(self):
        h,nc,w=self.factory()
        with tempfile.TemporaryDirectory(prefix='passive-birth-cpu-',dir=pose.ROOT/'.scratch') as td,patch.object(a.fast,'CimWorker',return_value=w),patch.object(a.fast,'process_start_utc_ticks',side_effect=a.fast.FastGuardError('birth unavailable')):
            a.attach(h,nc,Path(td))
            with self.assertRaises(subprocess.CalledProcessError):h.process_start_utc_ticks(123)
            nc.close()
if __name__=='__main__':unittest.main(verbosity=2)
