"""Actual V1 name sampler and engine bracket; OS/entity I/O fixtures only."""
import importlib.util, json, sys, tempfile, unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

def load(path, name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module
    spec.loader.exec_module(module);return module

HERE=Path(__file__).parent
m=load(HERE/'read_owned_controller_names_14188_v2.py','names2_actual_test')
fixture=load(HERE/'test_engine_pause_two_pass_14188_v1.py','names2_engine_fixture')
CLIENT,ENGINE=fixture.CLIENT,fixture.ENGINE
PAWN,CONTROLLER,SYSTEM=0x400000000,0x400001000,0x500000000
PH,CH=(3<<15)|298,(4<<15)|20
OWNER={'created_utc_ticks':123,'owner_token':'n14185_owner_fixture'}
helper=None

class Reader(fixture.Memory):
    last=None
    change_name=False
    def __init__(self,pid):
        super().__init__();type(self).last=self
        self.put(PAWN+0x14bc,'I',CH)
        self.put(CONTROLLER+0x6bc,'I',PH);self.put(CONTROLLER+0x92c,'I',PH)
        for i,b in enumerate(b'fixture\0'):self.memory[CONTROLLER+0x6fc+i]=b
    def read(self,address,size):
        if self.change_name and address==CONTROLLER+0x6fc and self.frame>=6:
            return b'F'
        return super().read(address,size)
    def module_sha256(self,base):
        build=helper.raw.world.build
        return (Path('client.dll'),build.CLIENT_SHA256) if base==CLIENT else (Path('engine2.dll'),build.ENGINE2_SHA256)
    def verified_engine2_service(self,base):return None,SYSTEM,None,None
    def verified_client_entity_system(self,client,system):return {'client':client,'system':system}
    def verified_client_clock(self,client):
        return helper.raw.world.build.ReaderOriginalForFixture.verified_client_clock(self,client)

def identity(reader,system,index,client,size):
    return {'valid':True,'index':index,'handle':PH if index==298 else CH,
            'entity':hex(PAWN if index==298 else CONTROLLER),
            'rtti':{'name':'.?AVC_CSPlayerPawn@@' if index==298 else '.?AVCCSPlayerController@@'}}

class Tests(unittest.TestCase):
    def setup_io(self,changed=False):
        global helper
        helper=m.api();build=helper.raw.world.build;owned=helper.raw.world.owned
        modules={'client.dll':(CLIENT,owned.GAME/'csgo/bin/win64/client.dll'),
                 'engine2.dll':(ENGINE,owned.GAME/'bin/win64/engine2.dll')}
        stack=ExitStack()
        stack.enter_context(patch.object(build,'ReaderOriginalForFixture',build.Reader,create=True))
        stack.enter_context(patch.object(build,'Reader',Reader))
        stack.enter_context(patch.object(owned,'owned_process',return_value=dict(OWNER)))
        stack.enter_context(patch.object(owned,'loaded_modules',return_value=modules))
        stack.enter_context(patch.object(owned,'module_size',return_value=0x3000000))
        stack.enter_context(patch.object(helper.raw,'modules',return_value=modules))
        stack.enter_context(patch.object(helper.raw,'exact_executable',return_value={'path':str(owned.EXE.resolve()),'sha256':owned.EXE_SHA}))
        stack.enter_context(patch.object(helper.raw.world.census,'identity',side_effect=identity))
        stack.enter_context(patch.object(m,'api',return_value=helper))
        stack.enter_context(patch.object(Reader,'change_name',changed))
        return stack
    def args(self,output):
        return SimpleNamespace(pid=1,expected_process_start_utc_ticks=123,
                owner_token=OWNER['owner_token'],indices=[298],output=output)
    def test_actual_names_and_engine_bracket_accept_time_change_without_relabel(self):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td,self.setup_io():
            result=m.capture(self.args(Path(td)/'names.json'))
        self.assertTrue(Reader.last.closed)
        self.assertEqual(result['before'],result['after'])
        self.assertEqual(result['after'][0]['name'],'fixture')
        self.assertFalse(result['client_clock_anchor']['paused'])
        self.assertFalse(result['strict_client_cursor_equal'])
        self.assertTrue(result['engine_pause_two_pass']['engine_pause_qualified'])
        self.assertFalse(result['acceptance'])
    def test_actual_name_change_rejected_and_reader_closed(self):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td,self.setup_io(changed=True):
            with self.assertRaisesRegex(ValueError,'Two-pass collected state changed') as ex:
                m.capture(self.args(Path(td)/'names.json'))
        self.assertTrue(Reader.last.closed)
        evidence=ex.exception.engine_pause_two_pass_evidence
        self.assertNotEqual(evidence['first'],evidence['second'])
        self.assertFalse(evidence['acceptance'])
    def test_main_failure_retains_original_and_create_new_sidecar(self):
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td,self.setup_io(changed=True):
            output=Path(td)/'names.json'
            argv=[str(m.__file__),'--pid','1','--expected-process-start-utc-ticks','123',
                  '--owner-token',OWNER['owner_token'],'--indices','298','--output',str(output)]
            with patch.object(sys,'argv',argv):
                with self.assertRaisesRegex(ValueError,'Two-pass collected state changed'):m.main()
            self.assertFalse(output.exists())
            data=json.loads(Path(str(output)+'.failure.json').read_text())
            self.assertEqual(data['original_output'],str(output))
            self.assertFalse(data['acceptance'])
            self.assertEqual(len(data['engine_pause_two_pass']['observations']),3)

if __name__=='__main__':unittest.main(verbosity=2)
