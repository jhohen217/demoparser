import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode=True
PATH=Path(__file__).with_name('read_owned_pause_client_clock_14188_v1.py')
s=importlib.util.spec_from_file_location('test_owned_pause_clock',PATH)
m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
CLIENT=0x100000000;ENGINE=0x200000000;CLOCK=0x300000000;PLAYBACK=0x400000000

class FakeMemoryReader(m.world.build.Reader):
    def __init__(self,pid=1):
        self.closed=False;self.memory={};self.frames=0
        def put(a,fmt,v):
            for i,b in enumerate(struct.pack('<'+fmt,v)):self.memory[a+i]=b
        self.put=put
        put(CLIENT+0x222BE98,'Q',CLOCK)
        put(CLOCK+4,'i',0);put(CLOCK+0x30,'f',100);put(CLOCK+0x44,'i',6000)
        for i,b in enumerate(bytes.fromhex('488b0534e7ff01')):self.memory[CLIENT+0x22D75D+i]=b
        p=ENGINE+m.pause.RVA['player_object'];vt=ENGINE+m.pause.RVA['player_vtable']
        put(ENGINE+m.pause.RVA['player_global'],'Q',p);put(p,'Q',vt)
        put(ENGINE+m.pause.RVA['playback_global'],'Q',PLAYBACK)
        for slot,target in m.pause.VTABLE_SLOTS.items():put(vt+slot,'Q',ENGINE+target)
        for name,(off,kind) in m.pause.PLAYER_FIELDS.items():
            value=-1 if name=='pending_target_i32' else 1 if name in ('pause_mode_byte','pause_request_byte') else 0
            put(p+off,{'u8':'B','i32':'i','f32':'f'}[kind],value)
        for name,(off,kind) in m.pause.PLAYBACK_FIELDS.items():put(PLAYBACK+off,{'u8':'B','i32':'i','f32':'f'}[kind],0)
    def read(self,a,n):
        if a==CLOCK+4:
            self.frames+=1;self.put(CLOCK+4,'i',self.frames);self.put(CLOCK+0x30,'f',100+self.frames/64);self.put(CLOCK+0x44,'i',6000+self.frames)
        return bytes(self.memory[a+i] for i in range(n))
    def module_sha256(self,base):
        name='client.dll' if base==CLIENT else 'engine2.dll'
        path=m.world.owned.GAME/('csgo/bin/win64' if base==CLIENT else 'bin/win64')/name
        return path,m.world.build.CLIENT_SHA256 if base==CLIENT else m.world.build.ENGINE2_SHA256
    def close(self):self.closed=True

class PauseClockTests(unittest.TestCase):
    def test_real_read_snapshot_and_clock_keep_movement_and_raw_bits(self):
        reader=FakeMemoryReader();rows=m.collect(reader,CLIENT,ENGINE,0)
        self.assertEqual(len(rows),3)
        self.assertTrue(all(r['client_cursor_changed_fields']==['client_time','client_tick'] for r in rows))
        self.assertTrue(all(r['engine']['qualifiedPauseControllerPredicate']['predicateMet'] is True for r in rows))
        for r in rows:
            self.assertEqual(r['client_before']['client_time_f32_hex'],struct.pack('<f',r['client_before']['client_time']).hex())
            times=list(r['chronology_ns_from_start'].values());self.assertEqual(times,sorted(times))

    def test_existing_engine_vtable_guard_still_refuses(self):
        reader=FakeMemoryReader();reader.put(ENGINE+m.pause.RVA['player_object'],'Q',0)
        with self.assertRaisesRegex(m.pause.ReadFailure,'vptr differs'):m.collect(reader,CLIENT,ENGINE,0)

    def capture_fixture(self,reader,args,owner_after=None):
        owner={'created_utc_ticks':123,'owner_token':'n14185_owner_fixture','command_line_sha256':'x'}
        modules={'client.dll':(CLIENT,reader.module_sha256(CLIENT)[0]),'engine2.dll':(ENGINE,reader.module_sha256(ENGINE)[0])}
        from contextlib import ExitStack
        stack=ExitStack()
        stack.enter_context(patch.object(m.world.build,'Reader',return_value=reader))
        stack.enter_context(patch.object(m.world.owned,'owned_process',side_effect=[owner,owner_after or owner]))
        stack.enter_context(patch.object(m.world.owned,'loaded_modules',return_value=modules))
        stack.enter_context(patch.object(m,'exact_executable',return_value={'path':str(m.world.owned.EXE),'sha256':m.world.owned.EXE_SHA}))
        return stack

    def test_actual_capture_retains_false_client_pause_and_closes(self):
        reader=FakeMemoryReader()
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            args=SimpleNamespace(pid=1,expected_process_start_utc_ticks=123,owner_token='n14185_owner_fixture',interval_ms=0,output=Path(td)/'clock.json')
            with self.capture_fixture(reader,args):result=m.capture(args)
            self.assertFalse(result['client_clock_anchor_before']['paused'])
            self.assertFalse(result['client_clock_anchor_after']['paused'])
            self.assertEqual(len(result['samples']),3);self.assertTrue(result['measurement_unadmitted']);self.assertFalse(result['acceptance'])
            self.assertIsNone(result['public_demo_tick']);self.assertTrue(reader.closed)
            self.assertFalse(args.output.exists())

    def test_final_owner_change_refuses_and_closes(self):
        reader=FakeMemoryReader()
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            args=SimpleNamespace(pid=1,expected_process_start_utc_ticks=123,owner_token='n14185_owner_fixture',interval_ms=0,output=Path(td)/'clock.json')
            with self.capture_fixture(reader,args,{'created_utc_ticks':124}),self.assertRaisesRegex(ValueError,'birth/token changed'):m.capture(args)
            self.assertTrue(reader.closed);self.assertFalse(args.output.exists())

    def test_unsafe_output_or_interval_refused_before_reader(self):
        args=SimpleNamespace(pid=1,expected_process_start_utc_ticks=123,owner_token='n14185_owner_fixture',interval_ms=0,output=m.ROOT/'reports/unsafe.json')
        with patch.object(m.world.build,'Reader',side_effect=AssertionError('reader opened')) as reader:
            with self.assertRaises(ValueError):m.capture(args)
            args.interval_ms=1001
            with self.assertRaises(ValueError):m.capture(args)
            reader.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
