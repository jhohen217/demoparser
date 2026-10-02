"""Real qualified pause/clock APIs; only process memory and context I/O mocked."""
import copy,importlib.util,sys,unittest
from pathlib import Path
from unittest.mock import Mock

def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
m=load(Path(__file__).with_name('engine_pause_two_pass_14188_v1.py'),'engine_two_pass_test')
fixture=load(Path(__file__).with_name('test_read_owned_pause_client_clock_14188_v1.py'),'engine_two_pass_memory_fixture')
CLIENT,ENGINE,CLOCK=fixture.CLIENT,fixture.ENGINE,fixture.CLOCK

class Memory(fixture.FakeMemoryReader):
    def __init__(self):
        super().__init__();self.frame=0;self.moving_time=True
    def read(self,address,size):
        if address==CLOCK+4:
            self.frame+=1;self.put(CLOCK+4,'i',self.frame)
            self.put(CLOCK+0x30,'f',100+self.frame/64 if self.moving_time else 100)
        return bytes(self.memory[address+i] for i in range(size))

def context():return {'owner':{'created_utc_ticks':123,'owner_token':'n14185_owner_fixture'},
 'modules':{'client.dll':(CLIENT,m.raw.world.owned.GAME/'csgo/bin/win64/client.dll'),
            'engine2.dll':(ENGINE,m.raw.world.owned.GAME/'bin/win64/engine2.dll')}}

