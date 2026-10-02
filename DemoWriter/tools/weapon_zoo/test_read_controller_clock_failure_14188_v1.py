import importlib.util,json,struct,sys,tempfile,unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SOURCE=Path(__file__).with_name('read_controller_clock_failure_14188_v1.py')
s=importlib.util.spec_from_file_location('controller_clock_failure_test',SOURCE)
m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
controller=m.load(m.CONTROLLER,'real_controller_failure_test')
sys.path.insert(0,str(m.ROOT/'tools'))
import native_build_14188 as build
OriginalReader=build.Reader
CLIENT=0x100000000;ENGINE=0x200000000;POINTER=0x300000000

class MemoryReader(OriginalReader):
    change='time'
    last=None
    def __init__(self,pid):
        type(self).last=self;self.handle=1;self.closed=False;self.read_count=0;self.frame_reads=0
        self.k=SimpleNamespace(QueryFullProcessImageNameW=self.query)
    def query(self,handle,flags,buffer,length):
        buffer.value=str(controller.load(controller.WORLD,'fixture_world_path').owned.EXE);return True
    def read(self,address,size):
        self.read_count+=1
        if address==CLIENT+0x22D75D:return bytes.fromhex('488b0534e7ff01')
        if address==CLIENT+0x222BE98:return struct.pack('<Q',POINTER)
        if address==POINTER+4:
            self.frame_reads+=1;return struct.pack('<i',self.frame_reads)
        if address==POINTER+0x30:return struct.pack('<f',100+(0.25 if self.change=='time' and self.frame_reads>=2 else 0))
        if address==POINTER+0x44:return struct.pack('<i',6000+(1 if self.change=='tick' and self.frame_reads>=2 else 0))
        raise AssertionError((address,size))
    def module_sha256(self,base):
        return Path('client.dll'),build.CLIENT_SHA256
    def verified_engine2_service(self,base):return None,123,None,None
    def close(self):self.closed=True

class Query:
    def __call__(self,handle,flags,buf,length):
        import read_owned_body_context_14188_v7 as owned
        buf.value=str(owned.EXE);return True

class Tests(unittest.TestCase):
    def args(self,output):
        return ['--pid','1','--expected-process-start-utc-ticks','123','--owner-token','n14185_owner_fixture','--output',str(output)]
    def actual_capture_fixture(self,change):
        import read_owned_body_context_14188_v7 as owned
        MemoryReader.change=change
        # Only OS/process and memory I/O are replaced; original controller capture,
        # main, held guard and original 50ms clock method execute unchanged.
        MemoryReader.query=Query()
        stack=ExitStack()
        stack.enter_context(patch.object(build,'Reader',MemoryReader))
        stack.enter_context(patch.object(owned,'owned_process',return_value={'created_utc_ticks':123}))
        stack.enter_context(patch.object(owned,'loaded_modules',return_value={
            'client.dll':(CLIENT,owned.GAME/'csgo/bin/win64/client.dll'),
            'engine2.dll':(ENGINE,owned.GAME/'bin/win64/engine2.dll')}))
        return stack
    def check_movement(self,change,key):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            output=Path(td)/'names.json'
            with self.actual_capture_fixture(change):
                with self.assertRaisesRegex(ValueError,'Held cursor required'):
                    m.invoke(controller,self.args(output),output)
            reader=MemoryReader.last
            self.assertTrue(reader.closed);self.assertIsNone(sys.getprofile())
            data=json.loads(Path(str(output)+'.failure.json').read_text())
            self.assertEqual(data['clock_return_observations'][0]['changed_cursor_fields'],[key])
            self.assertEqual(len(data['clock_return_observations']),1)
            self.assertIn('first',data['clock_return_observations'][0]['existing_locals'])
            self.assertIn('second',data['clock_return_observations'][0]['existing_locals'])
            self.assertFalse(data['acceptance']);self.assertEqual(data['additional_process_reads'],0)
            self.assertEqual(reader.read_count,10);self.assertFalse(output.exists())
    def test_original_time_only_failure_retained(self):self.check_movement('time','time')
    def test_original_tick_change_failure_retained(self):self.check_movement('tick','native_tick')
    def test_success_original_main_output_unchanged(self):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            output=Path(td)/'names.json'
            def capture(args):
                reader=MemoryReader(args.pid);reader.change='none'
                try:return {'clock':reader.verified_client_clock(CLIENT)[0],'acceptance':False}
                finally:reader.close()
            with patch.object(controller,'capture',capture):m.invoke(controller,self.args(output),output)
            self.assertTrue(json.loads(output.read_text())['clock']['paused'])
            self.assertFalse(Path(str(output)+'.failure.json').exists());self.assertIsNone(sys.getprofile())
    def test_sidecar_failure_preserves_original_and_profile_cleanup(self):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            output=Path(td)/'names.json'
            with self.actual_capture_fixture('time'),patch.object(m.safe,'save_failure',side_effect=OSError('disk fixture')):
                with self.assertRaisesRegex(ValueError,'Held cursor required'):m.invoke(controller,self.args(output),output)
            self.assertTrue(MemoryReader.last.closed);self.assertIsNone(sys.getprofile())
    def test_foreign_profiler_rejected_without_changing_it(self):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            profiler=lambda *args:None
            sys.setprofile(profiler)
            try:
                with patch.object(controller,'main',side_effect=AssertionError('called')) as main:
                    with self.assertRaisesRegex(ValueError,'Existing profiler'):m.invoke(controller,[],Path(td)/'n.json')
                    main.assert_not_called();self.assertIs(sys.getprofile(),profiler)
            finally:sys.setprofile(None)
    def test_unsafe_existing_output_prevents_original_main(self):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            existing=Path(td)/'names.json';existing.write_text('{}')
            with patch.object(controller,'main',side_effect=AssertionError('called')) as main:
                for output in [existing,m.ROOT/'reports/unsafe-names.json']:
                    with self.assertRaises(ValueError):m.invoke(controller,[],output)
                main.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
