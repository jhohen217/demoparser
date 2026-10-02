import ast,types,hashlib,json,tempfile,unittest
from pathlib import Path
SOURCE=Path('H:/ag2-parity/native-finalization-20260930/owned-native-import-run-14188-cpu-v9-v8-producer-bound/inputs/helper/ag2-current-native-pose-capture.py')
class Tests(unittest.TestCase):
    def run_finish(self,mode='normal'):
        with tempfile.TemporaryDirectory(prefix='pose-finish-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            out=Path(tmp);config=out/'lookat.txt';config.write_bytes(b'current-neutral-fixture');backup=out/'lookat-original.txt';backup.write_bytes(b'original-neutral-fixture');events=[]
            h=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
            data={'cs2_pid':12,'demo_path':str(Path('C:/explicit-final.dem')),'demo_sha256_pin':'a'*64,'lookat_original_sha256':h(backup),'config_allowed_sha256':[h(config)],'lookat_existed_before':True,'owner_token':'fixture'}
            class Session:
                def __init__(self,*a):self.data=data
                def assert_owned(self):events.append('exact_owned')
                def save(self):pass
                def log(self,text):events.append(text)
            class Net:
                def __init__(self,*a):pass
                def connect(self):events.append('connect')
                def command(self,c,timeout):
                    events.append(c)
                    if mode=='netcon-close':raise ConnectionResetError('quit connection closed')
                    return 'quit'
                def close(self):events.append('close')
            def owned(s,p):
                if mode=='foreign':raise SystemExit('foreign game process')
                return {'owned_fixture':True}
            def wait(s,p,t):
                events.append('wait_exact_absence')
                if mode=='timeout':raise TimeoutError('still owned')
                if mode=='external-config':config.write_bytes(b'foreign-edit-fixture')
            tree=ast.parse(SOURCE.read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='cmd_finish');calls=[ast.unparse(n.func) for n in ast.walk(node) if isinstance(n,ast.Call)]
            self.assertFalse(any('terminate' in c.lower() or 'stop_pid' in c.lower() or 'taskkill' in c.lower() for c in calls))
            ns={'Session':Session,'NetCon':Net,'owned_game_process':owned,'wait_for_owned_exit':wait,'sha256':h,'hashlib':hashlib,'LOOKAT':config,'now':lambda:'cpu-fixture'};exec(compile(ast.Module(body=[node],type_ignores=[]),str(SOURCE),'exec'),ns)
            a=types.SimpleNamespace(out=out,port=31402,demo_path=Path('C:/explicit-final.dem' if mode!='wrong-demo' else 'C:/wrong.dem'),demo_digest='a'*64)
            fail=None
            try:ns['cmd_finish'](a)
            except BaseException as ex:fail=ex
            return data,config.read_bytes(),events,fail
    def test_actual_finish_quit_then_exact_absence_then_restore(self):
        d,c,e,ex=self.run_finish();self.assertIsNone(ex);self.assertTrue(d['lookat_restored']);self.assertIsNone(d['cs2_pid']);self.assertEqual(c,b'original-neutral-fixture');self.assertIn(['quit'],e);self.assertIn('wait_exact_absence',e)
    def test_actual_timeout_preserves_live_custody_and_config(self):
        d,c,e,ex=self.run_finish('timeout');self.assertIsInstance(ex,SystemExit);self.assertEqual(d['cs2_pid'],12);self.assertEqual(c,b'current-neutral-fixture');self.assertNotIn('lookat_restored',d)
    def test_actual_foreign_process_refuses_before_quit_restore(self):
        d,c,e,ex=self.run_finish('foreign');self.assertIsInstance(ex,SystemExit);self.assertNotIn(['quit'],e);self.assertEqual(c,b'current-neutral-fixture')
    def test_actual_wrong_demo_refuses_before_control(self):
        d,c,e,ex=self.run_finish('wrong-demo');self.assertIsInstance(ex,SystemExit);self.assertNotIn('connect',e)
    def test_actual_netcon_exit_requires_exact_absence(self):
        d,c,e,ex=self.run_finish('netcon-close');self.assertIsNone(ex);self.assertTrue(d['finish_attempt']['quit_exception_exit_verified']);self.assertIn('wait_exact_absence',e)
    def test_actual_external_config_is_preserved_after_exit(self):
        d,c,e,ex=self.run_finish('external-config');self.assertIsInstance(ex,SystemExit);self.assertEqual(c,b'foreign-edit-fixture');self.assertNotIn('lookat_restored',d)
if __name__=='__main__':unittest.main(verbosity=2)