class Tests(unittest.TestCase):
    def collect(self,reader,collector=None,contexts=None):
        return m.collect_two_pass(reader,CLIENT,ENGINE,collector or Mock(return_value={'name':'fixture','full_handle':123}),
                                  contexts or context,context())
    def test_time_only_changed_engine_and_both_passes_stable(self):
        r=Memory();collector=Mock(return_value={'identity':123,'name':'fixture'})
        result=self.collect(r,collector)
        self.assertFalse(result['strict_client_cursor_equal'])
        self.assertTrue(result['engine_pause_qualified']);self.assertTrue(result['sampled_state_equal'])
        self.assertEqual(result['before'],result['after']);self.assertEqual(collector.call_count,2)
        self.assertEqual(len(result['observations']),3)
        clocks=[c for row in result['observations'] for c in (row['client_before'],row['client_after'])]
        self.assertEqual(len({c['client_time_f32_hex'] for c in clocks}),6)
        self.assertEqual({c['client_tick'] for c in clocks},{6000})
        self.assertFalse(r.closed);self.assertIsNone(result['public_demo_tick'])
    def test_strict_client_cursor_equal_true_when_time_also_stable(self):
        r=Memory();r.moving_time=False;self.assertTrue(self.collect(r)['strict_client_cursor_equal'])
    def test_client_tick_and_pointer_drift_reject_with_raw_observations(self):
        for field in ('tick','pointer'):
            with self.subTest(field=field):
                r=Memory()
                def collector():
                    if field=='tick':r.put(CLOCK+0x44,'i',6001)
                    else:
                        p=CLOCK+0x1000;r.put(CLIENT+0x222BE98,'Q',p)
                        r.put(p+4,'i',10);r.put(p+0x30,'f',100);r.put(p+0x44,'i',6000)
                    return {'same':True}
                with self.assertRaisesRegex(ValueError,'Client pointer/integer tick') as ex:self.collect(r,collector)
                self.assertEqual(len(ex.exception.engine_pause_two_pass_evidence['observations']),2)
                self.assertFalse(ex.exception.engine_pause_two_pass_evidence['acceptance'])
    def test_engine_resume_seek_fraction_and_status_changes_fail(self):
        p=ENGINE+m.raw.pause.RVA['player_object'];pb=fixture.PLAYBACK
        cases=[('resume',p+0x210,'f',1.0),('pending',p+0x208,'i',1549),
               ('pause_mode',p+0x1230,'B',0),('pause_request',p+0x1231,'B',0),
               ('gate',pb+0x29d,'B',1),('fraction',pb+0x2c355c,'f',.25),
               ('engine_tick',pb+0x398,'i',1),('controller_state',p+0x228,'i',55)]
        for name,address,fmt,value in cases:
            with self.subTest(field=name):
                r=Memory()
                def collector():r.put(address,fmt,value);return {'same':True}
                with self.assertRaises(ValueError) as ex:self.collect(r,collector)
                self.assertEqual(len(ex.exception.engine_pause_two_pass_evidence['observations']),2)
    def test_collected_state_change_rejects_and_retains_both_passes(self):
        collector=Mock(side_effect=[{'handle':1},{'handle':2}])
        with self.assertRaisesRegex(ValueError,'Two-pass collected state changed') as ex:self.collect(Memory(),collector)
        e=ex.exception.engine_pause_two_pass_evidence
        self.assertEqual(e['first'],{'handle':1});self.assertEqual(e['second'],{'handle':2})
        self.assertEqual(len(e['observations']),3)
    def test_context_identity_change_refused(self):
        changed=context();changed['owner']['created_utc_ticks']=124
        with self.assertRaisesRegex(ValueError,'Owned context changed'):self.collect(Memory(),contexts=Mock(side_effect=[context(),changed]))
    def test_read_exception_propagates_and_reader_cleanup_remains_caller_owned(self):
        r=Memory();error=OSError('memory fixture')
        def collector():
            def fail(address,size):raise error
            r.read=fail;return {'first':True}
        try:
            with self.assertRaises(OSError) as ex:self.collect(r,collector)
            self.assertIs(ex.exception,error);self.assertFalse(r.closed)
            self.assertEqual(error.engine_pause_two_pass_evidence['first'],{'first':True})
        finally:r.close()
        self.assertTrue(r.closed)
    def test_empty_or_foreign_context_refused_before_collector(self):
        collector=Mock(side_effect=AssertionError('called'))
        with self.assertRaisesRegex(ValueError,'Exact owner/modules context'):
            m.collect_two_pass(Memory(),CLIENT,ENGINE,collector,lambda:{},{})
        collector.assert_not_called()
    def test_replay_validation_no_reads_and_rejects_forged_stored_fields(self):
        rows=self.collect(Memory())['observations']
        self.assertTrue(m.validate_observations(copy.deepcopy(rows))['engine_pause_qualified'])
        for mutation in ('tick','fraction','identity','bits','context','alias'):
            with self.subTest(field=mutation):
                changed=copy.deepcopy(rows)
                if mutation=='tick':changed[1]['client_before']['client_tick']+=1
                elif mutation=='fraction':changed[1]['engine']['playbackFields']['fraction_f32']=.25
                elif mutation=='identity':
                    for r in changed:r['engine']['playerVtable']='0x1'
                elif mutation=='bits':changed[1]['client_before']['client_time_f32_hex']='00000000'
                elif mutation=='context':changed[1]['context']['owner']['created_utc_ticks']+=1
                elif mutation=='alias':changed[1]['client']=dict(changed[1]['client'],client_tick=9999)
                with self.assertRaises(ValueError):m.validate_observations(changed)
    def test_replay_recomputes_predicate_and_enforces_native_field_bounds(self):
        rows=self.collect(Memory())['observations']
        for mutation in ('predicate','i32','u8','client_tick','pointer'):
            with self.subTest(field=mutation):
                changed=copy.deepcopy(rows)
                for r in changed:
                    if mutation=='predicate':r['engine']['playerFields']['controller_state_i32']=-1
                    elif mutation=='i32':r['engine']['playerFields']['label_remap_i32']=2147483648
                    elif mutation=='u8':r['engine']['playbackFields']['clock_advance_gate_byte']=256
                    else:
                        for c in (r['client_before'],r['client_after']):
                            if mutation=='client_tick':c['client_tick']=2147483648
                            else:c['pointer']+=1
                with self.assertRaises(ValueError):m.validate_observations(changed)

if __name__=='__main__':unittest.main(verbosity=2)
